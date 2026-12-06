import asyncio
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ingestion.sources import Sources, exact_version, identity
from knowledge.providers import active_provider, answer
from knowledge.retrieval import citation, search

from .database import engine, now
from .models import (
    Alert,
    Evidence,
    IngestionRun,
    Investigation,
    Job,
    ModelRun,
    Package,
    Review,
    Scan,
    Score,
    ServiceHeartbeat,
    Version,
    Watch,
)
from .risk import latest_score, score_package
from .sbom import cyclonedx, impact, inventory
from .scanning import MAX_UPLOAD, advisory_lookup_mode, assess, parse_manifest, permits_advisory_lookup
from .security import Analyst, CurrentUser, Db, audit

router = APIRouter()
LEVELS = ("low", "moderate", "high", "critical")
Level = Literal["low", "moderate", "high", "critical"]


class PackageInput(BaseModel):
    package_id: str = Field(min_length=36, max_length=36)


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=800)
    package_id: str | None = Field(default=None, min_length=36, max_length=36)
    ecosystem: Literal["npm", "PyPI"] | None = None
    before: datetime | None = None


class ReviewInput(BaseModel):
    decision: Literal["approve", "dismiss", "request_more"]
    notes: str = Field("", max_length=2000)
    false_positive: bool = False


class CompareInput(BaseModel):
    ecosystem: Literal["npm", "PyPI"]
    name: str = Field(max_length=214)
    current: str = Field(max_length=160)
    candidate: str = Field(max_length=160)
    advisory_lookup: bool | None = None


class UpgradeInput(BaseModel):
    component: int = Field(ge=0, lt=1500)
    candidate: str = Field(max_length=160)
    advisory_lookup: bool | None = None


def found(db: Session, cls, key: str):
    item = db.get(cls, key)
    if item is None:
        raise HTTPException(404, "Record not found")
    return item


def risk_payload(row: Score | None) -> dict | None:
    if row is None:
        return None
    return {
        "value": row.value,
        "level": row.level,
        "coverage": row.coverage,
        "dimensions": row.dimensions,
        "factors": row.factors,
        "model_version": row.model_version,
        "package_version": row.package_version,
        "date": row.created_at,
    }


def package_payload(row: Package, score: Score | None) -> dict:
    return {
        "id": row.id,
        "purl": row.purl,
        "name": row.name,
        "ecosystem": row.ecosystem,
        "version": row.version,
        "description": row.description,
        "repository": row.repository,
        "repository_provenance": row.repository_provenance,
        "observed_at": row.observed_at,
        "mode": row.mode,
        "source_status": row.source_status,
        "risk": risk_payload(score),
        "advisory_count": len(row.advisory_ids),
    }


def latest_join():
    ranks = select(
        Score.id,
        Score.package_id,
        func.row_number()
        .over(partition_by=Score.package_id, order_by=(Score.created_at.desc(), Score.id.desc()))
        .label("row"),
    ).subquery()
    return (
        select(Package, Score)
        .outerjoin(ranks, (ranks.c.package_id == Package.id) & (ranks.c.row == 1))
        .outerjoin(Score, Score.id == ranks.c.id)
    )


@router.get("/packages", tags=["Packages"])
def packages(
    db: Db,
    _: CurrentUser,
    q: str = Query("", max_length=214),
    ecosystem: Literal["npm", "PyPI"] | None = None,
    level: Level | Literal["priority"] | None = None,
    sort: Literal["risk", "name", "observed"] = "risk",
    page: int = Query(1, ge=1, le=10000),
    size: int = Query(25, ge=1, le=100),
):
    query = latest_join()
    if q.strip():
        query = query.where(Package.name.icontains(q.strip(), autoescape=True))
    if ecosystem:
        query = query.where(Package.ecosystem == ecosystem)
    if level == "priority":
        query = query.where(Score.level.in_(["high", "critical"]))
    elif level:
        query = query.where(Score.level == level)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    order = {
        "risk": Score.value.desc().nullslast(),
        "name": Package.name,
        "observed": Package.observed_at.desc(),
    }[sort]
    rows = db.execute(query.order_by(order, Package.name, Package.id).offset((page - 1) * size).limit(size))
    return {
        "items": [package_payload(row, risk) for row, risk in rows],
        "total": total,
        "page": page,
        "size": size,
    }


@router.get("/packages/{package_id}", tags=["Packages"])
def package(package_id: str, db: Db, _: CurrentUser):
    row = found(db, Package, package_id)
    return package_payload(row, latest_score(db, package_id))


@router.get("/packages/{package_id}/versions", tags=["Packages"])
def versions(
    package_id: str, db: Db, _: CurrentUser, offset: int = Query(0, ge=0), size: int = Query(30, ge=1, le=200)
):
    found(db, Package, package_id)
    query = (
        select(Version)
        .where(Version.package_id == package_id)
        .order_by(Version.published_at.desc().nullslast(), Version.version.desc())
    )
    return [
        {
            "version": row.version,
            "published_at": row.published_at,
            "observed_at": row.observed_at,
            "metadata": row.metadata_snapshot,
        }
        for row in db.scalars(query.offset(offset).limit(size))
    ]


@router.get("/packages/{package_id}/dependencies", tags=["Packages"])
def dependencies(package_id: str, db: Db, _: CurrentUser):
    return found(db, Package, package_id).dependencies


@router.get("/packages/{package_id}/activity", tags=["Packages"])
def activity(package_id: str, db: Db, _: CurrentUser):
    return found(db, Package, package_id).activity


@router.get("/packages/{package_id}/vulnerabilities", tags=["Packages"])
def vulnerabilities(package_id: str, db: Db, _: CurrentUser):
    row = found(db, Package, package_id)
    records = db.scalars(
        select(Evidence)
        .where(Evidence.package_id == package_id, Evidence.kind.in_(["advisory", "nvd"]))
        .order_by(Evidence.observed_at.desc(), Evidence.id.desc())
    )
    items = {}
    for item in records:
        if item.kind == "advisory" and (item.details.get("group") or item.title) not in row.advisory_ids:
            continue
        if item.details.get("version") == row.version or (
            item.kind == "nvd" and item.details.get("alias") in row.advisory_ids
        ):
            key = (item.kind, item.title)
            if key not in items:
                items[key] = citation(item)
    return {
        "status": row.source_status.get("osv", "unavailable"),
        "items": list(items.values()),
    }


@router.get("/packages/{package_id}/evidence", tags=["Packages"])
def evidence(package_id: str, db: Db, _: CurrentUser):
    found(db, Package, package_id)
    return [
        citation(row)
        for row in db.scalars(
            select(Evidence)
            .where(Evidence.package_id == package_id)
            .order_by(Evidence.observed_at.desc())
            .limit(100)
        )
    ]


@router.get("/packages/{package_id}/risk-history", tags=["Packages"])
def risk_history(package_id: str, db: Db, _: CurrentUser):
    found(db, Package, package_id)
    return [
        risk_payload(row)
        for row in db.scalars(
            select(Score).where(Score.package_id == package_id).order_by(Score.created_at.desc()).limit(365)
        )
    ]


@router.post("/risk/score", tags=["Risk"])
def score(body: PackageInput, request: Request, db: Db, user: Analyst):
    row = score_package(db, found(db, Package, body.package_id))
    result = risk_payload(row)
    audit(db, request, user, "risk.score", body.package_id)
    db.commit()
    return result


@router.get("/risk/top-packages", tags=["Risk"])
def top(db: Db, _: CurrentUser, limit: int = Query(10, ge=1, le=100)):
    return [
        package_payload(row, risk)
        for row, risk in db.execute(
            latest_join().where(Score.id.is_not(None)).order_by(Score.value.desc(), Package.name).limit(limit)
        )
    ]


@router.get("/risk/trends", tags=["Risk"])
def trends(db: Db, _: CurrentUser):
    day = func.date(Score.created_at)
    rows = db.execute(
        select(day, func.avg(Score.value), func.count())
        .where(Score.created_at >= now() - timedelta(days=90))
        .group_by(day)
        .order_by(day)
    )
    return [
        {"date": str(date), "average_score": round(value, 2), "assessments": count}
        for date, value, count in rows
    ]


@router.get("/risk/{package_id}/explanation", tags=["Risk"])
def explanation(package_id: str, db: Db, _: CurrentUser):
    found(db, Package, package_id)
    return risk_payload(latest_score(db, package_id))


@router.get("/scans/capabilities", tags=["Scans"])
def scan_capabilities(_: CurrentUser):
    return {"advisory_lookup": advisory_lookup_mode()}


def scan_status_payload(row: Scan) -> dict:
    return {"id": row.id, "status": row.status, "filename": row.filename, "date": row.created_at}


@router.get("/scans", tags=["Scans"])
def list_scans(db: Db, user: CurrentUser, limit: int = Query(10, ge=1, le=50)):
    query = (
        select(Scan)
        .where(Scan.user_id == user.id)
        .order_by(Scan.created_at.desc(), Scan.id.desc())
        .limit(limit)
    )
    return {"items": [scan_status_payload(row) for row in db.scalars(query)]}


@router.post("/scans", status_code=202, tags=["Scans"])
async def create_scan(request: Request, db: Db, user: CurrentUser, advisory_lookup: bool | None = None):
    media = request.headers.get("content-type", "").split(";", 1)[0]
    if media not in {"application/octet-stream", "text/plain", "application/json", "application/toml"}:
        raise HTTPException(415, "Send the manifest as the request body")
    body = bytearray()
    async for block in request.stream():
        if len(body) + len(block) > MAX_UPLOAD:
            raise HTTPException(413, "Manifest exceeds 1 MiB")
        body.extend(block)
    filename = request.headers.get("x-filename", "")
    try:
        items = parse_manifest(filename, bytes(body))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not items:
        raise HTTPException(422, "No supported dependencies found")
    scan = Scan(user_id=user.id, filename=filename)
    db.add(scan)
    db.flush()
    db.add(
        Job(kind="scan", target=scan.id, payload={"dependencies": items, "advisory_lookup": advisory_lookup})
    )
    audit(db, request, user, "scan.create", scan.id)
    result = {"id": scan.id, "status": scan.status, "dependencies": len(items)}
    db.commit()
    return result


def owned_scan(db: Session, user_id: str, scan_id: str) -> Scan:
    row = found(db, Scan, scan_id)
    if row.user_id != user_id:
        raise HTTPException(404, "Record not found")
    return row


def completed_scan(db: Session, user_id: str, scan_id: str) -> Scan:
    scan = owned_scan(db, user_id, scan_id)
    if scan.status != "complete":
        raise HTTPException(409, "Scan results are pending")
    return scan


@router.get("/scans/{scan_id}", tags=["Scans"])
def scan_status(scan_id: str, db: Db, user: CurrentUser):
    return scan_status_payload(owned_scan(db, user.id, scan_id))


@router.get("/scans/{scan_id}/results", tags=["Scans"])
def scan_results(scan_id: str, db: Db, user: CurrentUser):
    scan = completed_scan(db, user.id, scan_id)
    results = scan.results or []
    return {
        "items": results,
        "summary": dict(Counter(row["advisory_status"] for row in results)),
        "affected": sum(bool(row["advisories"]) for row in results),
    }


@router.get("/scans/{scan_id}/sbom", tags=["Scans"])
def scan_sbom(scan_id: str, db: Db, user: CurrentUser):
    scan = completed_scan(db, user.id, scan_id)
    return JSONResponse(
        cyclonedx(scan.id, scan.filename, scan.results or []),
        media_type="application/vnd.cyclonedx+json",
        headers={"Content-Disposition": 'attachment; filename="oss-sentinel.cdx.json"'},
    )


@router.get("/scans/{scan_id}/impact", tags=["Scans"])
def scan_impact(scan_id: str, db: Db, user: CurrentUser, component: int = Query(ge=0, lt=1500)):
    scan = completed_scan(db, user.id, scan_id)
    rows = scan.results or []
    if component >= len(rows):
        raise HTTPException(404, "Dependency component not found")
    return impact(rows, f"dep-{component}")


@router.get("/scans/{scan_id}/graph", tags=["Scans"])
def scan_graph(scan_id: str, db: Db, user: CurrentUser):
    scan = completed_scan(db, user.id, scan_id)
    components, edges = inventory(scan.results or [])
    return {
        "coverage": "resolved_paths" if edges else "inventory_only",
        "application": {"bom-ref": "application", "name": scan.filename},
        "components": components,
        "dependencies": [{"ref": ref, "dependsOn": children} for ref, children in edges.items()],
    }


@router.post("/scans/compare", tags=["Scans"])
def scan_compare(body: CompareInput, db: Db, _: CurrentUser):
    return compare_versions(db, body)


def compare_versions(db: Session, body: CompareInput) -> dict:
    try:
        name, purl = identity(body.ecosystem, body.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not all(exact_version(body.ecosystem, value) for value in (body.current, body.candidate)):
        raise HTTPException(422, "Version comparison requires exact versions")
    items = [
        {"name": name, "ecosystem": body.ecosystem, "version": value, "purl": purl}
        for value in (body.current, body.candidate)
    ]
    with Sources() as sources:
        current, candidate = assess(
            db, items, sources, query_external=permits_advisory_lookup(body.advisory_lookup)
        )
    delta = None
    if current["advisories"] is not None and candidate["advisories"] is not None:
        delta = {
            "resolved": sorted(set(current["advisories"]) - set(candidate["advisories"])),
            "introduced": sorted(set(candidate["advisories"]) - set(current["advisories"])),
        }
    return {"current": current, "candidate": candidate, "change": delta}


@router.post("/scans/{scan_id}/simulate-upgrade", tags=["Scans"])
def scan_upgrade(scan_id: str, body: UpgradeInput, db: Db, user: CurrentUser):
    scan = completed_scan(db, user.id, scan_id)
    rows = scan.results or []
    if body.component >= len(rows):
        raise HTTPException(404, "Dependency component not found")
    component = rows[body.component]
    if not component["version"]:
        raise HTTPException(422, "Upgrade simulation requires a resolved current version")
    comparison = compare_versions(
        db,
        CompareInput(
            ecosystem=component["ecosystem"],
            name=component["name"],
            current=component["version"],
            candidate=body.candidate,
            advisory_lookup=body.advisory_lookup,
        ),
    )
    return comparison | {"current_graph": impact(rows, f"dep-{body.component}")}


@router.post("/search", tags=["Evidence"])
def find_evidence(body: Question, db: Db, _: CurrentUser):
    if body.package_id:
        found(db, Package, body.package_id)
    return {"items": search(db, body.question, body.package_id, ecosystem=body.ecosystem, before=body.before)}


@router.post("/ai/ask", tags=["Evidence"])
def ask(body: Question, request: Request, db: Db, _: CurrentUser):
    row = found(db, Package, body.package_id) if body.package_id else None
    rows = search(db, body.question, body.package_id, ecosystem=body.ecosystem, before=body.before)
    current_assessment = risk_payload(latest_score(db, row.id)) if row and not body.before else None
    return answer(body.question, rows, request_id=request.state.request_id) | {
        "assessment": current_assessment,
        "package": row.name if row else None,
    }


def investigation_payload(row: Investigation, name: str) -> dict:
    return {
        "id": row.id,
        "package_id": row.package_id,
        "package_name": name,
        "status": row.status,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.post("/investigations", status_code=202, tags=["Investigations"])
def create_investigation(body: PackageInput, request: Request, db: Db, user: Analyst):
    package = db.scalar(select(Package).where(Package.id == body.package_id).with_for_update())
    if not package:
        raise HTTPException(404, "Record not found")
    row = db.scalar(
        select(Investigation)
        .where(
            Investigation.package_id == body.package_id,
            Investigation.status.in_(["queued", "running", "review"]),
        )
        .limit(1)
    )
    if row is None:
        row = Investigation(package_id=body.package_id, created_by=user.id)
        db.add(row)
        db.flush()
        db.add(Job(kind="investigation", target=row.id))
        audit(db, request, user, "investigation.create", row.id)
    result = investigation_payload(row, package.name)
    db.commit()
    return result


@router.get("/investigations", tags=["Investigations"])
def investigations(db: Db, _: CurrentUser, offset: int = Query(0, ge=0)):
    rows = db.execute(
        select(Investigation, Package.name)
        .join(Package, Package.id == Investigation.package_id)
        .order_by(Investigation.updated_at.desc())
        .offset(offset)
        .limit(100)
    )
    return [investigation_payload(row, name) for row, name in rows]


@router.get("/investigations/{investigation_id}", tags=["Investigations"])
def investigation(investigation_id: str, db: Db, _: CurrentUser):
    row = found(db, Investigation, investigation_id)
    return investigation_payload(row, found(db, Package, row.package_id).name)


@router.get("/investigations/{investigation_id}/steps", tags=["Investigations"])
def steps(investigation_id: str, db: Db, _: CurrentUser):
    return found(db, Investigation, investigation_id).steps


@router.get("/investigations/{investigation_id}/report", tags=["Investigations"])
def report(investigation_id: str, db: Db, _: CurrentUser):
    row = found(db, Investigation, investigation_id)
    reviews = db.scalars(select(Review).where(Review.investigation_id == row.id).order_by(Review.created_at))
    return {
        "report": row.report,
        "status": row.status,
        "reviews": [
            {
                "decision": review.decision,
                "notes": review.notes,
                "false_positive": review.false_positive,
                "date": review.created_at,
            }
            for review in reviews
        ],
    }


@router.post("/investigations/{investigation_id}/review", tags=["Investigations"])
def review(investigation_id: str, body: ReviewInput, request: Request, db: Db, user: Analyst):
    row = db.scalar(select(Investigation).where(Investigation.id == investigation_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Record not found")
    if row.status != "review":
        raise HTTPException(409, "Investigation is not awaiting review")
    row.status = {"approve": "approved", "dismiss": "dismissed", "request_more": "queued"}[body.decision]
    row.updated_at = now()
    db.add(
        Review(
            investigation_id=row.id,
            user_id=user.id,
            decision=body.decision,
            notes=body.notes,
            false_positive=body.false_positive,
        )
    )
    if body.decision == "request_more":
        row.steps = []
        row.report = None
        db.add(Job(kind="investigation", target=row.id, payload={"refresh_evidence": True}))
    audit(db, request, user, "investigation." + body.decision, row.id)
    status = row.status
    db.commit()
    return {"status": status}


@router.post("/investigations/{investigation_id}/cancel", tags=["Investigations"])
def cancel(investigation_id: str, request: Request, db: Db, user: Analyst):
    jobs = db.scalars(
        select(Job)
        .where(Job.target == investigation_id, Job.status.in_(["queued", "running"]))
        .with_for_update()
    ).all()
    row = db.scalar(select(Investigation).where(Investigation.id == investigation_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Record not found")
    if row.status not in {"queued", "running"}:
        raise HTTPException(409, "Investigation cannot be cancelled in its current state")
    row.status = "cancelled"
    row.updated_at = now()
    for job in jobs:
        job.status = "cancelled"
        job.payload = {}
    audit(db, request, user, "investigation.cancel", row.id)
    db.commit()
    return {"status": "cancelled"}


def alert_payload(row: Alert, name: str) -> dict:
    return {
        "id": row.id,
        "package_id": row.package_id,
        "package_name": name,
        "title": row.title,
        "severity": row.severity,
        "created_at": row.created_at,
        "acknowledged_at": row.acknowledged_at,
    }


@router.get("/alerts", tags=["Alerts"])
def alerts(db: Db, _: CurrentUser, severity: Level | None = None, limit: int = Query(50, ge=1, le=100)):
    query = select(Alert, Package.name).join(Package, Package.id == Alert.package_id)
    if severity:
        query = query.where(Alert.severity == severity)
    return [
        alert_payload(row, name)
        for row, name in db.execute(query.order_by(Alert.created_at.desc()).limit(limit))
    ]


def revision(kind: str) -> str:
    models = {
        "alerts": (Alert, Alert.created_at, Alert.acknowledged_at),
        "investigations": (Investigation, Investigation.created_at, Investigation.updated_at),
    }
    model, created, updated = models[kind]
    with Session(engine()) as db:
        last_created, last_updated = db.execute(
            select(func.max(created), func.max(updated)).select_from(model)
        ).one()
    return json.dumps([str(last_created), str(last_updated)])


@router.get("/alerts/stream", tags=["Alerts"])
@router.get("/investigation-stream", tags=["Investigations"])
async def event_stream(request: Request, _: CurrentUser):
    kind = "alerts" if request.url.path.endswith("/alerts/stream") else "investigations"

    async def events():
        previous = ""
        for _ in range(15):
            if await request.is_disconnected():
                return
            state = await asyncio.to_thread(revision, kind)
            if state != previous:
                yield f"event: changed\ndata: {state}\n\n"
                previous = state
            else:
                yield ": heartbeat\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/alerts/{alert_id}/acknowledge", tags=["Alerts"])
def acknowledge(alert_id: str, request: Request, db: Db, user: Analyst):
    row = db.scalar(select(Alert).where(Alert.id == alert_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Record not found")
    if row.acknowledged_at is None:
        row.acknowledged_at = now()
        row.acknowledged_by = user.id
        audit(db, request, user, "alert.acknowledge", row.id)
    result = alert_payload(row, found(db, Package, row.package_id).name)
    db.commit()
    return result


@router.get("/watchlists", tags=["Watchlists"])
def watchlist(db: Db, user: CurrentUser):
    return [
        {"id": row.id, "package_id": row.package_id, "name": name}
        for row, name in db.execute(
            select(Watch, Package.name).join(Package).where(Watch.user_id == user.id).order_by(Package.name)
        )
    ]


@router.post("/watchlists", status_code=201, tags=["Watchlists"])
def watch(body: PackageInput, db: Db, user: CurrentUser):
    found(db, Package, body.package_id)
    existing = db.scalar(select(Watch).where(Watch.user_id == user.id, Watch.package_id == body.package_id))
    if existing:
        return {"id": existing.id}
    row = Watch(user_id=user.id, package_id=body.package_id)
    db.add(row)
    try:
        db.flush()
        result = {"id": row.id}
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(Watch).where(Watch.user_id == user.id, Watch.package_id == body.package_id)
        )
        if not existing:
            raise
        result = {"id": existing.id}
    return result


@router.delete("/watchlists/{watch_id}", status_code=204, tags=["Watchlists"])
def unwatch(watch_id: str, db: Db, user: CurrentUser):
    row = db.scalar(select(Watch).where(Watch.id == watch_id, Watch.user_id == user.id))
    if row:
        db.delete(row)
        db.commit()


@router.get("/analytics/overview", tags=["Analytics"])
def overview(db: Db, _: CurrentUser):
    packages = latest_join().subquery()
    level = packages.c.level
    total, high, fresh = db.execute(
        select(
            func.count(),
            func.count().filter(level.in_(["high", "critical"])),
            func.max(packages.c.observed_at),
        )
    ).one()
    active = db.scalar(
        select(func.count())
        .select_from(Investigation)
        .where(Investigation.status.in_(["queued", "running", "review"]))
    )
    advisory_ids = {advisory for ids in db.scalars(select(Package.advisory_ids)) for advisory in ids}
    modes = dict(db.execute(select(Package.mode, func.count()).group_by(Package.mode)).all())
    return {
        "packages": total,
        "high_risk": high,
        "known_vulnerabilities": len(advisory_ids),
        "active_investigations": active,
        "data_freshness": fresh,
        "modes": modes,
    }


@router.get("/analytics/ecosystems", tags=["Analytics"])
def ecosystems(db: Db, _: CurrentUser):
    return [
        {"ecosystem": ecosystem, "count": count}
        for ecosystem, count in db.execute(
            select(Package.ecosystem, func.count()).group_by(Package.ecosystem).order_by(Package.ecosystem)
        )
    ]


@router.get("/analytics/risk-distribution", tags=["Analytics"])
def distribution(db: Db, _: CurrentUser):
    levels = latest_join().subquery().c.level
    counts = dict(db.execute(select(levels, func.count()).group_by(levels)).all())
    return [{"level": level, "count": counts.get(level, 0)} for level in (*LEVELS, "unscored")]


@router.get("/analytics/activity", tags=["Analytics"])
def release_activity(db: Db, _: CurrentUser):
    date = func.date(Version.published_at)
    rows = db.execute(
        select(date, func.count())
        .where(Version.published_at >= now() - timedelta(days=120))
        .group_by(date)
        .order_by(date)
    )
    return [{"date": str(day), "releases": count} for day, count in rows]


@router.get("/analytics/model-performance", tags=["Analytics"])
def model_performance(db: Db, _: CurrentUser):
    runs = db.scalars(select(ModelRun).order_by(ModelRun.created_at.desc()).limit(30))
    return {
        "models": [
            {
                "id": row.id,
                "name": row.name,
                "status": row.status,
                "metrics": row.metrics,
                "date": row.created_at,
            }
            for row in runs
        ],
        "false_positive_reviews": db.scalar(
            select(func.count()).select_from(Review).where(Review.false_positive.is_(True))
        ),
    }


@router.get("/system/data-freshness", tags=["System"])
def freshness(db: Db, _: CurrentUser):
    rows = db.scalars(select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(25))
    return [
        {
            "id": row.id,
            "source": row.source,
            "date": row.started_at,
            "mode": row.mode,
            "status": row.status,
            "counts": row.counts,
            "storage_bytes": row.storage_bytes,
            "seconds": row.elapsed_seconds,
        }
        for row in rows
    ]


@router.get("/system/status", tags=["System"])
def system(db: Db, _: CurrentUser):
    db.execute(text("SELECT 1"))
    worker = db.get(ServiceHeartbeat, "worker")
    last_seen = worker.updated_at.replace(tzinfo=timezone.utc) if worker else None
    runs = db.scalars(select(Package.source_status).order_by(Package.observed_at.desc()).limit(500)).all()
    latest_model = db.scalar(
        select(ModelRun.id)
        .where(ModelRun.status == "completed")
        .order_by(ModelRun.created_at.desc())
        .limit(1)
    )
    return {
        "database": db.get_bind().dialect.name,
        "worker": "healthy" if last_seen and now() - last_seen < timedelta(minutes=2) else "unavailable",
        "worker_last_seen": last_seen,
        "provider": active_provider() or None,
        "provider_status": "configured" if active_provider() else "unconfigured",
        "streaming": db.get(ServiceHeartbeat, "streaming").updated_at
        if db.get(ServiceHeartbeat, "streaming")
        else None,
        "model_version": latest_model,
        "registration_enabled": os.getenv("ALLOW_REGISTRATION", "true") == "true",
        "sources": {
            key: dict(Counter(row.get(key, "not_checked") for row in runs))
            for key in ("registry", "osv", "github", "nvd")
        },
    }
