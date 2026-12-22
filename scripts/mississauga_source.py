"""Read event records from the City of Mississauga, Caledon and Squarespace."""

import json
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import quote, urlencode, urljoin


def mississauga_rows(source, window_start, window_end, load):
    """Fetch pages from the same search endpoint the public city calendar uses."""
    page_size = 50
    max_pages = 12
    city_calendar = source["pageUrl"].rstrip("/") + "/"
    query = {
        "fromdate": f"{window_start.isoformat()}T00:00:00",
        "todate": f"{window_end.isoformat()}T00:00:00",
        "pagesize": page_size,
    }
    for page in range(1, max_pages + 1):
        body, _ = load(source["url"], json_data={**query, "pageno": page})
        payload = json.loads(body)
        if not isinstance(payload, dict) or not isinstance(payload.get("list"), list):
            raise ValueError("Expected the Mississauga events list")
        total = payload.get("totalresult")
        if type(total) is not int or total < 0:
            raise ValueError("Missing the Mississauga calendar result count")
        for item in payload["list"]:
            if not isinstance(item, dict):
                continue
            slug = item.get("slug")
            schedule_id = item.get("scheduleId")
            start = item.get("startDate")
            if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", slug):
                continue
            if not isinstance(start, str) or schedule_id is None:
                continue
            params = urlencode({"eventdate": start, "schedule": schedule_id})
            yield {
                "externalId": str(schedule_id),
                "title": item.get("name"),
                "start": start,
                "end": item.get("endDate"),
                "url": f"{city_calendar}{quote(slug)}/?{params}",
                "venue": item.get("venueName"),
                "description": item.get("teaser") or item.get("subtitle"),
            }
        if page * page_size >= total:
            return
        if not payload["list"]:
            raise ValueError("Mississauga pagination ended before all results")
    raise ValueError("Mississauga calendar exceeded the pagination limit")


class _DrupalSettings(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []
        self.capturing = False

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.capturing = dict(attrs).get("data-drupal-selector") == "drupal-settings-json"

    def handle_data(self, data):
        if self.capturing:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.capturing = False


def _calendar_clock(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(" ".join(value.split()), "%I:%M %p").time()
    except ValueError:
        return None


def caledon_rows(source, window_start, window_end, load):
    body, _ = load(source["url"])
    document = _DrupalSettings()
    document.feed(body.decode("utf-8"))
    payload = json.loads("".join(document.parts))
    entries = payload.get("tocEvents", {}).get("events")
    if not isinstance(entries, list):
        raise ValueError("Expected the Town of Caledon events list")
    for item in entries:
        try:
            event_date = datetime.strptime(item["date"], "%Y-%m-%d").date()
        except (KeyError, TypeError, ValueError):
            continue
        if not window_start <= event_date < window_end:
            continue
        times = re.split(r"\s*[–—-]\s*", str(item.get("time") or ""), maxsplit=1)
        start_clock = _calendar_clock(times[0])
        end_clock = _calendar_clock(times[1]) if len(times) == 2 else None
        start = datetime.combine(event_date, start_clock) if start_clock else event_date
        end = None
        if end_clock and start_clock:
            end_date = event_date + timedelta(days=1) if end_clock < start_clock else event_date
            end = datetime.combine(end_date, end_clock)
        venue = item.get("location")
        municipality = "Brampton" if isinstance(venue, str) and re.match(r"Brampton\s*,", venue, re.I) else None
        yield {
            "title": item.get("title"),
            "start": start,
            "end": end,
            "url": item.get("url"),
            "venue": venue,
            "municipality": municipality,
            "category": str(item.get("category") or "").title(),
            "description": item.get("description"),
        }


def _milliseconds_timestamp(value):
    if type(value) not in {int, float}:
        return None
    try:
        return datetime.fromtimestamp(value / 1000, timezone.utc).replace(microsecond=0)
    except (OverflowError, OSError, ValueError):
        return None


def squarespace_rows(source, window_start, window_end, load):
    body, _ = load(source["url"])
    payload = json.loads(body)
    entries = payload.get("upcoming")
    if not isinstance(entries, list):
        raise ValueError("Expected the Squarespace upcoming events list")
    for item in entries:
        if not isinstance(item, dict):
            continue
        location = item.get("location") or {}
        yield {
            "externalId": item.get("id"),
            "title": item.get("title"),
            "start": _milliseconds_timestamp(item.get("startDate")),
            "end": _milliseconds_timestamp(item.get("endDate")),
            "url": urljoin(source["pageUrl"], item.get("fullUrl") or ""),
            "venue": location.get("addressTitle"),
            "tags": item.get("categories") or [],
            "description": item.get("excerpt"),
        }
