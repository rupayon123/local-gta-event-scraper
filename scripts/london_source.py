"""London, Ontario's public special events and economic development calendars."""
from datetime import datetime, timedelta
import re
from urllib.parse import urljoin

from event_sources import SourceError, clean_text


def _tour_dates(label):
    # Tourism London gives a common end year or month once for short ranges.
    text = re.sub(r"^[A-Za-z]+,\s+", "", label)
    parts = re.split(r"\s+[-–]\s+", text)
    last = datetime.strptime(parts[-1], "%B %d, %Y").date()
    if len(parts) == 1:
        return last, None
    first_text = parts[0]
    if "," not in first_text:
        first_text += f", {last.year}"
    first = datetime.strptime(first_text, "%B %d, %Y").date()
    if first > last:
        raise ValueError("Invalid date range")
    return first, last + timedelta(days=1)


def _tourism(html):
    for card in re.findall(r'<li class="before-slide">(.*?)</li>', html, re.S):
        url = re.search(r'<a href="(https://www\.londontourism\.ca/events/[^"]+)"', card)
        day = re.search(r'<time>(.*?)</time>', card, re.S)
        title = re.search(r'<h3>(.*?)</h3>', card, re.S)
        venue = re.search(r'<p class="location">(.*?)</p>', card, re.S)
        if not (url and day and title):
            continue
        label = clean_text(day[1], 100)
        label = re.sub(r'^([A-Za-z]+) (\d+)\s*[-–]\s*(\d+,)', r'\1 \2 - \1 \3', label)
        try:
            first, end = _tour_dates(label)
        except ValueError:
            continue
        yield {"title": clean_text(title[1], 180), "url": url[1], "start": first, "end": end,
               "venue": clean_text(venue[1], 160) if venue else ""}


def _ledc_time(text):
    if ":" not in text:
        return datetime.strptime(text, "%b %d, %Y").date()
    return datetime.strptime(text, "%b %d, %Y %I:%M:%p")


def _ledc(html):
    for card in re.findall(r'<article class="event [^"]*">(.*?)</article>', html, re.S):
        when = re.search(r'<div class="event-date">(.*?)</div>', card, re.S)
        link = re.search(r'<h2><a href="(/event/[^"]+)">(.*?)</a>', card, re.S)
        if not when or not link:
            continue
        times = re.split(r"\s*–\s*", clean_text(when[1], 110))
        try:
            start = _ledc_time(times[0])
            end = _ledc_time(times[1]) if len(times) > 1 else None
        except ValueError:
            continue
        if end and not isinstance(end, datetime):
            end += timedelta(days=1)
        title = clean_text(link[2], 180)
        yield {"title": title, "url": urljoin("https://www.ledc.com/", link[1]), "start": start, "end": end,
               "online": bool(re.search(r'\bvirtual\b', title, re.I))}


def london_rows(source, load):
    url = source["url"]
    tourism = source["id"] == "tourism-london-special-events"
    parser = _tourism if tourism else _ledc
    rows = []
    for page in range(1, 5):
        target = url if page == 1 else f"{url}/page/{page}"
        body, _ = load(target)
        html = body.decode("utf-8", "replace")
        rows.extend(parser(html))
        if not tourism or f'href="{url}/page/{page+1}"' not in html:
            break
    if not rows:
        raise SourceError("No dated London event cards found")
    return rows
