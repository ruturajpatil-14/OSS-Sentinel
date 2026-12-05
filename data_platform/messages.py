import json

MAX_MESSAGE = 900_000


def record_bytes(line: str, replay: bool = False) -> bytes:
    if len(line.encode()) > MAX_MESSAGE:
        raise ValueError("Observation exceeds the stream message budget")
    try:
        row = json.loads(line)
        if not isinstance(row, dict) or not isinstance(row.get("record_id"), str):
            raise ValueError("Stream observation requires a record ID")
        if replay and row.get("mode") != "fixture":
            row["mode"] = "replay"
        record = json.dumps(row, separators=(",", ":")).encode()
    except (ValueError, RecursionError) as exc:
        raise ValueError("Malformed stream observation") from exc
    if len(record) > MAX_MESSAGE:
        raise ValueError("Encoded stream message exceeds the limit")
    return record
