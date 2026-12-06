import json
import os
import re
import tomllib
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from pathlib import PurePosixPath
from typing import Literal

from packageurl import PackageURL
from packaging.requirements import InvalidRequirement, Requirement
from sqlalchemy import select
from sqlalchemy.orm import Session

from ingestion.sources import ADVISORY, SourceError, Sources, exact_version, identity

from .models import Package
from .risk import latest_score

MAX_UPLOAD = 1_048_576
MAX_DEPENDENCIES = 1500
MAX_RELATIONSHIPS = 10_000
CYCLONEDX_FILENAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}\.cdx\.json")
PIP_HASH_START = re.compile(r"(?<!\S)--hash(?=[=\s]|$)")
PIP_HASH_OPTION = re.compile(
    r"""--hash(?:=|[ \t]+)(?P<quote>['"]?)"""
    r"(?:sha256:[0-9a-fA-F]{64}|sha384:[0-9a-fA-F]{96}|sha512:[0-9a-fA-F]{128})"
    r"(?P=quote)"
)
SUPPORTED = {
    "package.json",
    "package-lock.json",
    "requirements.txt",
    "pyproject.toml",
    "poetry.lock",
    "uv.lock",
    "bom.json",
    "cyclonedx.json",
}


def advisory_lookup_mode() -> Literal["auto", "opt_in", "cached"]:
    mode = os.getenv("SENTINEL_SCAN_REMOTE", "true").strip().lower()
    if mode == "true":
        return "auto"
    return "opt_in" if mode == "opt_in" else "cached"


def permits_advisory_lookup(requested: bool | None) -> bool:
    mode = advisory_lookup_mode()
    return (mode == "auto" and requested is not False) or (mode == "opt_in" and requested is True)


@dataclass(frozen=True)
class Dependency:
    ecosystem: str
    name: str
    purl: str
    requested: str
    version: str | None
    relationship: str
    location: str | None = None
    marker: str | None = None
    requires: tuple[str, ...] | None = None
    graph_source: str | None = None


def dependency(
    ecosystem: str,
    name: str,
    spec: str,
    relationship: str,
    location: str | None = None,
    marker: str | None = None,
) -> Dependency:
    normalized, purl = identity(ecosystem, name)
    if not isinstance(spec, str) or len(spec) > 1000:
        raise ValueError("Invalid dependency specifier")
    exact = spec.removeprefix("==").strip()
    return Dependency(
        ecosystem,
        normalized,
        purl,
        spec,
        exact if exact_version(ecosystem, exact) else None,
        relationship,
        location,
        marker,
    )


def from_requirement(value: str, relationship: str) -> Dependency:
    try:
        parsed = Requirement(value)
    except InvalidRequirement as exc:
        raise ValueError("Unsupported Python requirement") from exc
    spec = "direct reference" if parsed.url else str(parsed.specifier)
    return dependency(
        "PyPI", parsed.name, spec, relationship, marker=str(parsed.marker) if parsed.marker else None
    )


def requirements_file(content: str) -> Iterator[Dependency]:
    fragments: list[str] = []
    start = 1
    for number, line in enumerate(content.splitlines(), start=1):
        if not fragments:
            start = number
        if not line.lstrip().startswith("#") and (len(line) - len(line.rstrip("\\"))) % 2:
            fragments.append(line[:-1])
            continue
        if fragments:
            fragments.append(line)
            line = "".join(fragments)
            fragments.clear()
        statement = re.split(r"(?<=\s)#", line.strip(), maxsplit=1)[0].rstrip()
        if not statement or statement.startswith("#") or statement == "--require-hashes":
            continue
        if statement.startswith("-"):
            raise ValueError(
                f"Unsupported pip directive on line {start}. Upload a self-contained requirements file."
            )

        # Peel off validated hash options from the end, preserving quoted markers and URL fragments.
        end = len(statement)
        for option in reversed(list(PIP_HASH_START.finditer(statement))):
            if not PIP_HASH_OPTION.fullmatch(statement[option.start() : end].rstrip()):
                break
            end = option.start()
        try:
            yield from_requirement(statement[:end].rstrip(), "declared")
        except ValueError as exc:
            raise ValueError(f"Unsupported Python requirement on line {start}") from exc
    if fragments:
        raise ValueError(f"Unfinished Python requirement starting on line {start}")


def manifest_dependencies(data: dict):
    for group in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        dependencies = data.get(group, {})
        if not isinstance(dependencies, dict):
            raise ValueError("Invalid npm dependency map")
        for name, spec in dependencies.items():
            yield dependency("npm", name, spec, group)


def legacy_dependencies(items: dict, prefix: str = "", depth: int = 0):
    if not isinstance(items, dict) or depth > 40:
        raise ValueError("Invalid or excessively nested npm lockfile")
    for name, item in items.items():
        if not isinstance(item, dict):
            raise ValueError("Invalid npm lockfile entry")
        normalized, _ = identity("npm", name)
        path = f"{prefix}node_modules/{normalized}"
        version = item.get("version")
        if isinstance(version, str) and exact_version("npm", version):
            # v1 does not identify which hoisted top-level packages were directly declared.
            yield dependency(
                "npm", normalized, version, "declared status unknown" if depth == 0 else "transitive", path
            )
        yield from legacy_dependencies(item.get("dependencies", {}), path + "/", depth + 1)


def lock_dependencies(data: dict):
    if data.get("lockfileVersion") == 1:
        yield from legacy_dependencies(data.get("dependencies", {}))
        return
    packages = data.get("packages")
    if not isinstance(packages, dict) or data.get("lockfileVersion") not in {2, 3}:
        raise ValueError("package-lock.json must use lockfile version 2 or 3")
    root = packages.get("", {})
    if not isinstance(root, dict):
        raise ValueError("Invalid npm root package")
    direct = {item.name: item.relationship for item in manifest_dependencies(root)}
    resolved = {}
    for path, item in packages.items():
        if not path or not isinstance(item, dict):
            continue
        if len(path) > 4096 or path.startswith("/") or "\\" in path or ".." in PurePosixPath(path).parts:
            raise ValueError("Invalid npm lockfile path")
        if item.get("link") or not path.startswith("node_modules/"):
            continue
        name = path.split("node_modules/")[-1]
        if not exact_version("npm", item.get("version")):
            continue
        relationship = direct.get(name, "transitive") if path == f"node_modules/{name}" else "transitive"
        resolved[path] = dependency("npm", name, item["version"], relationship, path)
        if len(resolved) > MAX_DEPENDENCIES:
            raise ValueError(f"Manifest exceeds {MAX_DEPENDENCIES} dependencies")
    edges = 0
    for path, row in resolved.items():
        names = {child.name for child in manifest_dependencies(packages[path])}
        candidates = set()
        for name in names:
            directory = path
            while directory:
                candidate = f"{directory}/node_modules/{name}"
                if candidate in resolved:
                    break
                directory = directory.rpartition("/node_modules/")[0]
            else:
                candidate = f"node_modules/{name}"
            if candidate in resolved:
                candidates.add(candidate)
        edges += len(candidates)
        if edges > MAX_RELATIONSHIPS:
            raise ValueError("Lockfile exceeds 10,000 resolved dependency relationships")
        yield replace(row, requires=tuple(sorted(candidates)))


def cyclonedx_dependencies(data: dict) -> Iterator[Dependency]:
    if data.get("bomFormat") != "CycloneDX" or data.get("specVersion") not in {"1.4", "1.5", "1.6", "1.7"}:
        raise ValueError("Use a CycloneDX JSON document with spec version 1.4, 1.5, 1.6 or 1.7")
    root = data.get("metadata", {}).get("component", {}).get("bom-ref")
    pending = data.get("components", [])
    if not isinstance(pending, list):
        raise ValueError("Invalid CycloneDX component list")
    pending = list(reversed(pending))
    rows: list[tuple[str | None, Dependency]] = []
    refs = set()
    count = 0
    while pending:
        count += 1
        if count > MAX_DEPENDENCIES:
            raise ValueError(f"Manifest exceeds {MAX_DEPENDENCIES} dependencies")
        item = pending.pop()
        children = item.get("components", [])
        if not isinstance(children, list):
            raise ValueError("Invalid CycloneDX component list")
        pending.extend(reversed(children))
        ref = item.get("bom-ref")
        if ref is not None:
            if not isinstance(ref, str) or not ref or len(ref) > 512 or ref in refs or ref == root:
                raise ValueError("Invalid or duplicate CycloneDX component reference")
            refs.add(ref)
        if not (purl := item.get("purl")):
            continue
        if not isinstance(purl, str) or len(purl) > 512:
            raise ValueError("Invalid CycloneDX package URL")
        try:
            identity_ref = PackageURL.from_string(purl)
        except ValueError as exc:
            raise ValueError("Invalid CycloneDX package URL") from exc
        ecosystem = {"npm": "npm", "pypi": "PyPI"}.get(identity_ref.type)
        if not ecosystem:
            continue
        name = "/".join(part for part in (identity_ref.namespace, identity_ref.name) if part)
        declared = item.get("version")
        if identity_ref.version and declared and identity_ref.version != declared:
            raise ValueError("CycloneDX component version differs from its package URL")
        rows.append((ref, dependency(ecosystem, name, identity_ref.version or declared or "", "locked")))

    graph = data.get("dependencies", [])
    if not isinstance(graph, list) or len(graph) > MAX_DEPENDENCIES + 1:
        raise ValueError("Invalid CycloneDX dependency list")
    edges: dict[str, set[str]] = {}
    edge_count = 0
    for entry in graph:
        ref = entry.get("ref")
        targets = entry.get("dependsOn", [])
        if not isinstance(ref, str) or not ref or ref in edges or not isinstance(targets, list):
            raise ValueError("Invalid or duplicate CycloneDX dependency reference")
        if any(not isinstance(target, str) or not target for target in targets):
            raise ValueError("Invalid CycloneDX dependency target")
        edge_count += len(targets)
        if edge_count > MAX_RELATIONSHIPS:
            raise ValueError("CycloneDX document exceeds 10,000 dependency relationships")
        edges[ref] = set(targets)

    known = {ref: f"component-{index}" for index, (ref, _) in enumerate(rows) if ref is not None}
    # A mixed or incomplete graph still provides an inventory of the supported packages.
    known_refs = set(known)
    if (
        not isinstance(root, str)
        or not root
        or len(known) != count
        or set(edges) != known_refs | {root}
        or any(not targets <= known_refs for targets in edges.values())
    ):
        yield from (row for _, row in rows)
        return

    reachable = set(edges[root])
    unchecked = list(reachable)
    while unchecked:
        fresh = edges[unchecked.pop()] - reachable
        reachable.update(fresh)
        unchecked.extend(fresh)
    for ref, row in rows:
        assert ref is not None
        relationship = "direct" if ref in edges[root] else "transitive" if ref in reachable else "locked"
        yield replace(
            row,
            relationship=relationship,
            location=known[ref],
            requires=tuple(sorted(known[target] for target in edges[ref])),
            graph_source="cyclonedx",
        )


def parse_manifest(filename: str, body: bytes) -> list[dict]:
    if (
        (filename not in SUPPORTED and not CYCLONEDX_FILENAME.fullmatch(filename))
        or not body
        or len(body) > MAX_UPLOAD
    ):
        raise ValueError("Unsupported manifest or upload size")
    try:
        content = body.decode("utf-8-sig")
        if "\x00" in content:
            raise ValueError("Manifest contains binary data")
        if filename.endswith(".json"):
            decoded = json.loads(content)
            if not isinstance(decoded, dict):
                raise ValueError("Manifest must contain a JSON object")
            if filename == "package.json":
                rows = manifest_dependencies(decoded)
            elif filename == "package-lock.json":
                rows = lock_dependencies(decoded)
            else:
                rows = cyclonedx_dependencies(decoded)
        elif filename == "requirements.txt":
            rows = requirements_file(content)
        else:
            decoded = tomllib.loads(content)
            if filename == "pyproject.toml":
                project = decoded.get("project", {})
                groups = {"direct": project.get("dependencies", [])}
                groups.update(
                    {
                        f"optional:{key}": value
                        for key, value in project.get("optional-dependencies", {}).items()
                    }
                )
                rows = (
                    from_requirement(value, group) for group, values in groups.items() for value in values
                )
            else:
                rows = (
                    dependency("PyPI", item["name"], item["version"], "locked")
                    for item in decoded.get("package", [])
                )
        result: list[dict] = []
        for row in rows:
            if len(result) >= MAX_DEPENDENCIES:
                raise ValueError(f"Manifest exceeds {MAX_DEPENDENCIES} dependencies")
            result.append(asdict(row))
        return result
    except (AttributeError, KeyError, TypeError, RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Malformed dependency manifest") from exc


def assess(
    db: Session, dependencies: list[dict], sources: Sources, *, query_external: bool = True
) -> list[dict]:
    known = {
        row.purl: row
        for row in db.scalars(
            select(Package).where(Package.purl.in_(set(item["purl"] for item in dependencies)))
        )
    }
    exact = sorted(
        {(item["ecosystem"], item["name"], item["version"]) for item in dependencies if item["version"]}
    )
    advisory_map = {}
    if exact and query_external:
        try:
            advisory_map = dict(zip(exact, sources.osv_batch(exact), strict=True))
        except (SourceError, ValueError):
            pass
    results = []
    for item in dependencies:
        package = known.get(item["purl"])
        score = latest_score(db, package.id) if package and package.version == item["version"] else None
        key = (item["ecosystem"], item["name"], item["version"])
        advisory_ids = None
        advisory_source = None
        if key in advisory_map:
            advisory_source = "osv"
            advisory_ids = sorted(
                {
                    row["id"]
                    for row in advisory_map[key]
                    if isinstance(row, dict)
                    and isinstance(row.get("id"), str)
                    and ADVISORY.fullmatch(row["id"])
                    and not row.get("withdrawn")
                }
            )
        elif score and package and package.mode == "public" and package.source_status.get("osv") == "ok":
            advisory_source = "cache"
            advisory_ids = package.advisory_ids
        status = "checked" if advisory_ids is not None else "unavailable" if item["version"] else "unresolved"
        results.append(
            item
            | {
                "advisory_status": status,
                "advisory_source": advisory_source,
                "advisories": advisory_ids,
                "package_id": package.id if package else None,
                "behavioral_risk": score.dimensions.get("behavioral") if score else None,
                "recommendation": (
                    "Review the matched advisories and compare a supported upgrade."
                    if advisory_ids
                    else "Resolve an installed version to check exposure."
                    if status == "unresolved"
                    else (
                        "Retry advisory lookup when the source is available."
                        if query_external
                        else "Run an OSV lookup where available for this exact version."
                    )
                    if status == "unavailable"
                    else "Keep this version under routine advisory monitoring."
                ),
            }
        )
    return results
