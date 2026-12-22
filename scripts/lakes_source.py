"""Upcoming published venue and tourism calendars in Kingston and Niagara."""
from datetime import datetime, timedelta
from html import unescape
import re
from urllib.parse import urljoin


def _text(value):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", value)).split())


def _stc(page, base):
    for href, card in re.findall(r'<a href="(https://lovestc\.ca/event/[\w-]+/)"[^>]*>(.*?)</a>', page, re.S):
        title = re.search(r'<h3>(.*?)</h3>', card, re.S)
        dates = re.search(r'fa-calendar-range"></i>\s*([A-Za-z]+ \d+, \d{4}) - ([A-Za-z]+ \d+, \d{4})', card)
        venue = re.search(r'fa-map-location-dot"></i>(.*?)</p>', card, re.S)
        if not title or not dates or _text(title[1]) == "Discover Downtown Events":
            continue
        try:
            start, last = [datetime.strptime(day, "%b %d, %Y").date() for day in dates.groups()]
        except ValueError:
            continue
        yield {"title": _text(title[1]), "url": href, "start": start, "end": last + timedelta(days=1),
               "venue": _text(venue[1]) if venue else "", "externalId": href}


def _grand(page, base):
    seen = set()
    for card in re.findall(r'<article class="event [^"]*"[^>]*>(.*?)</article>', page, re.S):
        title = re.search(r'<a href="(/(?:education/)?events/[\w-]+)" rel="bookmark">(.*?)</a>', card, re.S)
        if not title:
            continue
        venue = re.search(r'<a href="/events/venues/[^"]+"[^>]*>(.*?)</a>', card, re.S)
        for instant in re.findall(r'<time datetime="([0-9T:Z+-]+)"', card):
            if (title[1], instant) in seen:
                continue
            seen.add((title[1], instant))
            yield {"title": _text(title[2]), "url": urljoin(base, title[1]), "start": instant,
                   "venue": _text(venue[1]) if venue else "", "externalId": title[1]}


def _falls(page, base):
    for href, day, title in re.findall(r'<a href="(/events/[\w-]+/(\d{4}-\d\d-\d\d))"[^>]*>([^<]+)</a>', page):
        if _text(title):
            yield {"title": _text(title), "url": urljoin(base, href), "start": day, "externalId": href}


def lakes_rows(source, load):
    parser = {"stc-tourism": _stc, "kingston-grand": _grand, "niagara-falls-tourism": _falls}[source["id"]]
    page, base = load(source["url"])
    text = page.decode("utf-8", errors="replace")
    rows = list(parser(text, base))
    if not rows:
        raise ValueError("No dated public events found on the publisher calendar")
    if parser is _falls:
        for number in (1, 2):
            if f'href="?page={number}"' not in text:
                break
            data, base = load(source["url"] + "?page=" + str(number))
            text = data.decode("utf-8", errors="replace")
            rows.extend(parser(text, base))
    return list({(row["externalId"], row["start"]): row for row in rows}.values())
