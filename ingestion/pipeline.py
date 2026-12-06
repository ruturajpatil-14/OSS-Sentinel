import hashlib
import json
import os
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import engine, now
from backend.app.models import (
    AdvisoryMatch,
    Evidence,
    IngestionRun,
    Package,
    Repository,
    RepositoryMapping,
    Version,
)
from backend.app.risk import score_package

from .artifacts import inspect_npm
from .sources import (
    ADVISORY,
    SourceError,
    Sources,
    exact_version,
    github_repo,
    identity,
    matches_osv,
    timestamp,
)

LIFECYCLE = ("preinstall", "install", "postinstall", "prepare")
PROFILES = {"demo": 100, "development": 1000, "research": 10000, "large": 50000}


def obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def compact(value: object, limit: int) -> str:
    return str(value or "").replace("\x00", "").strip()[:limit]


@dataclass
class Snapshot:
    ecosystem: str
    name: str
    purl: str
    version: str
    description: str
    repository: str | None
    registry_url: str
    releases: list
    dependencies: dict = field(default_factory=dict)
    advisory_ids: list = field(default_factory=list)
    activity: list = field(default_factory=list)
    status: dict = field(default_factory=dict)
    evidence: list = field(default_factory=list)


def record(
    source: str,
    key: str,
    purl: str | None,
    url: str,
    payload,
    observed_at: datetime,
    event_at: str | None = None,
) -> dict:
    serialized = canonical(payload)
    return {
        "source": source,
        "record_id": digest(canonical([source, key, purl, serialized])),
        "entity_key": key,
        "purl": purl,
        "source_url": url,
        "payload": serialized,
        "observed_at": observed_at.isoformat(),
        "event_at": event_at,
        "schema_version": 1,
    }


def registry_snapshot(ecosystem: str, name: str, raw: dict, pinned: str | None = None) -> Snapshot:
    name, purl = identity(ecosystem, name)
    releases = []
    deps = {}
    if ecosystem == "npm":
        observed_name = raw.get("name")
        version = pinned or obj(raw.get("dist-tags")).get("latest")
        versions = obj(raw.get("versions"))
        if version not in versions:
            raise SourceError("Registry response did not include the selected version")
        current = obj(versions[version])
        repository = github_repo(current.get("repository") or raw.get("repository"))
        url = f"https://registry.npmjs.org/{quote(name, safe='@')}"
        description = current.get("description") or raw.get("description")
        for kind in ("dependencies", "optionalDependencies", "peerDependencies"):
            for dependency, spec in obj(current.get(kind)).items():
                deps.setdefault(dependency, {"spec": compact(spec, 300), "kind": kind})
        for release, data in versions.items():
            if not exact_version(ecosystem, release) or not isinstance(data, dict):
                continue
            scripts = obj(data.get("scripts"))
            metadata = {
                "lifecycle": {
                    key: digest(scripts[key]) for key in LIFECYCLE if isinstance(scripts.get(key), str)
                },
                "dependency_count": len(obj(data.get("dependencies"))),
                "unpacked_size": obj(data.get("dist")).get("unpackedSize"),
                "integrity": obj(data.get("dist")).get("integrity"),
                "deprecated": bool(data.get("deprecated")),
                "maintainers": [
                    compact(obj(item).get("name"), 100) for item in (data.get("maintainers") or [])[:50]
                ],
            }
            releases.append((release, timestamp(obj(raw.get("time")).get(release)), metadata))
    else:
        info = obj(raw.get("info"))
        observed_name = info.get("name")
        version = pinned or info.get("version")
        if pinned and pinned != info.get("version"):
            raise SourceError("PyPI ingestion currently tracks the latest release")
        url = f"https://pypi.org/project/{quote(name, safe='')}/"
        description = info.get("summary")
        repository = next(
            (
                candidate
                for item in obj(info.get("project_urls")).values()
                if (candidate := github_repo(item))
            ),
            None,
        )
        from packaging.requirements import InvalidRequirement, Requirement

        for value in (info.get("requires_dist") or [])[:2000]:
            try:
                requirement = Requirement(value)
                deps.setdefault(
                    requirement.name, {"spec": str(requirement.specifier), "kind": "requires_dist"}
                )
            except InvalidRequirement:
                continue
        for release, files in obj(raw.get("releases")).items():
            if not exact_version(ecosystem, release) or not isinstance(files, list):
                continue
            dates = [date for item in files if (date := timestamp(obj(item).get("upload_time_iso_8601")))]
            releases.append(
                (
                    release,
                    min(dates, default=None),
                    {
                        "distributions": len(files),
                        "yanked": bool(files) and all(bool(obj(item).get("yanked")) for item in files),
                    },
                )
            )
    try:
        observed_identity = identity(ecosystem, observed_name)
    except ValueError as exc:
        raise SourceError("Registry response identity is invalid") from exc
    if observed_identity[0] != name or not exact_version(ecosystem, version):
        raise SourceError("Registry response identity or version does not match")
    return Snapshot(
        ecosystem,
        name,
        purl,
        version,
        compact(description, 1000),
        repository,
        url,
        releases,
        dict(list(deps.items())[:2000]),
        status={"registry": "ok"},
    )


def advisory_groups(items: list[dict]) -> list[list[dict]]:
    groups: list[tuple[set, list]] = []
    for item in sorted(items, key=lambda row: str(row.get("id"))):
        if not isinstance(item.get("id"), str) or not ADVISORY.fullmatch(item["id"]) or item.get("withdrawn"):
            continue
        ids = {
            item["id"],
            *(i for i in item.get("aliases", []) if isinstance(i, str) and ADVISORY.fullmatch(i)),
        }
        matches = [(group_ids, rows) for group_ids, rows in groups if group_ids & ids]
        rows = [item]
        for group_ids, matches_rows in matches:
            ids.update(group_ids)
            rows.extend(matches_rows)
            groups.remove((group_ids, matches_rows))
        groups.append((ids, rows))
    return [sorted(rows, key=lambda row: row["id"]) for _, rows in groups]


def advisory_fixed_versions(ecosystem: str, name: str, observed_version: str, advisory: dict) -> list[str]:
    fixed: set[str] = set()
    affected = advisory.get("affected")
    for item in affected if isinstance(affected, list) else []:
        package = obj(item).get("package")
        if not isinstance(package, dict) or package.get("ecosystem") != ecosystem:
            continue
        spans = item.get("ranges")
        for span in spans if isinstance(spans, list) else []:
            range_type = obj(span).get("type")
            if not isinstance(range_type, str):
                continue
            events = obj(span).get("events")
            introduced = None
            for event in events if isinstance(events, list) else []:
                if not isinstance(event, dict) or len(event) != 1:
                    introduced = None
                    continue
                key, version = next(iter(event.items()))
                if key == "introduced":
                    introduced = event
                    continue
                if (
                    introduced
                    and key == "fixed"
                    and isinstance(version, str)
                    and exact_version(ecosystem, version)
                ):
                    interval = {
                        "package": package,
                        "ranges": [{"type": range_type, "events": [introduced, event]}],
                    }
                    if matches_osv(ecosystem, name, observed_version, {"affected": [interval]}) is True:
                        fixed.add(version)
                introduced = None
    return sorted(fixed)[:8]


def advisory_evidence(ecosystem: str, name: str, version: str, advisories: list[dict]):
    identifiers = []
    evidence = []
    for rows in advisory_groups(advisories):
        identifiers.append(rows[0]["id"])
        for item in rows:
            identifier = item["id"]
            fixes = advisory_fixed_versions(ecosystem, name, version, item)
            body = compact(item.get("summary") or "OSV matched this advisory to the selected version.", 1500)
            if fixes:
                body = compact(
                    f"OSV lists fixed versions for {name} {version}: {', '.join(fixes)}. {body}",
                    1500,
                )
            evidence.append(
                (
                    "advisory",
                    identifier,
                    f"https://osv.dev/vulnerability/{identifier}",
                    body,
                    timestamp(item.get("published")),
                    {
                        "aliases": item.get("aliases", []),
                        "severity": item.get("severity", []),
                        "version": version,
                        "group": rows[0]["id"],
                        "modified": item.get("modified"),
                        **({"fixed_versions": fixes} if fixes else {}),
                    },
                )
            )
    return identifiers, evidence


def add_advisories(snapshot: Snapshot, advisories: list[dict]) -> None:
    identifiers, evidence = advisory_evidence(snapshot.ecosystem, snapshot.name, snapshot.version, advisories)
    snapshot.advisory_ids.extend(identifiers)
    snapshot.evidence.extend(evidence)


def add_github(snapshot: Snapshot, items: list[dict]) -> None:
    repository = snapshot.repository
    for item in items:
        sha = item.get("sha")
        commit = obj(item.get("commit"))
        date = timestamp(obj(commit.get("committer")).get("date"))
        if (
            not isinstance(sha, str)
            or len(sha) not in {40, 64}
            or any(c not in "0123456789abcdef" for c in sha)
            or not date
        ):
            continue
        summary = compact(commit.get("message"), 200).split("\n", 1)[0]
        url = f"https://github.com/{repository}/commit/{sha}"
        snapshot.activity.append({"id": sha, "date": date.isoformat(), "summary": summary, "url": url})
        snapshot.evidence.append(
            (
                "commit",
                f"Commit {sha[:10]}",
                url,
                summary or "Repository commit observed.",
                date,
                {"repository": repository},
            )
        )


def collect(
    sources: Sources,
    ecosystem: str,
    name: str,
    pinned: str | None,
    observed: datetime,
    *,
    fetch_github: bool = True,
    fetch_nvd: bool = False,
    fetch_artifacts: bool = False,
    fetch_dependencies: bool = False,
):
    raw = sources.npm(name) if ecosystem == "npm" else sources.pypi(name)
    snapshot = registry_snapshot(ecosystem, name, obj(raw), pinned)
    records = [
        record(
            "registry",
            f"{snapshot.name}@{snapshot.version}",
            snapshot.purl,
            snapshot.registry_url,
            raw,
            observed,
        )
        | {"entity_key": snapshot.name, "selected_version": snapshot.version}
    ]
    try:
        advisories = sources.osv(ecosystem, snapshot.name, snapshot.version)
        add_advisories(snapshot, advisories)
        records.extend(
            record(
                "osv",
                item["id"],
                snapshot.purl,
                f"https://osv.dev/vulnerability/{item['id']}",
                item,
                observed,
                item.get("published"),
            )
            for item in advisories
            if isinstance(item.get("id"), str) and ADVISORY.fullmatch(item["id"])
        )
        snapshot.status["osv"] = "ok"
        records.append(
            record(
                "osv_observation",
                snapshot.version,
                snapshot.purl,
                "https://osv.dev/",
                {"version": snapshot.version, "advisory_ids": snapshot.advisory_ids},
                observed,
            )
        )
    except SourceError:
        snapshot.status["osv"] = "unavailable"
        advisories = []
    if fetch_nvd:
        aliases = sorted(
            {
                alias
                for item in advisories
                for alias in item.get("aliases", [])
                if isinstance(alias, str) and alias.startswith("CVE-")
            }
        )
        snapshot.status["nvd"] = "ok" if aliases else "not_applicable"
        for cve in aliases[:3]:
            try:
                nvd = sources.nvd(cve)
                url = f"https://nvd.nist.gov/vuln/detail/{cve}"
                records.append(record("nvd", cve, snapshot.purl, url, nvd, observed))
                for item in obj(nvd).get("vulnerabilities", []):
                    details = obj(obj(item).get("cve"))
                    if details.get("id") == cve:
                        snapshot.evidence.append(
                            (
                                "nvd",
                                cve,
                                url,
                                "NVD CVE record linked through an OSV alias.",
                                timestamp(details.get("published")),
                                {
                                    "severity": details.get("metrics", {}),
                                    "alias": cve,
                                    "version": snapshot.version,
                                },
                            )
                        )
                time.sleep(0.7 if os.getenv("NVD_API_KEY") else 6)
            except (SourceError, ValueError):
                snapshot.status["nvd"] = "partial"
    if fetch_dependencies and snapshot.dependencies:
        exact = []
        for dependency, details in snapshot.dependencies.items():
            version = details["spec"].removeprefix("==")
            try:
                normalized, _ = identity(ecosystem, dependency)
            except ValueError:
                continue
            if exact_version(ecosystem, version):
                exact.append((dependency, normalized, version))
        try:
            queried = exact[:100]
            if queried:
                results = sources.osv_batch([(ecosystem, name, version) for _, name, version in queried])
                for (label, _, _), matches in zip(queried, results, strict=True):
                    snapshot.dependencies[label]["advisories"] = sorted(
                        {str(item["id"]) for item in matches if isinstance(item, dict) and item.get("id")}
                    )
            snapshot.status["dependencies"] = (
                "ok" if len(queried) == len(snapshot.dependencies) else "partial"
            )
        except SourceError:
            snapshot.status["dependencies"] = "unavailable"
    if fetch_artifacts and ecosystem == "npm":
        selected = obj(obj(raw.get("versions")).get(snapshot.version))
        try:
            url, result = inspect_npm(
                sources, snapshot.name, snapshot.version, obj(selected.get("dist")).get("integrity")
            )
            records.append(record("npm_artifact", snapshot.version, snapshot.purl, url, result, observed))
            snapshot.evidence.append(
                (
                    "artifact",
                    f"{snapshot.name} archive metadata",
                    snapshot.registry_url,
                    f"Registry checksum verified. {result['member_count']} archive members observed.",
                    None,
                    result | {"version": snapshot.version},
                )
            )
            snapshot.status["artifact"] = "ok"
        except SourceError:
            snapshot.status["artifact"] = "unavailable"
    if fetch_github and snapshot.repository:
        try:
            repo = snapshot.repository
            repo_url = f"https://github.com/{repo}"
            metadata = sources.github(repo)
            if not isinstance(metadata, dict) or str(metadata.get("full_name", "")).lower() != repo:
                raise SourceError("GitHub repository identity did not match")
            records.append(record("github_repo", repo, snapshot.purl, repo_url, metadata, observed))
            commits = sources.github(repo, "commits")
            add_github(snapshot, commits)
            records.extend(
                record(
                    "github_commit",
                    item["sha"],
                    snapshot.purl,
                    f"{repo_url}/commit/{item['sha']}",
                    item,
                    observed,
                    obj(obj(item.get("commit")).get("committer")).get("date"),
                )
                for item in commits
                if isinstance(item.get("sha"), str)
            )
            snapshot.status["github"] = "ok"
            if os.getenv("SENTINEL_GITHUB_ENRICHMENT") == "1":
                for resource in ("releases", "contributors"):
                    extra = sources.github(repo, resource)
                    records.extend(
                        record(
                            f"github_{resource}",
                            str(item.get("id")),
                            snapshot.purl,
                            f"{repo_url}/{resource}",
                            item,
                            observed,
                            item.get("published_at"),
                        )
                        for item in extra
                        if isinstance(item, dict) and item.get("id")
                    )
        except SourceError:
            snapshot.status["github"] = "unavailable"
    elif not snapshot.repository:
        snapshot.status["github"] = "not_mapped"
    return snapshot, records


def publish(db: Session, snapshot: Snapshot, observed: datetime, mode: str, *, score: bool = True) -> Package:
    statement = select(Package).where(Package.purl == snapshot.purl).with_for_update()
    package = db.scalar(statement)
    if package is None:
        package = Package(purl=snapshot.purl, name=snapshot.name, ecosystem=snapshot.ecosystem)
        db.add(package)
    elif package.mode != mode or package.observed_at.replace(tzinfo=observed.tzinfo) > observed:
        raise ValueError("Refusing to overwrite a different data mode or newer observation")
    package.version = snapshot.version
    package.description = snapshot.description
    package.repository = f"https://github.com/{snapshot.repository}" if snapshot.repository else None
    package.repository_provenance = snapshot.registry_url if snapshot.repository else None
    package.observed_at = observed
    package.mode = mode
    package.source_status = snapshot.status
    package.activity = snapshot.activity
    package.dependencies = snapshot.dependencies
    package.advisory_ids = sorted(snapshot.advisory_ids)
    db.flush()

    if package.repository and db.get(RepositoryMapping, (package.id, package.repository)) is None:
        if db.get(Repository, package.repository) is None:
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            from sqlalchemy.dialects.sqlite import insert as sqlite_insert

            insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
            db.execute(
                insert(Repository)
                .values(url=package.repository, resolved_at=observed)
                .on_conflict_do_nothing()
            )
        confidence = (
            "declared_and_confirmed" if snapshot.status.get("github") == "ok" else "registry_declared"
        )
        db.add(
            RepositoryMapping(
                package_id=package.id,
                repository_url=package.repository,
                source_url=snapshot.registry_url,
                confidence=confidence,
                observed_at=observed,
            )
        )

    existing = {
        row.version: row for row in db.scalars(select(Version).where(Version.package_id == package.id))
    }
    for label, release_date, metadata in snapshot.releases:
        version = existing.get(label)
        if version is None:
            version = Version(package_id=package.id, version=label, observed_at=observed)
            db.add(version)
        version.published_at = release_date
        version.metadata_snapshot = metadata
    evidence = [
        (
            "registry",
            f"{snapshot.name} {snapshot.version}",
            snapshot.registry_url,
            snapshot.description or f"Registry metadata for version {snapshot.version}.",
            None,
            {"version": snapshot.version, "mode": mode},
        ),
        *snapshot.evidence,
    ]
    store_evidence(db, package, evidence, observed)
    if score:
        score_package(db, package)
    return package


def store_evidence(db: Session, package: Package, evidence: list, observed: datetime) -> None:
    known = dict(
        db.execute(select(Evidence.fingerprint, Evidence.id).where(Evidence.package_id == package.id)).all()
    )
    for kind, title, url, body, published, details in evidence:
        if package.mode == "fixture":
            url = "https://example.invalid/oss-sentinel-fixtures"
        fingerprint = digest(canonical([kind, title, url, body, details]))
        if fingerprint not in known:
            row = Evidence(
                package_id=package.id,
                kind=kind,
                title=title,
                source_url=url,
                body=body,
                fingerprint=fingerprint,
                published_at=published,
                observed_at=observed,
                details=details,
            )
            db.add(row)
            db.flush()
            known[fingerprint] = row.id
        if kind in {"advisory", "nvd"} and details.get("version") == package.version:
            record_key = (package.id, package.version, title, kind)
            match = db.get(AdvisoryMatch, record_key)
            if not match:
                match = AdvisoryMatch(
                    package_id=package.id,
                    version=package.version,
                    advisory_id=title,
                    source=kind,
                    observed_at=observed,
                )
                db.add(match)
            match.evidence_id = known[fingerprint]
            match.group_id = details.get("group") or details.get("alias")
    db.flush()


def ingest(
    packages: list[tuple[str, str, str | None]],
    *,
    fixture: Path | None = None,
    output: Path = Path(".state/events"),
    github: bool = True,
    nvd: bool = False,
    artifacts: bool = False,
    dependencies: bool = False,
) -> dict:
    started = now()
    start = time.monotonic()
    counts: Counter = Counter()
    mode = "fixture" if fixture else "public"
    errors = {}
    output.mkdir(parents=True, exist_ok=True)
    batch = str(uuid4())
    tmp = output / f"{batch}.tmp"
    destination = output / f"{batch}.jsonl"
    with Sources() as sources, tmp.open("w", encoding="utf-8") as file:
        entries = json.loads(fixture.read_text()) if fixture else [None] * len(packages)
        for index, (ecosystem, name, pinned) in enumerate(packages):
            observed = now()
            try:
                if fixture:
                    entry = entries[index]
                    raw = entry["registry"]
                    snapshot = registry_snapshot(ecosystem, name, raw, pinned)
                    add_advisories(snapshot, entry.get("advisories", []))
                    snapshot.status |= {"osv": "ok", "github": "fixture"}
                    records = [record("registry", name, snapshot.purl, snapshot.registry_url, raw, observed)]
                else:
                    snapshot, records = collect(
                        sources,
                        ecosystem,
                        name,
                        pinned,
                        observed,
                        fetch_github=github,
                        fetch_nvd=nvd,
                        fetch_artifacts=artifacts,
                        fetch_dependencies=dependencies,
                    )
                with Session(engine()) as db, db.begin():
                    publish(db, snapshot, observed, mode)
                for item in records:
                    file.write(canonical(item | {"batch_id": batch, "mode": mode}) + "\n")
                    counts[item["source"]] += 1
                counts["packages"] += 1
                counts["advisory_groups"] += len(snapshot.advisory_ids)
                counts["versions"] += len(snapshot.releases)
                counts["source_gaps"] += sum(
                    state in {"unavailable", "partial"} for state in snapshot.status.values()
                )
            except (SourceError, ValueError) as exc:
                errors[f"{ecosystem}:{name}"] = str(exc)
    tmp.replace(destination)
    if not fixture and (bucket := os.getenv("SENTINEL_LANDING_BUCKET")):
        import boto3

        boto3.client("s3").upload_file(str(destination), bucket, f"events/{destination.name}")
    report = {
        "counts": dict(counts),
        "storage_bytes": destination.stat().st_size,
        "elapsed_seconds": round(time.monotonic() - start, 3),
        "errors": errors,
        "mode": mode,
        "batch_id": batch,
    }
    with Session(engine()) as db, db.begin():
        db.add(
            IngestionRun(
                id=batch,
                source="batch",
                mode=mode,
                status="partial" if errors or counts["source_gaps"] else "complete",
                counts=report["counts"],
                elapsed_seconds=report["elapsed_seconds"],
                storage_bytes=report["storage_bytes"],
                started_at=started,
            )
        )
    return report
