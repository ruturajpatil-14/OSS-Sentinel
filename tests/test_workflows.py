from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import engine, now
from backend.app.models import Package, Score
from backend.app.worker import run_once
from ingestion.pipeline import add_advisories, publish, registry_snapshot
from ingestion.sources import Sources

API = "/api/v1"


def fixture_package(mode="fixture"):
    data = {
        "name": "fixture-package",
        "description": "Registry observation contains defensive evidence.",
        "dist-tags": {"latest": "1.0.0"},
        "versions": {"1.0.0": {}},
        "time": {"1.0.0": (now() - timedelta(days=3)).isoformat()},
    }
    snapshot = registry_snapshot("npm", "fixture-package", data)
    snapshot.status["osv"] = "ok"
    add_advisories(
        snapshot,
        [
            {
                "id": "DEMO-1000",
                "summary": "Fixture advisory and analyst evidence.",
                "published": (now() - timedelta(days=1)).isoformat(),
            }
        ],
    )
    with Session(engine()) as db, db.begin():
        package = publish(db, snapshot, now(), mode)
        return package.id


def test_authentication_and_owner_scope(client, analyst_token):
    assert client.get(API + "/packages").status_code == 401
    assert client.get(API + "/packages", headers={"Authorization": "Bearer invalid"}).status_code == 401
    credentials = {"email": "viewer@sentinel.test", "password": "fixture-viewer-pass"}
    registered = client.post(API + "/auth/register", json=credentials)
    assert registered.status_code == 201
    tokens = registered.json()
    headers = {"Authorization": "Bearer " + tokens["access_token"]}
    assert client.get(API + "/auth/me", headers=headers).json()["role"] == "viewer"
    response = client.post(API + "/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert response.status_code == 200
    assert client.get(API + "/auth/me", headers=headers).status_code == 401
    assert (
        client.post(API + "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    )
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}
    assert (
        client.post(API + "/risk/score", headers=headers, json={"package_id": fixture_package()}).status_code
        == 403
    )
    scan = client.post(
        API + "/scans",
        headers=headers | {"X-Filename": "package.json", "Content-Type": "application/json"},
        content=b'{"dependencies":{"react":"^18"}}',
    )
    assert scan.status_code == 202
    scan_id = scan.json()["id"]
    assert client.get(API + "/scans", headers=analyst_token).json()["items"] == []
    assert client.get(API + "/scans", headers=headers).json()["items"][0]["id"] == scan_id
    assert client.get(API + "/scans/" + scan_id, headers=analyst_token).status_code == 404
    assert (
        client.post(
            f"{API}/scans/{scan_id}/simulate-upgrade",
            headers=analyst_token,
            json={"component": 0, "candidate": "18.3.1"},
        ).status_code
        == 404
    )
    assert client.get(API + "/scans/" + scan_id, headers=headers).status_code == 200


def test_analyst_workflow_scoring_retrieval_and_review(client, analyst_token):
    package_id = fixture_package()
    headers = analyst_token
    params = {"q": "' OR 1=1 --"}
    assert client.get(API + "/packages", headers=headers, params=params).json()["total"] == 0
    assert client.get(API + "/packages/" + package_id, headers=headers).json()["risk"]["value"] == 55
    with Session(engine()) as db:
        assert len(db.scalars(select(Score).where(Score.package_id == package_id)).all()) == 1
        assert db.get(Package, package_id).source_status["osv"] == "ok"
    response = client.post(
        API + "/ai/ask", headers=headers, json={"question": "advisory evidence", "package_id": package_id}
    )
    assert response.status_code == 200 and response.json()["citations"]
    start = client.post(API + "/investigations", headers=headers, json={"package_id": package_id})
    assert start.status_code == 202
    url = API + "/investigations/" + start.json()["id"]
    assert run_once(external_scan=False)
    steps = client.get(url + "/steps", headers=headers).json()
    assert [row["name"] for row in steps] == ["research", "risk", "report", "validation"]
    assert client.get(url + "/report", headers=headers).json()["report"]["citations"]
    review = client.post(url + "/review", headers=headers, json={"decision": "approve", "notes": "Reviewed"})
    assert review.json()["status"] == "approved"
    assert client.get(url + "/report", headers=headers).json()["reviews"][0]["notes"] == "Reviewed"
    [alert] = client.get(API + "/alerts", headers=headers).json()
    assert client.post(API + "/alerts/" + alert["id"] + "/acknowledge", headers=headers).json()[
        "acknowledged_at"
    ]
    assert client.get(API + "/analytics/overview", headers=headers).json()["known_vulnerabilities"] == 1


def test_upload_limits_and_job_results(client, analyst_token):
    headers = analyst_token | {"X-Filename": "requirements.txt", "Content-Type": "text/plain"}
    assert client.post(API + "/scans", headers=headers, content=b"x" * 1048577).status_code == 413
    assert client.post(API + "/scans", headers=headers, content=b"-r /secret").status_code == 422
    manifest = b"requests==2.32.4 \\\n    --hash=sha256:" + b"a" * 64 + b"\nanyio>=4.0\n"
    response = client.post(API + "/scans", headers=headers, content=manifest)
    assert response.status_code == 202
    assert run_once(external_scan=False)
    items = client.get(API + "/scans/" + response.json()["id"] + "/results", headers=headers).json()["items"]
    assert [row["advisory_status"] for row in items] == ["unavailable", "unresolved"]


def test_request_more_refreshes_current_public_advisories(client, analyst_token, monkeypatch):
    package_id = fixture_package(mode="public")
    calls = []

    def new_advisory(_sources, ecosystem, name, version):
        calls.append((ecosystem, name, version))
        return [{"id": "DEMO-1001", "summary": "Updated public advisory"}]

    monkeypatch.setattr(Sources, "osv", new_advisory)
    initial = client.post(API + "/investigations", headers=analyst_token, json={"package_id": package_id})
    assert initial.status_code == 202
    url = f"{API}/investigations/{initial.json()['id']}"
    assert run_once()
    assert not calls
    queued = client.post(url + "/review", headers=analyst_token, json={"decision": "request_more"})
    assert queued.status_code == 200 and queued.json()["status"] == "queued"
    assert run_once()
    assert calls == [("npm", "fixture-package", "1.0.0")]
    report = client.get(url + "/report", headers=analyst_token).json()["report"]
    assert {row["title"] for row in report["citations"] if row["kind"] == "advisory"} == {"DEMO-1001"}
    steps = client.get(url + "/steps", headers=analyst_token).json()
    assert [row["name"] for row in steps] == ["refresh", "research", "risk", "report", "validation"]


def test_advisory_lookup_consent_and_upgrade_simulation(client, analyst_token, monkeypatch):
    monkeypatch.setenv("SENTINEL_SCAN_REMOTE", "opt_in")
    calls = []

    def lookup(_sources, packages):
        calls.append(packages)
        return [[{"id": "DEMO-1000"}] if version == "1.0.0" else [] for _, _, version in packages]

    monkeypatch.setattr(Sources, "osv_batch", lookup)
    capability = client.get(API + "/scans/capabilities", headers=analyst_token)
    assert capability.json() == {"advisory_lookup": "opt_in"}
    headers = analyst_token | {"X-Filename": "package-lock.json", "Content-Type": "application/json"}
    manifest = {
        "lockfileVersion": 3,
        "packages": {
            "": {"dependencies": {"example": "1.0.0"}},
            "node_modules/example": {"version": "1.0.0"},
        },
    }
    compare = {"ecosystem": "npm", "name": "example", "current": "1.0.0", "candidate": "1.0.1"}
    cached = client.post(API + "/scans/compare", headers=analyst_token, json=compare)
    assert cached.json()["change"] is None and not calls
    for opt_in in (False, True):
        created = client.post(
            API + "/scans", headers=headers, params={"advisory_lookup": opt_in}, json=manifest
        )
        assert created.status_code == 202
        scan_url = f"{API}/scans/{created.json()['id']}"
        assert run_once()
        row = client.get(scan_url + "/results", headers=analyst_token).json()["items"][0]
        if opt_in:
            assert row["advisories"] == ["DEMO-1000"] and row["advisory_source"] == "osv"
        else:
            assert row["advisory_status"] == "unavailable" and not calls

    upgraded = client.post(
        scan_url + "/simulate-upgrade",
        headers=analyst_token,
        json={"component": 0, "candidate": "1.0.1", "advisory_lookup": True},
    )
    assert upgraded.status_code == 200
    assert upgraded.json()["change"] == {"resolved": ["DEMO-1000"], "introduced": []}
    assert upgraded.json()["current_graph"]["reaches_application"] is True
    graph = client.get(scan_url + "/graph", headers=analyst_token).json()
    assert graph["coverage"] == "resolved_paths"
    assert {"ref": "application", "dependsOn": ["dep-0"]} in graph["dependencies"]
    assert calls == [
        [("npm", "example", "1.0.0")],
        [("npm", "example", "1.0.0"), ("npm", "example", "1.0.1")],
    ]

    monkeypatch.setenv("SENTINEL_SCAN_REMOTE", "false")
    disabled = client.post(
        API + "/scans/compare", headers=analyst_token, json=compare | {"advisory_lookup": True}
    )
    assert disabled.json()["change"] is None and len(calls) == 2
