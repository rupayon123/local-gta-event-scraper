"""Official Greater Toronto Area institutional calendars and orientation listings."""
from datetime import date, datetime, timedelta
import re
from urllib.parse import urljoin

from event_sources import SourceError, TORONTO, _tribe_rows, clean_text


def _field(markup, pattern, limit=240):
    match = re.search(pattern, markup, re.S | re.I)
    return clean_text(match[1], limit) if match else ""


def _toronto_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(TORONTO)


def _tyndale(url, load):
    for page in range(4):
        body, base = load(url if not page else f"{url}?page={page}")
        markup = body.decode(errors="replace")
        cards = markup.split('<div class="fp-event">')[1:]
        if not cards:
            raise SourceError("No Tyndale event cards found")
        for card in cards:
            title = re.search(r'<h2[^>]*event-title-v[^>]*>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', card, re.S)
            venue = _field(card, r'map-pin\.svg"[^>]*>([^<]+)')
            stamps = re.findall(r'<time datetime="([^"]+)"', card.split('</p>', 1)[0])
            if not title or not stamps or not re.search(r'\b(tyndale|hybrid|in person|toronto)\b', venue, re.I):
                continue
            start = _toronto_time(stamps[0])
            end = _toronto_time(stamps[1]) if len(stamps) > 1 else None
            # Some courses publish a semester range, not a continuous event.
            if end and end - start > timedelta(days=7):
                continue
            yield dict(title=title[2], url=urljoin(base, title[1]), start=start, end=end,
                       venue="Tyndale University · Hybrid" if venue == "Hybrid" else venue)
        if not re.search(fr'<a href="\?page={page + 1}"[^>]+rel="next"', markup):
            break


def _guelph_humber(url, load):
    body, base = load(url)
    cards = body.decode(errors="replace").split('class="description-wrapper')[1:]
    if not cards:
        raise SourceError("No University of Guelph-Humber events found")
    for index, card in enumerate(cards):
        match = re.search(r'<a href="(/news-events/events/[^"]+)" rel="bookmark">(.*?)</a>', card, re.S)
        stamp = _field(card, r'class="date-start-end-wrapper">(.*?)</div>')
        mode = _field(card, r'class="field field--name-field-event-type[^"]*">([^<]+)')
        if not match or mode.lower() in ("virtual", "online", "online only"):
            continue
        times = re.search(r'(\w+ \d+, \d{4}) (\d+:\d\d [AP]M)(?: to (\d+:\d\d [AP]M))?', stamp)
        if not times:
            continue
        start = datetime.strptime(times[1] + " " + times[2], "%B %d, %Y %I:%M %p")
        end = datetime.strptime(times[1] + " " + times[3], "%B %d, %Y %I:%M %p") if times[3] else None
        link = urljoin(base, match[1])
        venue = ""
        if index < 10:
            try:
                detail, _ = load(link)
                venue = _field(detail.decode(errors="replace"),
                               r'field__label">Location</div>\s*<div class="field__item">(.*?)</div>')
            except SourceError:
                pass  # The listing itself still supplies a dated link.
        title = clean_text(match[2], 180)
        if title.isupper():
            title = title.title()
        yield dict(title=title, url=link, start=start, end=end, venue=venue)


def _mississauga(url, load):
    body, base = load(url)
    cards = body.decode(errors="replace").split('class="events--link"')[1:]
    if not cards:
        raise SourceError("No UTM events found")
    for card in cards:
        link = _field(card, r'href="([^"]+)"', 1200)
        title = _field(card, r'class="field field-name-title">(.*?)</span>')
        dates = _field(card, r'class="events--date">(.*?)</div>')
        hours, _, venue = _field(card, r'class="events--time">(.*?)</div>').partition("|")
        audience = _field(card, r'class="field field-name-field-whats-on-audience">(.*?)</div>')
        # Exclude closed staff programming and annual schedules without specific dates.
        if not link or not title or "faculty" in audience.lower() or venue.strip().lower() in {"online", "virtual"}:
            continue
        day = re.fullmatch(r'(?:(\w+ \d+)\s*[-–]\s*)?(\w+ \d+), (\d{4})', dates)
        if not day:
            continue
        first = datetime.strptime((day[1] or day[2]) + ", " + day[3], "%B %d, %Y").date()
        last = datetime.strptime(day[2] + ", " + day[3], "%B %d, %Y").date()
        if first > last:
            first = first.replace(year=first.year - 1)
        # A reviewed employer-facing entry carries registration info for this date.
        if first == date(2027, 1, 19) and title == "Get Hired Fair":
            continue
        clock = [datetime.strptime(t, "%I:%M %p").time() for t in re.findall(r'\d+:\d\d [ap]m', hours, re.I)]
        start = datetime.combine(first, clock[0]) if clock else first
        end = datetime.combine(last, clock[1]) if len(clock) == 2 else None
        if not clock:
            end = last + timedelta(days=1)
        yield dict(title=title, url=urljoin(base, link), start=start, end=end, venue=venue.strip())


def _boreal(url, load):
    body, base = load(url)
    markup = body.decode(errors="replace")
    # The linked programme confirms the year, attendance requirement and times.
    schedule = "https://collegeboreal.ca/wp-content/uploads/2026/12/horaire-decouverte-de-votre-campus-8-janvier-2027.pdf"
    if schedule in markup:
        yield dict(title="First-year campus orientation", start=datetime(2027, 1, 8, 10),
                   end=datetime(2027, 1, 8, 14), url=schedule,
                   venue="Collège Boréal Toronto, 60 Distillery Lane", category="community")
    section = re.search(r'Cliniques mobiles Service Canada(.*?)(?:<hr|<h[1-6])', markup, re.S | re.I)
    if not section:
        if "orientation" not in markup.lower():
            raise SourceError("Unrecognized Boréal orientation calendar")
        return
    line = _field(section[1], r'Campus de Toronto\s*:(.*?)</p>')
    months = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
    for day, month, year in re.findall(r'(\d{1,2}) (\w+) (\d{4})', line.lower()):
        if month in months:
            yield dict(title="Service Canada mobile clinic for students", start=date(int(year), months.index(month)+1, int(day)),
                       url=base, venue="Collège Boréal Toronto, 60 Distillery Lane", category="community")


def gta_rows(source, window_start, window_end, load):
    source_id = source["id"]
    if source_id.startswith(("rcm-", "cmcc-")):
        yield from gta_other_rows(source, window_start, window_end, load)
        return
    if source_id in {"uoft-trinity", "uoft-st-michaels"}:
        for index, row in enumerate(_tribe_rows(source, window_start, window_end)):
            fields = f"{row.get('venue')} {row.get('title')}"
            if row.get("online") or re.search(r'\b(online|virtual|zoom|collegium meeting)\b', fields, re.I):
                continue
            if (not row.get("venue") and index < 8
                    and (row.get("url") or "").startswith("https://stmikes.utoronto.ca/event/")):
                try:
                    detail, _ = load(row["url"])
                    hall = re.search(r'Alumni Hall 100 \(AH100\)<br\s*/?>121 St\. Joseph Street',
                                     detail.decode(errors="replace"), re.I)
                    if hall:
                        row["venue"] = "Alumni Hall 100 (AH100), 121 St. Joseph Street"
                except SourceError:
                    pass
            yield row
        return
    adapters = {
        "guelph-humber-events": _guelph_humber,
        "utm-campus-life": _mississauga,
        "tyndale-events": _tyndale,
        "boreal-toronto": _boreal,
    }
    if source_id not in adapters:
        raise SourceError("Unrecognized GTA campus calendar")
    yield from adapters[source_id](source["url"], load)


def gta_other_rows(source, window_start, window_end, load):
    """Toronto campus concerts, open houses, institutional fairs and tours."""
    key = source["id"]
    if key == "rcm-concerts":
        seen = set()
        for page in range(1, 10):
            body, url = load(source["url"].split("?")[0] + "?page=" + str(page))
            cards = re.findall(
                r'class="tps-card-item-date-inner">([^<]+)</div></div><a class="tps-card-item-title[^"]*" href="(/concert/[^"]+)">(.*?)</a>',
                body.decode("utf-8", "replace"), re.S)
            if not cards and page == 1:
                raise SourceError("No Royal Conservatory concert cards found")
            count = 0
            for date_text, link, title in cards:
                try:
                    start = datetime.strptime(date_text.replace("Sept ", "Sep "), "%b %d, %Y %I:%M %p").replace(tzinfo=TORONTO)
                except ValueError:
                    continue
                if start.date() >= window_end:
                    return
                if (link, start) in seen:
                    continue
                seen.add((link, start))
                count += 1
                yield dict(title=clean_text(title, 180), start=start, url=urljoin(url, link), category="music")
            if len(cards) < 12 or not count:
                return
        return

    body, url = load(source["url"])
    html = re.sub(r"<!--.*?-->|<(script|style)\b[^>]*>.*?</\1>", "", body.decode("utf-8", "replace"), flags=re.S | re.I)
    text = clean_text(re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", html)), 16000)
    date_pattern = r"([A-Z][a-z]+ \d{1,2}, \d{4})"
    times = r"(\d{1,2}(?::\d{2})?)\s*([ap]\.m\.)?\s*[-–]\s*(\d{1,2}(?::\d{2})?)\s*([ap]\.m\.)"
    options = {
        "cmcc-open-house": ("CMCC Open House", r"Open House [A-Za-z]+, " + date_pattern + r" [·-] " + times),
        "cmcc-events": ("CMCC Practice OpportUnity", r"Practice OpportUnity!? Save the Date: In-person [-–] [A-Za-z]+, " + date_pattern),
    }
    title, pattern = options[key]
    for match in re.finditer(pattern, text):
        day = datetime.strptime(match[1], "%B %d, %Y").date()
        if not window_start <= day < window_end:
            continue
        row = dict(title=title, start=day, url=url, category="learning")
        if len(match.groups()) > 1:
            def clock(value, ampm):
                value += "" if ":" in value else ":00"
                time = datetime.strptime(value + ampm.replace(".", ""), "%I:%M%p").time()
                return datetime.combine(day, time, TORONTO)
            row.update(start=clock(match[2], match[3] or match[5]), end=clock(match[4], match[5]))
        if key == "cmcc-events":
            row["opportunity"] = dict(type="community-events", status="review", label="Ask about participating",
                                      actionUrl=url, detail="Ask CMCC about employer exhibits and sponsorship eligibility for the in-person event.")
        if key == "cmcc-open-house" and "Cost Free" in text:
            row["price"] = "free"
        yield row
