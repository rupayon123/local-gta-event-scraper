"""Read public FullCalendar lists and Drupal calendar settings."""

import json
import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class _CalendarSettings(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks = []
        self._current = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("data-drupal-selector") == "drupal-settings-json":
            self._current = []

    def handle_data(self, data):
        if self._current is not None:
            self._current.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._current is not None:
            self.blocks.append("".join(self._current))
            self._current = None


def _calendars(body, kind):
    if kind == "fullcalendar":
        entries = json.loads(body)
        if not isinstance(entries, list):
            raise ValueError("Expected an array of public calendar events")
        yield entries, ZoneInfo("America/Toronto")
        return

    parser = _CalendarSettings()
    parser.feed(body.decode("utf-8", errors="replace"))
    calendar_found = False
    for block in parser.blocks:
        settings = json.loads(block)
        for view in settings.get("fullCalendarView", []):
            options = view.get("calendar_options")
            if isinstance(options, str):
                options = json.loads(options)
            if not isinstance(options, dict) or not isinstance(options.get("events"), list):
                continue
            calendar_found = True
            try:
                timezone = ZoneInfo(options.get("timeZone") or "America/Toronto")
            except (ValueError, TypeError, ZoneInfoNotFoundError):
                timezone = ZoneInfo("America/Toronto")
            yield options["events"], timezone
    if not calendar_found:
        raise ValueError("No public calendar event array found in Drupal settings")


def _event_date(value, all_day, timezone):
    if not isinstance(value, str) or not value:
        return None
    if all_day:
        return value[:10]
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        return None
    return instant.isoformat() if instant.tzinfo else instant.replace(tzinfo=timezone).isoformat()


def _event_url(href, base, query_name, event_id):
    if not isinstance(href, str) or not href:
        return None
    target = urljoin(base, href)
    if not query_name or not event_id:
        return target
    parts = urlsplit(target)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query[query_name] = event_id
    return urlunsplit(parts._replace(query=urlencode(query)))


def fullcalendar_rows(source, window_start, window_end, load):
    """Yield facts from a public calendar without loading individual event pages."""
    url = source["url"].replace("{today}", window_start.isoformat()[:10])
    url = url.replace("{horizon}", window_end.isoformat()[:10])
    body, base = load(url)
    for entries, timezone in _calendars(body, source["kind"]):
        for item in entries:
            if not isinstance(item, dict) or not isinstance(item.get("title"), str):
                continue
            title = item["title"]
            if re.match(r"^\s*(?:cancelled|canceled|postponed)\s*(?:[-–—:!]|$)", title, re.I):
                continue
            event_id = item.get("eid") or item.get("id")
            all_day = item.get("allDay") is True
            branches = item.get("branches")
            branch = branches[0] if isinstance(branches, list) and branches else None
            tag = item.get("tag_class")
            yield {
                "title": title,
                "start": _event_date(item.get("start"), all_day, timezone),
                "end": _event_date(item.get("end"), all_day, timezone),
                "venue": item.get("venue") or branch,
                "url": _event_url(item.get("url"), base, source.get("eventIdQuery"), event_id),
                "externalId": event_id,
                "tags": [tag] if isinstance(tag, str) and tag else [],
                "description": item.get("description"),
                "status": item.get("status"),
            }
