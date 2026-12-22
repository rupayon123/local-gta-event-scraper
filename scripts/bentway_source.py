"""Read explicitly continuous event dates from The Bentway's public detail pages."""

import html
import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit


_HOSTS = {"thebentway.ca", "www.thebentway.ca"}
_EVENT_PATH = re.compile(r"/event/[a-z0-9-]+/?")
_TITLE = re.compile(r'<h1\b[^>]*\bclass="[^"]*\bentry-title\b[^"]*"[^>]*>(.*?)</h1>', re.IGNORECASE | re.DOTALL)
_DATE_FIELD = re.compile(r'<time\b[^>]*\bdatetime="([^"]+)"', re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_TORONTO = re.compile(r",\s*Toronto\s*,\s*ON\s*,\s*Canada\s*$", re.IGNORECASE)


def _section(document, name):
    # Published detail fields are plain content in individual divs without nested divs.
    section = re.search(rf'<div\b[^>]*\bclass="[^"]*\bevent-details__{name}\b[^"]*"[^>]*>(.*?)</div>',
                        document, re.IGNORECASE | re.DOTALL)
    return section.group(1) if section else ""


def _text(markup):
    return " ".join(html.unescape(_TAG.sub(" ", markup)).split())


def bentway_rows(page, resolved):
    parts = urlsplit(resolved)
    if parts.scheme != "https" or parts.hostname not in _HOSTS or not _EVENT_PATH.fullmatch(parts.path):
        return
    document = page.decode("utf-8", errors="replace")
    title = _TITLE.search(document)
    venue = _text(_section(document, "location"))
    schedule = _section(document, "date")
    admission = _text(_section(document, "ticketing-description"))
    if not title or not _TORONTO.search(venue):
        return
    # A date span alone says nothing about recurrence. Admit only installations
    # the organizer explicitly describes as viewable twenty-four hours a day.
    if not re.search(r"\bviewable\s+24/7\b", admission, re.IGNORECASE):
        return
    dates = _DATE_FIELD.findall(schedule)
    if len(dates) != 2:
        return
    try:
        start, last = (datetime.strptime(date, "%b %d, %Y").date() for date in dates)
    except ValueError:
        return
    if not 0 <= (last - start).days <= 366:
        return
    yield {
        "title": _text(title.group(1)),
        "start": start,
        "end": last + timedelta(days=1),
        "municipality": "Toronto",
        "venue": _TORONTO.sub("", venue).removeprefix("Location "),
        "url": resolved,
        "price": "free" if admission.casefold().startswith("free") else "unknown",
    }
