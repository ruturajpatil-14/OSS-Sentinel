import json
import os
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import now, utc
from .models import Alert, Investigation, Job, Package, Score, Version

DEFAULT_POLICY = {
    "moderate": 25,
    "high": 50,
    "critical": 75,
    "alert_hours": 24,
    "advisory_points": 55,
    "extra_advisory_points": 10,
    "deprecated_points": 20,
    "lifecycle_points": 15,
    "burst_points": 35,
    "anomaly_points": 45,
    "dependency_points": 20,
    "release_multiplier": 3,
    "minimum_recent_releases": 4,
}


def policy() -> dict:
    overrides = json.loads(os.getenv("RISK_POLICY", "{}"))
    if not isinstance(overrides, dict) or any(key not in DEFAULT_POLICY for key in overrides):
        raise ValueError("RISK_POLICY contains invalid keys")
    values = DEFAULT_POLICY | overrides
    if not all(type(value) is int and 0 < value <= 720 for value in values.values()):
        raise ValueError("RISK_POLICY values must be positive integers up to 720")
    if not 0 < values["moderate"] < values["high"] < values["critical"] <= 100:
        raise ValueError("Risk thresholds must be increasing and at most 100")
    return values


def latest_score(db: Session, package_id: str) -> Score | None:
    return db.scalar(
        select(Score)
        .where(Score.package_id == package_id)
        .order_by(Score.created_at.desc(), Score.id.desc())
        .limit(1)
    )


def score_package(
    db: Session,
    package: Package,
    anomaly: float | None = None,
    attribution: list | None = None,
    model_version: str | None = None,
) -> Score:
    rules = policy()
    if db.bind and db.bind.dialect.name == "postgresql":
        db.scalar(select(Package.id).where(Package.id == package.id).with_for_update())
    previous = latest_score(db, package.id)
    versions = db.scalars(select(Version).where(Version.package_id == package.id)).all()
    assessed_at = now()
    cutoff = utc(package.observed_at)
    releases = [utc(v.published_at) for v in versions if v.published_at]
    recent = sum(cutoff - timedelta(days=30) < date <= cutoff for date in releases)
    earlier = sum(cutoff - timedelta(days=120) < date <= cutoff - timedelta(days=30) for date in releases)
    baseline = earlier / 3
    burst = (
        earlier >= 3
        and recent >= rules["minimum_recent_releases"]
        and recent >= baseline * rules["release_multiplier"]
    )
    factors = []
    behavior = rules["burst_points"] if burst else 0 if earlier >= 3 else None
    if burst:
        factors.append(
            {
                "feature": "release_frequency",
                "description": f"{recent} releases in 30 days compared with {baseline:.1f} per month in the prior 90 days.",
            }
        )
    if anomaly is not None:
        behavior = max(behavior or 0, round(min(max(anomaly, 0), 1) * rules["anomaly_points"]))
        factors.extend(attribution or [])
    advisory_ok = package.source_status.get("osv") == "ok"
    count = len(package.advisory_ids)
    exposure = (
        min(100, rules["advisory_points"] + (count - 1) * rules["extra_advisory_points"])
        if count
        else (0 if advisory_ok else None)
    )
    if count:
        factors.append(
            {
                "feature": "advisory_exposure",
                "description": f"{count} distinct advisory groups match {package.version}.",
            }
        )
    current = next((v for v in versions if v.version == package.version), None)
    static: int | None = None
    if current and package.ecosystem == "npm":
        static = 0
        if current.metadata_snapshot.get("deprecated"):
            static += rules["deprecated_points"]
            factors.append(
                {"feature": "deprecation", "description": "The registry marks this version as deprecated."}
            )
        prior = sorted(
            (
                v
                for v in versions
                if v.version != current.version
                and v.published_at
                and current.published_at
                and utc(v.published_at) < utc(current.published_at)
            ),
            key=lambda v: utc(v.published_at),
            reverse=True,
        )
        if prior and current.metadata_snapshot.get("lifecycle") != prior[0].metadata_snapshot.get(
            "lifecycle"
        ):
            static += rules["lifecycle_points"]
            factors.append(
                {
                    "feature": "lifecycle_change",
                    "description": "Recorded install lifecycle script fingerprints differ from the previous release.",
                }
            )
    matched_dependencies = sum(bool(details.get("advisories")) for details in package.dependencies.values())
    dependency = None
    if matched_dependencies:
        dependency = min(100, rules["dependency_points"] * matched_dependencies)
        factors.append(
            {
                "feature": "dependency_exposure",
                "description": f"{matched_dependencies} exact direct dependency declarations match advisories.",
            }
        )
    elif current and (not package.dependencies or package.source_status.get("dependencies") == "ok"):
        dependency = 0
    dimensions = {
        "behavioral": behavior,
        "vulnerability": exposure,
        "dependency": dependency,
        "static": static,
    }
    value = min(100, (behavior or 0) + (exposure or 0) + (static or 0) + (dependency or 0))
    level = next((label for label in ("critical", "high", "moderate") if value >= rules[label]), "low")
    coverage = round(sum(value is not None for value in dimensions.values()) / len(dimensions), 2)
    if (
        previous
        and (previous.value, previous.dimensions, previous.factors, previous.model_version)
        == (value, dimensions, factors, model_version)
        and previous.package_version == package.version
        and utc(package.observed_at) <= utc(previous.created_at)
    ):
        return previous
    score = Score(
        package_id=package.id,
        value=value,
        level=level,
        coverage=coverage,
        dimensions=dimensions,
        factors=factors,
        model_version=model_version,
        package_version=package.version,
        created_at=assessed_at,
    )
    db.add(score)
    db.flush()
    if level in {"high", "critical"}:
        recent_alert = db.scalar(
            select(Alert.id)
            .where(
                Alert.package_id == package.id,
                Alert.severity == level,
                Alert.created_at >= assessed_at - timedelta(hours=rules["alert_hours"]),
            )
            .limit(1)
        )
        if not recent_alert:
            db.add(
                Alert(
                    package_id=package.id,
                    score_id=score.id,
                    severity=level,
                    title=f"{package.name} reached {level} review priority",
                )
            )
            active = db.scalar(
                select(Investigation.id)
                .where(
                    Investigation.package_id == package.id,
                    Investigation.status.in_(["queued", "running", "review"]),
                )
                .limit(1)
            )
            if not active:
                investigation = Investigation(package_id=package.id)
                db.add(investigation)
                db.flush()
                db.add(Job(kind="investigation", target=investigation.id))
    return score
