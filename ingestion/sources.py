import gzip
import io
import os
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlsplit

import httpx
import semver
from packageurl import PackageURL
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

HOSTS = {
    "registry.npmjs.org",
    "pypi.org",
    "api.github.com",
    "api.osv.dev",
    "services.nvd.nist.gov",
    "data.gharchive.org",
}
NPM_NAME = re.compile(r"(?:@[a-z0-9][a-z0-9._~-]*/)?[a-z0-9][a-z0-9._~-]*")
PYPI_NAME = re.compile(r"[a-z0-9][a-z0-9._-]*", re.I)
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
ADVISORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,95}")
EVENT_TYPES = frozenset(
    (
        "PushEvent",
        "PullRequestEvent",
        "IssuesEvent",
        "IssueCommentEvent",
        "CreateEvent",
        "DeleteEvent",
        "ForkEvent",
        "WatchEvent",
        "ReleaseEvent",
        "MemberEvent",
    )
)


class SourceError(Exception):
    pass


def identity(ecosystem: str, name: str) -> tuple[str, str]:
    if not isinstance(name, str) or len(name) > 214:
        raise ValueError("Invalid package name")
    if ecosystem == "npm" and NPM_NAME.fullmatch(name):
        scope, sep, leaf = name.rpartition("/")
        return name, PackageURL(type="npm", namespace=scope if sep else None, name=leaf).to_string()
    if ecosystem == "PyPI" and PYPI_NAME.fullmatch(name):
        canonical = canonicalize_name(name)
        return canonical, PackageURL(type="pypi", name=canonical).to_string()
    raise ValueError("Invalid package name or ecosystem")


def exact_version(ecosystem: str, value: object) -> bool:
    if not isinstance(value, str) or len(value) > 160:
        return False
    if ecosystem == "npm":
        return semver.Version.is_valid(value)
    try:
        Version(value)
    except InvalidVersion:
        return False
    return ecosystem == "PyPI"


def timestamp(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result.astimezone(timezone.utc) if result.tzinfo else result.replace(tzinfo=timezone.utc)


def github_repo(value: object) -> str | None:
    if isinstance(value, dict):
        value = value.get("url")
    if not isinstance(value, str) or len(value) > 1000:
        return None
    value = value.removeprefix("git+")
    if value.startswith("git@github.com:"):
        value = "https://github.com/" + value.split(":", 1)[1]
    try:
        parsed = urlsplit(value)
        if parsed.hostname != "github.com" or parsed.username or parsed.password:
            return None
        parts = parsed.path.strip("/").split("/")
        if len(parts) > 2:
            return None
        path = "/".join(parts).removesuffix(".git")
    except ValueError:
        return None
    if REPO.fullmatch(path) and all(part not in {".", ".."} for part in parts):
        return path.lower()
    return None


def retry_seconds(header: str | None, attempt: int) -> float:
    if not header:
        return float(2**attempt)
    try:
        return max(float(header), 0)
    except ValueError:
        try:
            return max((parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds(), 0)
        except (TypeError, ValueError):
            return float(2**attempt)


class Sources:
    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.client = httpx.Client(
            timeout=httpx.Timeout(12, connect=5),
            follow_redirects=False,
            headers={"User-Agent": "OSS-Sentinel/0.1"},
            transport=transport,
        )
        self.cache: dict[str, tuple[str, object]] = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def request(
        self,
        url: str,
        *,
        method: str = "GET",
        body=None,
        params=None,
        limit: int = 12_000_000,
        binary: bool = False,
    ):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in HOSTS
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            raise SourceError("Source URL is outside the allowlist")
        headers = {}
        cache_key = str(httpx.URL(url, params=params)) if params else url
        cached = self.cache.get(cache_key) if method == "GET" else None
        if cached:
            headers["If-None-Match"] = cached[0]
        if parsed.hostname == "api.github.com" and (token := os.getenv("GITHUB_TOKEN")):
            headers["Authorization"] = f"Bearer {token}"
        if parsed.hostname == "services.nvd.nist.gov" and (token := os.getenv("NVD_API_KEY")):
            headers["apiKey"] = token
        for attempt in range(3):
            try:
                with self.client.stream(method, url, params=params, json=body, headers=headers) as response:
                    if response.status_code == 304 and cached:
                        return cached[1]
                    if response.status_code in {429, 500, 502, 503, 504}:
                        delay = retry_seconds(response.headers.get("Retry-After"), attempt)
                        if attempt == 2 or delay > 8:
                            raise SourceError(f"{parsed.hostname} returned {response.status_code}")
                    elif response.status_code == 403 and response.headers.get("X-RateLimit-Remaining") == "0":
                        raise SourceError(f"{parsed.hostname} rate limit exhausted")
                    else:
                        if response.status_code != 200:
                            raise SourceError(f"{parsed.hostname} returned {response.status_code}")
                        data = bytearray()
                        for block in response.iter_bytes(chunk_size=65_536):
                            data.extend(block)
                            if len(data) > limit:
                                raise SourceError(f"{parsed.hostname} exceeded response size limit")
                        if binary:
                            return bytes(data)
                        import json

                        result = json.loads(data)
                        if method == "GET" and (etag := response.headers.get("ETag")) and len(data) < 250_000:
                            if len(self.cache) >= 128:
                                self.cache.pop(next(iter(self.cache)))
                            self.cache[cache_key] = (etag, result)
                        return result
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt == 2:
                    raise SourceError(f"{parsed.hostname} connection failed") from exc
                delay = 2**attempt
            except (ValueError, RecursionError) as exc:
                raise SourceError(f"{parsed.hostname} returned malformed data") from exc
            time.sleep(delay)
        raise SourceError("Retry budget exhausted")

    def npm(self, name: str):
        name, _ = identity("npm", name)
        return self.request("https://registry.npmjs.org/" + quote(name, safe="@"), limit=40_000_000)

    def pypi(self, name: str):
        name, _ = identity("PyPI", name)
        return self.request("https://pypi.org/pypi/" + quote(name, safe="") + "/json")

    def github(self, repository: str, resource: str = "", pages: int = 1):
        if not REPO.fullmatch(repository) or resource not in {
            "",
            "commits",
            "releases",
            "contributors",
            "events",
        }:
            raise ValueError("Unsupported GitHub resource")
        url = "https://api.github.com/repos/" + repository + ("/" + resource if resource else "")
        if not resource:
            return self.request(url)
        rows = []
        for page in range(1, min(pages, 5) + 1):
            batch = self.request(url, params={"per_page": 30, "page": page})
            if not isinstance(batch, list):
                raise SourceError("GitHub page is not a list")
            rows.extend(batch)
            if len(batch) < 30:
                break
        return rows

    def osv(self, ecosystem: str, name: str, version: str) -> list[dict]:
        name, _ = identity(ecosystem, name)
        if not exact_version(ecosystem, version):
            raise ValueError("OSV queries require an exact version")
        query = {"package": {"ecosystem": ecosystem, "name": name}, "version": version}
        items: list[dict] = []
        for _ in range(10):
            result = self.request("https://api.osv.dev/v1/query", method="POST", body=query)
            if not isinstance(result, dict) or not isinstance(result.get("vulns", []), list):
                raise SourceError("Invalid OSV result")
            items.extend(item for item in result.get("vulns", []) if isinstance(item, dict))
            if not result.get("next_page_token"):
                return items
            query["page_token"] = result["next_page_token"]
        raise SourceError("OSV page limit exceeded")

    def osv_batch(self, dependencies: list[tuple[str, str, str]]) -> list[list[dict]]:
        output = []
        for start in range(0, len(dependencies), 100):
            batch = dependencies[start : start + 100]
            queries = [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in batch]
            response = self.request(
                "https://api.osv.dev/v1/querybatch", method="POST", body={"queries": queries}
            )
            results = response.get("results", []) if isinstance(response, dict) else []
            if not isinstance(results, list) or len(results) != len(batch):
                raise SourceError("Invalid OSV batch result")
            for identity_key, result in zip(batch, results, strict=True):
                vulnerabilities = result.get("vulns", []) if isinstance(result, dict) else None
                if not isinstance(vulnerabilities, list) or any(
                    not isinstance(item, dict)
                    or not isinstance(item.get("id"), str)
                    or not ADVISORY.fullmatch(item["id"])
                    for item in vulnerabilities
                ):
                    raise SourceError("Invalid OSV batch result")
                output.append(self.osv(*identity_key) if result.get("next_page_token") else vulnerabilities)
        return output

    def nvd(self, cve: str):
        if not re.fullmatch(r"CVE-\d{4}-\d{4,}", cve):
            raise ValueError("Invalid CVE identifier")
        return self.request("https://services.nvd.nist.gov/rest/json/cves/2.0", params={"cveId": cve})

    def archive(self, hour: datetime, repositories: set[str], quarantine, max_events: int = 1_000_000):
        hour = hour.astimezone(timezone.utc)
        key = f"{hour:%Y-%m-%d}-{hour.hour}"
        url = f"https://data.gharchive.org/{key}.json.gz"
        compressed = self.request(url, binary=True, limit=130_000_000)
        import json

        decoded = 0
        with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
            for index in range(max_events + 1):
                line = stream.readline(1_000_000)
                if not line:
                    break
                decoded += len(line)
                if index == max_events or decoded > 700_000_000 or not line.endswith(b"\n"):
                    raise SourceError("GH Archive event or decoded size limit exceeded")
                try:
                    event = json.loads(line)
                    if not isinstance(event, dict):
                        raise ValueError("expected an object")
                    repo = event.get("repo")
                    if (
                        isinstance(repo, dict)
                        and str(repo.get("name", "")).lower() in repositories
                        and event.get("type") in EVENT_TYPES
                        and event.get("id")
                        and timestamp(event.get("created_at"))
                    ):
                        yield url, event
                except (ValueError, RecursionError):
                    quarantine(index + 1, line[:1024])


def archive_hours(start: datetime, end: datetime):
    if (
        start.tzinfo is None
        or end.tzinfo is None
        or start.minute
        or start.second
        or start.microsecond
        or end.minute
        or end.second
        or end.microsecond
        or end <= start
        or end - start > timedelta(hours=24)
    ):
        raise ValueError("Specify UTC-aligned start and end up to 24 hours apart")
    current = start.astimezone(timezone.utc)
    while current < end:
        yield current
        current += timedelta(hours=1)


def matches_osv(ecosystem: str, name: str, version: str, advisory: dict) -> bool | None:
    """Match explicit versions or supported OSV package ranges. Unknown rules return None."""
    name, _ = identity(ecosystem, name)
    if not exact_version(ecosystem, version):
        return None
    if advisory.get("withdrawn"):
        return False

    def compare(boundary: str) -> int:
        if ecosystem == "npm":
            return semver.Version.parse(version).compare(boundary)
        observed, other = Version(version), Version(boundary)
        return int(observed > other) - int(observed < other)

    unknown = False
    for item in advisory.get("affected", []):
        if not isinstance(item, dict) or not isinstance(item.get("package"), dict):
            continue
        fields = item["package"]
        if fields.get("ecosystem") != ecosystem:
            continue
        try:
            if identity(ecosystem, fields.get("name"))[0] != name:
                continue
        except ValueError:
            continue
        for value in item.get("versions", []):
            if exact_version(ecosystem, value) and compare(value) == 0:
                return True
        for span in item.get("ranges", []):
            if not isinstance(span, dict) or span.get("type") not in {
                "SEMVER" if ecosystem == "npm" else "ECOSYSTEM",
                "ECOSYSTEM",
            }:
                unknown = True
                continue
            inside = False
            try:
                for event in span.get("events", []):
                    if not isinstance(event, dict) or len(event) != 1:
                        raise ValueError("Invalid range event")
                    key, value = next(iter(event.items()))
                    if key == "introduced":
                        inside = value == "0" or compare(value) >= 0
                    elif key in {"fixed", "limit", "last_affected"}:
                        order = compare(value)
                        if inside and (order <= 0 if key == "last_affected" else order < 0):
                            return True
                        inside = False
                    else:
                        raise ValueError("Unsupported range event")
                if inside:
                    return True
            except (TypeError, ValueError):
                unknown = True
    return None if unknown else False
