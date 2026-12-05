from sqlalchemy.orm import Session

from backend.app.database import engine, now
from ingestion.pipeline import publish, registry_snapshot

from .client import get_package
from .schemas import PackageInfo


def collect_package(package_name: str) -> PackageInfo:
    snapshot = registry_snapshot("npm", package_name, get_package(package_name))
    return PackageInfo(
        name=snapshot.name,
        version=snapshot.version,
        description=snapshot.description,
        repository=f"https://github.com/{snapshot.repository}" if snapshot.repository else None,
        ecosystem="npm",
    )


def save_package(package: PackageInfo) -> None:
    snapshot = registry_snapshot("npm", package.name, get_package(package.name), package.version)
    with Session(engine()) as db, db.begin():
        publish(db, snapshot, now(), "public")
