import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.models import Package

from .providers import active_provider, answer
from .retrieval import embedding_model, search


def evaluate(db: Session, cases: list[dict], limit: int = 5) -> dict:
    rows = []
    for case in cases:
        package = db.scalar(select(Package).where(Package.name == case["package"], Package.mode == "fixture"))
        if package is None:
            raise ValueError(f"Seed the fixture package for case {case['id']}")
        cutoff = datetime.fromisoformat(case["before"].replace("Z", "+00:00")) if case.get("before") else None
        expected = set(case["expected"])
        started = time.monotonic()
        found = search(db, case["question"], package.id, before=cutoff, limit=limit)
        result = answer(case["question"], found)
        relevant = {row["id"] for row in found if {row["title"], row["kind"]} & expected}
        claims = result["claims"]
        evidence = {row["id"]: row["excerpt"] for row in found}
        valid = sum(claim["text"] in evidence.get(claim["evidence_id"], "") for claim in claims)
        rows.append(
            {
                "id": case["id"],
                "expected": case["expected"],
                "retrieved": len(found),
                "relevant": len(relevant),
                "claim_count": len(claims),
                "supported_claims": valid,
                "has_relevant_claim": any(claim["evidence_id"] in relevant for claim in claims),
                "mode": result["mode"],
                "elapsed_ms": round((time.monotonic() - started) * 1000, 2),
            }
        )
    positive = [row for row in rows if row["expected"]]
    negative = [row for row in rows if not row["expected"]]
    count = sum(row["claim_count"] for row in rows)
    return {
        "dataset": "curated-fixtures",
        "embedding_model": embedding_model(),
        "provider": active_provider() or "extractive",
        "limit": limit,
        "hit_rate_at_k": sum(row["relevant"] > 0 for row in positive) / len(positive) if positive else None,
        "precision_at_retrieved": (
            sum(row["relevant"] / (row["retrieved"] or 1) for row in positive) / len(positive)
            if positive
            else None
        ),
        "supported_claim_ratio": sum(row["supported_claims"] for row in rows) / count if count else None,
        "positive_cases_with_relevant_claim": sum(row["has_relevant_claim"] for row in positive),
        "abstention_cases_passed": sum(not row["claim_count"] for row in negative),
        "cases": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure retrieval and citation quality on a fixture corpus")
    parser.add_argument("--cases", type=Path, default=Path("datasets/fixtures/evidence-evaluation.json"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int, default=5, choices=range(1, 9))
    args = parser.parse_args()
    with Session(engine()) as db:
        report = evaluate(db, json.loads(args.cases.read_text()), args.limit)
    rendered = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end="")


if __name__ == "__main__":
    main()
