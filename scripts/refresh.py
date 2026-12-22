"""Collect public GTA event metadata and publish a resilient static snapshot."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import json
import re
import sys
import unicodedata
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from event_sources import fetch_source

TORONTO = ZoneInfo("America/Toronto")
ROOT = Path(__file__).resolve().parents[1]
REGIONS = {
    "Toronto": ("Toronto", "East York", "Etobicoke", "North York", "Scarborough", "York", "Downtown Toronto",
                "Old Toronto", "The Beaches", "Parkdale", "Weston", "Toronto Islands"),
    "Durham": ("Ajax", "Brock", "Clarington", "Oshawa", "Pickering", "Scugog", "Uxbridge", "Whitby",
               "Bowmanville", "Courtice", "Newcastle", "Port Perry", "Brooklin", "Beaverton", "Sunderland", "Cannington"),
    "York": ("Aurora", "East Gwillimbury", "Georgina", "King", "Markham", "Newmarket", "Richmond Hill", "Vaughan",
             "Whitchurch-Stouffville", "Stouffville", "King City", "Keswick", "Sutton", "Sharon", "Holland Landing",
             "Woodbridge", "Maple", "Concord", "Unionville", "Thornhill", "Kleinburg", "Mount Albert", "Nobleton"),
    "Peel": ("Brampton", "Caledon", "Mississauga", "Bolton", "Caledon East", "Palgrave", "Alton", "Inglewood",
             "Cheltenham", "Mono Mills", "Port Credit", "Streetsville", "Malton"),
    "Halton": ("Burlington", "Halton Hills", "Milton", "Oakville", "Acton", "Georgetown", "Glen Williams"),
}
CATEGORY_PATTERNS = {
    "seasonal": r"christmas|holiday market|new year|winter festival|spring festival|halloween|easter|diwali|lunar new year|hanukkah|ramadan|eid |canada day|thanksgiving|valentine|maple syrup|black history month|heritage month|seasonal",
    "sports": r"sports?|hockey|basketball|baseball|pickleball|volleyball|soccer|athletic|swim|skating|figure skat|fitness|aerobics|cycling|run club",
    "music": r"music|concert|symphony|orchestra|recital|choir|karaoke|live band|jazz|opera|songwriting",
    "food": r"food|farmers? market|baking|cook(?:ing|ery)|culinary|wine tasting|brewery|tastings",
    "outdoors": r"outdoors?|nature|hiking|hike|birding|garden|conservation|camping|trail|snowshoe",
    "arts": r"arts?|crafts?|cinema|films?|dance|theat(?:er|re)|museum|pottery|painting|galler(?:y|ies)|exhibition|photography|performance|comedy",
    "family": r"famil(?:y|ies)|children|kids?|teens?|bab(?:y|ies)|toddler|preschool|story\s*time|youth",
    "learning": r"learning|education|workshop|lecture|training|classes?|seminar|library|book club|course|tutorial|literacy|tech|conversation circle|esl",
    "community": r"community|volunteer|fundraiser|festival|meetup|social|civic|local history|fair|parade",
}
ACCESSIBILITY = re.compile(
    r"wheelchair[- ]accessible|wheelchair access(?:ibility)?\b|barrier[- ]free|sensory[- ]friendly|"
    r"relaxed (?:performance|screening)|(?:asl|american sign language) interpret|"
    r"live caption(?:ing|s)|closed caption(?:ing|s)|audio description|assisted listening|"
    r"step[- ]free access|accessible (?:seating|entrance|washrooms?|restrooms?)", re.I
)
NEGATION = re.compile(r"\b(?:no|not|without|never|isn't|aren't|unavailable|non-)\b", re.I)


def clean(value, limit=500):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def normalized(value):
    folded = unicodedata.normalize("NFKD", value)
    return " ".join(re.findall(r"[a-z0-9]+", folded.casefold().encode("ascii", "ignore").decode()))


CITIES = {normalized(city): (region, city) for region, cities in REGIONS.items() for city in cities}


def website(value):
    value = clean(value, 1800)
    try:
        parsed = urlsplit(value)
        if parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None:
            return value
    except ValueError:
        pass
    return ""


def parse_time(value):
    if not isinstance(value, str):
        raise ValueError("Missing event date")
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time.min, TORONTO), True
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TORONTO)
    return parsed.astimezone(TORONTO), False


def source_accessibility(event, text):
    signal = event.get("accessibility")
    if signal is True or (isinstance(signal, list) and any(signal)):
        return True
    return any(
        not NEGATION.search(text[max(0, match.start() - 24):match.start()])
        and not re.match(r"\s+(?:is |are )?(?:unavailable|not available)\b", text[match.end():], re.I)
        for match in ACCESSIBILITY.finditer(text)
    )


def classify(event, source, title):
    raw_categories = event.get("category", "")
    if isinstance(raw_categories, list):
        raw_categories = " ".join(clean(category, 80) for category in raw_categories)
    raw_categories = clean(raw_categories, 300).lower()
    tags = event.get("tags") or []
    raw_tags = " ".join(clean(tag, 80) for tag in tags) if isinstance(tags, list) else clean(tags, 300)
    raw_tags = raw_tags.lower()
    signals = f"{title} {raw_categories} {raw_tags}".lower()
    seasonal = event.get("seasonal") is True or bool(re.search(CATEGORY_PATTERNS["seasonal"], signals))
    for segment in (raw_categories, raw_tags, title.lower(), clean(source.get("category")).lower()):
        if segment in CATEGORY_PATTERNS:
            return segment, seasonal
        for category, pattern in CATEGORY_PATTERNS.items():
            if re.search(rf"\b(?:{pattern})\b", segment):
                return category, seasonal
    return "other", seasonal


def event_record(raw, source, start_day, end_day):
    title = clean(raw.get("title"), 240)
    link = website(raw.get("url")) or website(source.get("pageUrl") or source.get("site") or source["url"])
    if not title or not link:
        return None
    try:
        begins, date_only = parse_time(raw.get("start"))
    except (ValueError, OverflowError):
        return None
    ends = None
    try:
        ends, _ = parse_time(raw.get("end"))
        if ends <= begins:
            ends = None
    except (ValueError, OverflowError):
        pass
    all_day = date_only or raw.get("allDay") is True
    local_end = ends.date() if ends else begins.date()
    if ends and all_day:
        local_end -= timedelta(days=1)
    elif ends and ends.time() == time.min:
        local_end -= timedelta(days=1)
    if local_end < start_day or begins.date() >= end_day:
        return None

    region = source["region"]
    municipality = clean(raw.get("municipality"), 80)
    city_key = normalized(re.sub(r"[, ]+(?:ON|Ontario)(?:[, ]+Canada)?$", "", municipality, flags=re.I))
    if city_key in CITIES:
        region, municipality = CITIES[city_key]
    elif source.get("requireKnownCity"):
        return None
    else:
        municipality = clean(source.get("municipality"), 80)

    venue = clean(raw.get("venue"), 160)
    category, seasonal = classify(raw, source, title)
    price = raw.get("price", "unknown")
    if price not in ("free", "paid", "unknown"):
        price = "unknown"
    access_text = f"{title}. {clean(raw.get('classificationText'), 2200)}. {clean(raw.get('description'), 400)}"
    start_value = begins.date().isoformat() if all_day else begins.isoformat(timespec="minutes")
    end_value = None
    if ends is not None:
        end_value = ends.date().isoformat() if all_day else ends.isoformat(timespec="minutes")
    external = clean(raw.get("externalId"), 200)
    id_parts = (source["id"], external, start_value) if external else (
        source["id"], normalized(title), start_value, normalized(venue)
    )
    return {
        "id": sha256("\x1f".join(id_parts).encode()).hexdigest()[:24],
        "title": title, "start": start_value, "end": end_value, "allDay": all_day,
        "localStartDay": begins.date().isoformat(), "localEndDay": local_end.isoformat(),
        "region": region, "municipality": municipality, "venue": venue, "url": link,
        "source": source["name"], "sourceId": source["id"], "category": category,
        "price": price, "accessibility": source_accessibility(raw, access_text), "seasonal": seasonal,
        "description": clean(raw.get("description"), 360) if source.get("descriptionAllowed") else "",
    }


def event_key(event):
    return (
        normalized(event["title"]), event["start"], event["region"],
        normalized(event["municipality"]), normalized(event["venue"]),
    )


def visible_source(source):
    details = {key: source[key] for key in ("id", "name", "region", "municipality", "attribution", "licenseUrl")
               if key in source}
    details["url"] = website(source.get("pageUrl") or source.get("site") or source["url"])
    return details


def read_file(path, fallback):
    if not path.exists():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def write_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(path)


def collect(source, today, until):
    try:
        rows = fetch_source(source, today, until)
        events = [record for row in rows if (record := event_record(row, source, today, until))]
        return source, events, None
    except Exception as error:
        return source, [], f"{type(error).__name__}: {clean(str(error), 240)}"


def refresh(registry, output, digest_output, now, window_days):
    today = now.astimezone(TORONTO).date()
    until = today + timedelta(days=window_days)
    timestamp = now.isoformat(timespec="seconds")
    previous = read_file(output, {})
    previous_events = previous.get("events", [])
    old_ids = {event["id"]: event for event in previous_events}
    old_keys = {event_key(event): event for event in previous_events}
    old_status = {source["id"]: source for source in previous.get("sources", [])}
    initial = not previous.get("updatedAt")
    could_be_new = None if initial else timestamp

    chosen = {}
    status = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        for source, rows, error in executor.map(lambda item: collect(item, today, until), registry):
            details = visible_source(source)
            old = old_status.get(source["id"], {})
            if error:
                print(f"{source['id']}: {error}", file=sys.stderr)
                rows = [
                    event for event in previous_events
                    if event["sourceId"] == source["id"]
                    and event["localEndDay"] >= today.isoformat()
                    and event["localStartDay"] < until.isoformat()
                ]
                details.update(status="stale" if "lastSuccessAt" in old else "unavailable")
                if "lastSuccessAt" in old:
                    details["lastSuccessAt"] = old["lastSuccessAt"]
            else:
                details.update(status="ok", lastSuccessAt=timestamp)
            details["eventCount"] = len(rows)
            status.append(details)
            for event in rows:
                key = event_key(event)
                prior = old_ids.get(event["id"]) or old_keys.get(key)
                event["discoveredAt"] = prior.get("discoveredAt") if prior else could_be_new
                chosen.setdefault(key, event)
    if not any(source["status"] == "ok" for source in status):
        raise RuntimeError("Every source failed. The last public snapshot is retained.")
    events = sorted(chosen.values(), key=lambda event: (event["start"], event["region"], event["title"].casefold()))
    event_counts = {region: sum(event["region"] == region for event in events) for region in REGIONS}
    envelope = {
        "generatedAt": timestamp, "updatedAt": timestamp, "events": events, "sources": status,
        "coverage": {"windowDays": window_days, "through": (until - timedelta(days=1)).isoformat(),
                     "regions": event_counts, "timeZone": "America/Toronto"},
    }

    oldest_discovery = (now - timedelta(days=3)).isoformat(timespec="seconds")
    digest_fields = ("id", "title", "start", "end", "allDay", "localStartDay", "localEndDay", "region",
                     "municipality", "venue", "url", "source", "category", "price", "description", "accessibility", "seasonal", "discoveredAt")
    candidates = [
        {key: event[key] for key in digest_fields}
        for event in events
        if event["discoveredAt"] and event["discoveredAt"] >= oldest_discovery
    ]
    write_file(digest_output, {"updatedAt": timestamp, "events": candidates})
    write_file(output, envelope)
    return envelope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=ROOT / "config/sources.json")
    parser.add_argument("--out", type=Path, default=ROOT / "site/data/events.json")
    parser.add_argument("--digest-out", type=Path, default=ROOT / "site/data/digest-events.json")
    parser.add_argument("--window-days", type=int, default=90, choices=range(1, 366), metavar="1–365")
    args = parser.parse_args()
    sources = read_file(args.registry, [])
    ids = {source["id"] for source in sources}
    if not sources or len(ids) != len(sources) or any(source["region"] not in REGIONS for source in sources):
        parser.error("Registry must contain unique source IDs and valid regions.")
    result = refresh(sources, args.out, args.digest_out, datetime.now(timezone.utc), args.window_days)
    coverage = ", ".join(f"{name}: {count}" for name, count in result["coverage"]["regions"].items())
    active = sum(source["status"] == "ok" for source in result["sources"])
    print(f"{len(result['events'])} upcoming events ({coverage}) from {active}/{len(sources)} live sources.")


if __name__ == "__main__":
    main()
