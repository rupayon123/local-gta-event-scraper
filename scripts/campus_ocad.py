"""OCAD University event cards, attached iCalendar schedules and student union."""
import base64
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import urljoin

from icalendar import Calendar

from event_sources import SourceError, TORONTO, clean_text

LOCAL = re.compile(r"\b(?:McCaul|Dundas St(?:reet)? (?:W|West)|Richmond St(?:reet)? (?:W|West)|Toronto|OCAD U(?:niversity)? campus)\b", re.I)
LINK = re.compile(r'href="(/events-and-exhibitions/[a-zA-Z0-9_-]+)"[^>]*>(.*?)</a>', re.S)
TIME = re.compile(r'data:text/calendar;[^"]*?base64,([A-Za-z0-9+/=]{1,16384})"')
UNION = re.compile(r'href="(/events-collection/[a-zA-Z0-9_-]+)"[^>]*>(.*?)</a>', re.S)


def _detail(card, url, load):
    target = urljoin(url, card[0])
    try:
        page = load(target)[0].decode("utf-8", "replace").partition("<h1")[-1]
    except SourceError:
        return None
    location = re.search(r'<label class="location">(.*?)</div>', page, re.S)
    venue = clean_text(location[1], 160) if location else ""
    core = clean_text(page.partition("Please be advised")[0], 2000)
    match = TIME.search(page)
    if not venue:
        listed = re.search(r"Location:\s*(.{4,140}?)(?:\s+Click |\s+Register |\s+RSVP |$)", core)
        venue = listed[1] if listed else ""
    if not match or not LOCAL.search(venue):
        return None
    try:
        item = Calendar.from_ical(base64.b64decode(match[1], validate=True)).walk("VEVENT")[0]
        start = item.decoded("dtstart").astimezone(TORONTO)
        end = item.decoded("dtend").astimezone(TORONTO)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None
    if end <= start:
        return None
    if start.strftime("%H%M%S") == "000000" and end.strftime("%H%M%S") == "235959":
        start, end = start.date(), end.date() + timedelta(days=1)
    return dict(title=clean_text(card[1], 180), start=start, end=end,
                venue=venue or "OCAD University", url=target, description=core,
                price="free" if re.search(r"\bCost\s*Free\b", core, re.I) else "unknown")


def _union(page, url, load):
    cards = UNION.findall(page.partition('class="group-header-wrapper past-events"')[0])
    for path, content in cards[:20]:
        label = re.search(r'<h2[^>]*>(.*?)</h2>', content, re.S)
        stamp = re.search(r'class="special-text">([^<]+)</div>', content)
        if not label or not stamp:
            continue
        try:
            day = datetime.strptime(stamp[1].strip(), "%b %d, %Y").date()
        except ValueError:
            continue
        target = urljoin(url, path)
        text = clean_text(load(target)[0].decode("utf-8", "replace").partition("©")[0], 6000)
        if not LOCAL.search(text):
            continue
        row = dict(title=clean_text(label[1], 180), start=day, url=target,
                   contacts=[dict(name="OCAD Student Union", email="info@ocadsu.org", url=url)])
        hours = re.search(r"(\d{1,2}:\d{2} [AP]M)\s*[-–]\s*(\d{1,2}:\d{2} [AP]M) at ([^.!]{3,130})", text)
        if hours:
            try:
                begin, end = (datetime.combine(day, datetime.strptime(value, "%I:%M %p").time(), TORONTO)
                              for value in hours.group(1, 2))
                if end > begin:
                    row.update(start=begin, end=end, venue=hours[3].strip())
            except ValueError:
                pass
        yield row


def ocad_rows(source, load):
    url = source["url"]
    page = load(url)[0].decode("utf-8", "replace")
    if source.get("studentUnion"):
        if not UNION.search(page) and "Upcoming Events" not in page:
            raise SourceError("OCAD Student Union calendar changed")
        return list(_union(page, url, load))
    cards = []
    for block in page.split('class="news-title"')[1:]:
        link = LINK.search(block)
        if link and not re.search(r'webinar|info.session|senate.meeting|transfer.tuesday', link[1], re.I):
            cards.append(link.groups())
    if not cards:
        raise SourceError("OCAD University calendar changed")
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = [row for row in pool.map(lambda card: _detail(card, url, load), cards[:36]) if row]
    if not rows:
        raise SourceError("No OCAD campus schedules could be verified")
    return rows
