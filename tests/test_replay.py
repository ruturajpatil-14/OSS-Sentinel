import json

from ml_engine.replay import archive_context, interpret


def test_archive_context_does_not_backdate_local_observation(tmp_path):
    case = {"disclosure_day": "2020-02-02", "repository": "sample/project"}
    archive = tmp_path / "gh-archive-example.jsonl"

    def record(event, hour):
        return {
            "source": "gh_archive",
            "mode": "replay",
            "source_url": f"https://data.gharchive.org/2020-02-01-{hour}.json.gz",
            "payload": json.dumps(
                {
                    "id": event,
                    "type": "PushEvent",
                    "repo": {"name": "sample/project"},
                    "created_at": "2020-02-01T20:30:00Z",
                }
            ),
            "observed_at": "2026-11-29T12:00:00Z",
        }

    archive.write_text("\n".join(json.dumps(row) for row in [record("one", 21), record("one", 21)]))
    evidence = archive_context(case, [archive])
    assert evidence["matched_events"] == 1
    assert evidence["event_types"] == {"PushEvent": 1}
    assert evidence["local_ingest_at"].startswith("2026-11-29")
    replay = interpret(
        case,
        [
            {"cutoff": "2020-02-01T22:00:00Z", "observed_at": evidence["local_ingest_at"], "score": 80},
        ],
        25,
    )
    assert replay["lead_time_hours"] is None
    assert replay["result"] == "insufficient_pre_disclosure_evidence"
