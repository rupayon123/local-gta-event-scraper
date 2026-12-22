"""Index current public events for small, server-verified test emails."""
import json
from pathlib import Path


def write_samples(feed, output):
    groups = {}
    for row in feed["events"]:
        prefix = row["id"][:2]
        if len(prefix) != 2 or any(char not in "0123456789abcdef" for char in prefix):
            raise ValueError("Expected an event ID with a hexadecimal prefix")
        groups.setdefault(prefix, []).append(row)
    output.mkdir(parents=True, exist_ok=True)
    for prefix, events in groups.items():
        with (output / (prefix + ".json")).open("w", encoding="utf-8") as f:
            json.dump({"updatedAt": feed["updatedAt"], "events": events}, f,
                      ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    root = Path(__file__).resolve().parent / "public" / "data"
    write_samples(json.loads((root / "events.json").read_text(encoding="utf-8")), root / "by-id")
