import json
import logging
import os
import threading
import time
from collections import defaultdict, deque
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from .api import router
from .auth import router as auth
from .rate_limit import shared_enabled, shared_permitted
from .risk import policy
from .security import Db

app = FastAPI(title="OSS Sentinel", description="Open-source supply-chain intelligence", version="0.1.0")
origins = [item.strip() for item in os.getenv("CORS_ORIGINS", "").split(",") if item.strip()]
app.include_router(auth, prefix="/api/v1")
app.include_router(router, prefix="/api/v1")
LOGGER = logging.getLogger("uvicorn.error")
BUCKETS: dict[tuple[str, str], deque] = defaultdict(deque)
LOCK = threading.Lock()


def permitted(host: str, path: str) -> bool:
    is_auth = path in {"/api/v1/auth/login", "/api/v1/auth/register"}
    costly = path in {"/api/v1/ai/ask", "/api/v1/scans", "/api/v1/scans/compare"} or (
        path.startswith("/api/v1/scans/") and path.endswith("/simulate-upgrade")
    )
    limit = 15 if is_auth else 30 if costly else 360
    key = (host, "auth" if is_auth else "costly" if costly else "general")
    if shared_enabled():
        return shared_permitted(*key, limit)
    cutoff = time.monotonic() - 60
    with LOCK:
        if key not in BUCKETS and len(BUCKETS) >= 2048:
            for stale in [item for item, values in BUCKETS.items() if not values or values[-1] <= cutoff]:
                del BUCKETS[stale]
            if len(BUCKETS) >= 2048:
                return False
        bucket = BUCKETS[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(time.monotonic())
        return True


@app.middleware("http")
async def middleware(request: Request, call_next):
    request.state.request_id = str(uuid4())
    start = time.monotonic()
    path = request.url.path
    host = request.client.host if request.client else "unknown"
    limited_route = path.startswith("/api/v1/") and path not in {"/api/v1/health", "/api/v1/ready"}
    try:
        allowed = True
        if limited_route:
            if shared_enabled():
                allowed = await run_in_threadpool(permitted, host, path)
            else:
                allowed = permitted(host, path)
    except SQLAlchemyError:
        response = JSONResponse({"detail": "Rate limit service unavailable"}, 503)
    else:
        if allowed:
            response = await call_next(request)
        else:
            response = JSONResponse(
                {"detail": "Request rate limit exceeded"}, 429, headers={"Retry-After": "60"}
            )
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    template = getattr(request.scope.get("route"), "path", "")
    LOGGER.info(
        json.dumps(
            {
                "event": "api_request",
                "request_id": request.state.request_id,
                "method": request.method,
                "route": template,
                "status": response.status_code,
                "duration_ms": round((time.monotonic() - start) * 1000, 2),
            }
        )
    )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "DELETE", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "X-Filename"],
    allow_credentials=False,
)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, error: RequestValidationError):
    details = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()]
    return JSONResponse({"detail": details}, status_code=422)


@app.get("/")
def root():
    return {"message": "OSS Sentinel is running!", "api": "/api/v1", "documentation": "/docs"}


@app.get("/health")
@app.get("/api/v1/health")
def health_check():
    return {"status": "healthy"}


@app.get("/ready")
@app.get("/db-health")
@app.get("/api/v1/ready")
def readiness(db: Db):
    try:
        db.execute(text("SELECT 1 FROM packages LIMIT 1"))
        policy()
    except (SQLAlchemyError, ValueError) as exc:
        raise HTTPException(503, "Database or risk policy is unavailable") from exc
    return {"status": "ready", "database": "connected"}
