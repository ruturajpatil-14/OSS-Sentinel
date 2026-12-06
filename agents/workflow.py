from typing import TypedDict
from urllib.parse import urlsplit

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Evidence, Investigation, Package
from backend.app.risk import latest_score
from ingestion.sources import timestamp
from knowledge.retrieval import citation

from .checkpoints import checkpoints, enabled


class State(TypedDict, total=False):
    package_id: str
    version: str
    score: dict
    evidence: list[dict]
    report: dict
    missing: list[str]


def construct(bind, package: Package, on_step, saver=None):
    def research(_: State) -> dict:
        on_step("research", "Collected registry and advisory evidence")
        with Session(bind) as db:
            rows = db.scalars(
                select(Evidence)
                .where(Evidence.package_id == package.id)
                .order_by(Evidence.observed_at.desc(), Evidence.kind, Evidence.id)
                .limit(300)
            ).all()
        rows = sorted(rows, key=lambda row: {"advisory": 0, "registry": 1}.get(row.kind, 2))
        selected: dict[tuple[str, str], Evidence] = {}
        for row in rows:
            if row.kind in {"registry", "advisory"} and row.details.get("version") != package.version:
                continue
            if row.kind == "advisory" and (row.details.get("group") or row.title) not in package.advisory_ids:
                continue
            key = (row.kind, row.title if row.kind in {"registry", "advisory", "nvd"} else row.id)
            selected.setdefault(key, row)
            if len(selected) >= 12:
                break
        missing = [
            key for key in ("osv", "github") if package.source_status.get(key) not in {"ok", "fixture"}
        ]
        if not selected:
            missing.append("evidence")
        return {"evidence": [citation(row) for row in selected.values()], "missing": missing}

    def assess(_: State) -> dict:
        on_step("risk", "Read stored risk policy results")
        with Session(bind) as db:
            score = latest_score(db, package.id)
        return {
            "score": {
                "value": score.value,
                "coverage": score.coverage,
                "level": score.level,
                "factors": score.factors,
            }
            if score
            else {}
        }

    def report(state: State) -> dict:
        on_step("report", "Prepared an analyst review report")
        evidence = state["evidence"]
        findings = [
            {"text": row["excerpt"][:400], "evidence_id": row["id"]}
            for row in evidence
            if row["kind"] in {"advisory", "registry"}
        ][:6]
        return {
            "report": {
                "package_id": package.id,
                "version": package.version,
                "mode": package.mode,
                "score": state["score"],
                "findings": findings,
                "citations": evidence,
                "missing_sources": state["missing"],
                "status": "analyst review required",
                "next_steps": [
                    "Verify the installed version and review the linked advisory evidence.",
                    "Compare a supported upgrade where an advisory matches.",
                ],
            }
        }

    def validate(state: State) -> dict:
        evidence = {row["id"]: row for row in state["evidence"]}
        for row in evidence.values():
            url = urlsplit(row["url"])
            observed, published = timestamp(row["observed_at"]), timestamp(row["published_at"])
            if (
                row["package_id"] != package.id
                or url.scheme != "https"
                or not url.hostname
                or url.username
                or not observed
                or (published and published > observed)
            ):
                raise ValueError("Invalid evidence metadata")
        for claim in state["report"]["findings"]:
            if claim["text"] not in evidence[claim["evidence_id"]]["excerpt"]:
                raise ValueError("Unsupported investigation claim")
        on_step("validation", "Validated citations and evidence timestamps")
        return {}

    graph = StateGraph(State)
    for name, node in (("research", research), ("risk", assess), ("report", report), ("validate", validate)):
        graph.add_node(name, node)
    for source, destination in (
        (START, "research"),
        ("research", "risk"),
        ("risk", "report"),
        ("report", "validate"),
        ("validate", END),
    ):
        graph.add_edge(source, destination)
    return graph.compile(checkpointer=saver)


def investigate(db: Session, job: Investigation, on_step, thread_id: str) -> dict:
    package = db.get(Package, job.package_id)
    if package is None:
        raise ValueError("Package no longer available")
    initial = {"package_id": package.id, "version": package.version}
    bind = db.get_bind()
    db.expunge(package)
    db.rollback()
    if not enabled():
        graph = construct(bind, package, on_step)
        return graph.invoke(initial, config={"recursion_limit": 8})["report"]
    with checkpoints() as saver:
        graph = construct(bind, package, on_step, saver)
        config = {"recursion_limit": 8, "configurable": {"thread_id": thread_id}}
        saved = graph.get_state(config)
        if saved.values and saved.values.get("version") != package.version:
            raise ValueError("Package version changed during investigation")
        if saved.values and not saved.next and "report" in saved.values:
            return saved.values["report"]
        return graph.invoke(None if saved.values else initial, config=config)["report"]
