"""Official Durham College and Ontario Tech student calendars."""
from datetime import timedelta
import json
import re
from urllib.parse import urlsplit

from event_sources import SourceError, _date_value, _tribe_rows, _truth, clean_text

# Exclude academic deadlines, class timetables and surveys in the current-student feed.
ACTIVITY = re.compile(
    r"\b(welcome|orientation|frosh|festival|fest|social|party|skate|gala|fair|expo|"
    r"tournament|showcase|game day|karaoke|night|market|gathering|concert|"
    r"conference|open house|carnival|celebration|mixer|summit|networking|hackathon|"
    r"bbq|meetup|pow wow|powwow|parade|convocation|fundraiser|trivia|"
    r"performance|speed friending|block party|competition|comedy|drag show)\b", re.I)


def _student_union(body):
    """Read public event data from Next.js without executing page JavaScript."""
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    decoder = json.JSONDecoder()
    for match in re.finditer(r'self\.__next_f\.push\(', body):
        try:
            chunk = decoder.raw_decode(body, match.end())[0]
        except ValueError:
            continue
        if not isinstance(chunk, list) or len(chunk) < 2 or not isinstance(chunk[1], str):
            continue
        data = chunk[1]
        found = re.search(r'"events":\s*\[', data)
        if not found:
            continue
        entries = decoder.raw_decode(data, found.end() - 1)[0]
        for item in entries:
            if item.get("_type") != "event" or item.get("hidden"):
                continue
            slug = (item.get("slug") or {}).get("current", "")
            first = _date_value(item.get("startDate"))
            if not first or not re.fullmatch(r"[a-zA-Z0-9_-]+", slug):
                continue
            for place in item.get("timesPlaces") or [item]:
                if place.get("campus") == "Off-site":
                    continue
                yield {
                    "title": item.get("title"), "externalId": item.get("_id"),
                    "start": place.get("startDate"), "end": place.get("endDate"),
                    "url": f"https://www.otsu.ca/latest/events/{first:%Y/%m/%d}/{slug}",
                    "venue": place.get("location"), "description": item.get("description"),
                }
        return
    raise SourceError("Missing student union events list")


def _ontario_tech(body):
    entries = json.loads(body).get("events")
    if not isinstance(entries, list):
        raise SourceError("Missing Ontario Tech events list")
    for item in entries:
        if "Current students" not in item.get("filter2", []) or "Academic schedule" in item.get("filter1", []):
            continue
        start, end = item.get("startDate"), item.get("endDate")
        if _truth(item.get("allDay")):
            start, end = (start or "")[:10], _date_value((end or "")[:10])
            if end:
                end += timedelta(days=1)
        yield {
            "externalId": item.get("id"), "title": item.get("title"),
            "start": start, "end": end, "description": item.get("description"),
            "url": item.get("url"), "tags": item.get("filter3", []),
        }


def durham_rows(source, window_start, window_end, load):
    host = urlsplit(source["url"]).hostname
    if host == "durhamcollege.ca":
        for row in _tribe_rows(source, window_start, window_end):
            title = clean_text(row["title"], 200)
            if ACTIVITY.search(title):
                if not row["municipality"] and re.search(r"\bWhitby\b", title + ' ' + (row['venue'] or ''), re.I):
                    row["municipality"] = "Whitby"
                yield row
    elif host in {"www.otsu.ca", "events.ontariotechu.ca"}:
        body, _ = load(source["url"], allowed_hosts={host})
        yield from (_student_union(body) if host == "www.otsu.ca" else _ontario_tech(body))
    else:
        raise SourceError("Unexpected Durham publisher")
