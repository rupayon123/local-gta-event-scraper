"""Official Halton sitemap and event pages, when the regional calendar API is unavailable."""

from calendar import month_name
from datetime import date, datetime
import re
from time import sleep

from defusedxml import ElementTree

from event_sources import SourceError, clean_text
from kentico_source import _listed_price


_HOSTS = {"www.halton.ca"}
_PAGE = re.compile(r"https://www\.halton\.ca/the-region/events/(\d{4})/([\w,%-]+)", re.I)
_MONTHS = {month.lower(): i for i, month in enumerate(month_name) if month}
_DATE = re.compile(r"-(\w+)-(\d{1,2}),?-(\d{4})$")
_MAX_DETAILS = 40


def _timestamp(text):
    try:
        stamp = datetime.fromisoformat((text or "").replace("Z", "+00:00"))
        return stamp if stamp.tzinfo else None
    except ValueError:
        return None


def _upcoming(url, start, end):
    match = _PAGE.fullmatch(url)
    if not match or not start.year <= int(match[1]) <= end.year:
        return False
    # Exclude only pages with a clear date in their slug. Generic slugs such as
    # "budget-drop-in-session" need their calendar data to determine the date.
    stamp = _DATE.search(match[2].lower())
    if stamp and stamp[1] in _MONTHS:
        try:
            day = date(int(stamp[3]), _MONTHS[stamp[1]], int(stamp[2]))
            return start <= day < end
        except ValueError:
            pass
    return True


def _detail(body, url):
    # Read the arguments behind the official Add to Calendar link as plain text.
    # The times are local and get Toronto's DST offset on normalization.
    text = body.decode("utf-8", "replace")
    event = re.search(r"cal_single\.addEvent\s*\((.*?)\);", text, re.S)
    fields = re.findall(r"`([^`]*)`", event[1]) if event else []
    if len(fields) < 5 or not fields[0].strip():
        raise SourceError("Halton calendar details missing")
    start, end = datetime.fromisoformat(fields[3]), datetime.fromisoformat(fields[4])
    location = clean_text(fields[2], 250)
    place = re.match(r"(.+),\s*(Oakville|Halton Hills|Milton|Burlington|Georgetown|Acton)(?:,|$)", location, re.I)
    card = text.partition('class="hal-event-detail-main-card"')[2].partition("cal_single.download")[0]
    price = re.search(r'item-title">Price</div>\s*<div[^>]*>(.*?)</div>', card, re.S)
    email = re.search(r'href="mailto:([\w.+-]+@halton\.ca)"', card, re.I)
    return {
        "title": clean_text(fields[0], 180),
        "start": start, "end": end,
        "url": url, "venue": place[1] if place else location,
        "municipality": place[2] if place else "",
        "online": location.lower() == "online",
        "price": _listed_price(clean_text(price[1], 80)) if price else "unknown",
        "contacts": [{"name": "Halton Region", "role": "Event contact", "email": email[1],
                      "url": url}] if email else [],
    }


def halton_rows(source, window_start, window_end, load):
    """Check the public sitemap and fetch only new, changed or undated event pages."""
    data, _ = load(source["url"], allowed_hosts=_HOSTS)
    sitemap = ElementTree.fromstring(data)
    links = {}
    for item in sitemap.findall("{*}url"):
        url = (item.findtext("{*}loc") or "").strip()
        if _PAGE.fullmatch(url):
            links[url] = _timestamp(item.findtext("{*}lastmod"))
    if not links:
        raise SourceError("No Halton event pages in sitemap")
    previous_at = _timestamp(source.get("_previousAt"))
    known = {row["url"]: row for row in source.get("_previous", []) if row.get("url")}
    pending, rows = [], []
    for url, updated in links.items():
        if not _upcoming(url, window_start, window_end):
            continue
        if url in known and previous_at and updated and updated <= previous_at:
            rows.append(known[url])
        else:
            pending.append(url)
    if len(pending) > _MAX_DETAILS:
        raise SourceError("Halton catalogue exceeds the event page budget")
    # Fail the whole fallback on a partial read so a bad fetch never silently
    # replaces a complete earlier snapshot with only some of its events.
    for url in pending:
        sleep(0.5)
        body, _ = load(url, allowed_hosts=_HOSTS)
        rows.append(_detail(body, url))
    return rows
