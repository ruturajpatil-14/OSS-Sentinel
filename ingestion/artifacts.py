import base64
import gzip
import hashlib
import hmac
import io
import json
import tarfile
from pathlib import PurePosixPath
from urllib.parse import quote

from .sources import SourceError, Sources, exact_version, identity

MAX_COMPRESSED = 8_000_000
MAX_EXPANDED = 25_000_000


def inspect_archive(data: bytes, identity_key: tuple[str, str], integrity: str) -> dict:
    if not integrity.startswith("sha512-") or len(data) > MAX_COMPRESSED:
        raise SourceError("Unsupported npm archive integrity or size")
    checksum = base64.b64encode(hashlib.sha512(data).digest()).decode()
    if not hmac.compare_digest(checksum, integrity.removeprefix("sha512-")):
        raise SourceError("npm archive did not match the registry checksum")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as encoded:
            decoded = encoded.read(MAX_EXPANDED + 1)
        if len(decoded) > MAX_EXPANDED:
            raise SourceError("npm archive exceeds the decoded size limit")
        count = links = binaries = 0
        manifest = None
        with tarfile.open(fileobj=io.BytesIO(decoded), mode="r:") as archive:
            for member in archive:
                count += 1
                path = PurePosixPath(member.name)
                if count > 10000 or path.is_absolute() or ".." in path.parts or "\\" in member.name:
                    raise SourceError("npm archive exceeds member limits or contains an unsafe member path")
                if member.issym() or member.islnk():
                    links += 1
                if member.isfile() and path.suffix in {".node", ".so", ".dll", ".dylib", ".wasm", ".exe"}:
                    binaries += 1
                if member.name == "package/package.json":
                    if manifest is not None or member.size > 200_000 or not member.isfile():
                        raise SourceError("npm archive contains a duplicate or invalid manifest")
                    raw = archive.extractfile(member)
                    if not raw:
                        raise SourceError("npm manifest is unavailable")
                    manifest = json.loads(raw.read())
        if not isinstance(manifest, dict) or (manifest.get("name"), manifest.get("version")) != identity_key:
            raise SourceError("npm archive manifest does not match the registry identity")
        return {
            "integrity_verified": True,
            "member_count": count,
            "link_count": links,
            "native_or_wasm_count": binaries,
            "compressed_bytes": len(data),
            "decoded_bytes": len(decoded),
        }
    except (tarfile.TarError, OSError, EOFError, RecursionError, ValueError) as exc:
        raise SourceError("Invalid npm archive") from exc


def inspect_npm(sources: Sources, name: str, version: str, integrity: str) -> tuple[str, dict]:
    name, _ = identity("npm", name)
    if not exact_version("npm", version) or not isinstance(integrity, str):
        raise SourceError("An exact version and integrity metadata are required")
    leaf = name.rsplit("/", 1)[-1]
    url = f"https://registry.npmjs.org/{quote(name, safe='@/')}/-/{leaf}-{quote(version, safe='')}.tgz"
    data = sources.request(url, limit=MAX_COMPRESSED, binary=True)
    return url, inspect_archive(data, (name, version), integrity)
