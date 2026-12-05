from collections import defaultdict, deque
from uuid import NAMESPACE_URL, uuid5

from packageurl import PackageURL

DIRECT = {"dependencies", "devDependencies", "optionalDependencies", "peerDependencies"}


def inventory(rows: list[dict]) -> tuple[list[dict], dict[str, list[str]]]:
    components = []
    locations = {row["location"]: f"dep-{i}" for i, row in enumerate(rows) if row.get("location")}
    edges = {}
    for index, row in enumerate(rows):
        ref = f"dep-{index}"
        identity = PackageURL.from_string(row["purl"])
        component = {
            "type": "library",
            "bom-ref": ref,
            "name": identity.name,
            "purl": PackageURL(
                type=identity.type, namespace=identity.namespace, name=identity.name, version=row["version"]
            ).to_string(),
            "properties": [{"name": "oss-sentinel:relationship", "value": row["relationship"]}],
        }
        if identity.namespace:
            component["group"] = identity.namespace
        if row["version"]:
            component["version"] = row["version"]
        if row.get("location"):
            component["properties"].append({"name": "oss-sentinel:lockfile-path", "value": row["location"]})
        if row.get("requires") is not None:
            edges[ref] = sorted(locations[path] for path in row["requires"] if path in locations)
        components.append(component)
    if edges:
        edges["application"] = [f"dep-{i}" for i, row in enumerate(rows) if row["relationship"] in DIRECT]
    return components, edges


def cyclonedx(scan_id: str, filename: str, rows: list[dict]) -> dict:
    components, edges = inventory(rows)
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{uuid5(NAMESPACE_URL, 'oss-sentinel:scan:' + scan_id)}",
        "version": 1,
        "metadata": {
            "component": {"type": "application", "bom-ref": "application", "name": filename},
            "properties": [
                {
                    "name": "oss-sentinel:graph-coverage",
                    "value": "resolved npm lockfile paths" if edges else "inventory only",
                }
            ],
        },
        "components": components,
        **(
            {"dependencies": [{"ref": ref, "dependsOn": targets} for ref, targets in edges.items()]}
            if edges
            else {}
        ),
    }


def impact(rows: list[dict], dependency: str) -> dict:
    components, edges = inventory(rows)
    reverse: dict[str, list[str]] = defaultdict(list)
    for parent, children in edges.items():
        for child in children:
            reverse[child].append(parent)
    reached = {dependency: 0}
    queue = deque([dependency])
    while queue:
        child = queue.popleft()
        for parent in reverse[child]:
            if parent not in reached:
                reached[parent] = reached[child] + 1
                queue.append(parent)
    return {
        "coverage": "resolved_paths" if edges else "inventory_only",
        "reaches_application": "application" in reached if edges else None,
        "dependents": [
            {"ref": row["bom-ref"], "purl": row["purl"], "distance": reached[row["bom-ref"]]}
            for row in components
            if row["bom-ref"] in reached and row["bom-ref"] != dependency
        ],
    }
