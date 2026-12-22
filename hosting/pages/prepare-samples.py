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


def write_opportunity_digests(root):
    """Publish smaller copies for subscriptions that never request calendar-only records."""
    for suffix in ("", "-weekly", "-monthly"):
        source = root / f"digest-events{suffix}.json"
        feed = json.loads(source.read_text(encoding="utf-8"))
        feed["events"] = [event for event in feed["events"] if event.get("opportunity")]
        with (root / f"digest-opportunities{suffix}.json").open("w", encoding="utf-8") as output:
            json.dump(feed, output, ensure_ascii=False, separators=(",", ":"))


def write_opportunities(public_feed, root):
    # Keep the Office download independent of the full calendar and digest windows.
    selected = [event for event in public_feed["events"] if event.get("opportunity")]
    source_ids = {event.get("sourceId") or event.get("source") for event in selected}
    sources = [source for source in public_feed.get("sources", []) if source["id"] in source_ids]
    with (root / "opportunities.json").open("w", encoding="utf-8") as output:
        json.dump({"updatedAt": public_feed["updatedAt"], "events": selected, "sources": sources},
                  output, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    root = Path(__file__).resolve().parent / "public" / "data"
    public_feed = json.loads((root / "events.json").read_text(encoding="utf-8"))
    write_samples(public_feed, root / "by-id")
    write_opportunities(public_feed, root)
    write_opportunity_digests(root)
