"""Public Simcoe County municipal event calendars and organizer contact fields."""
from html.parser import HTMLParser
import re
from urllib.parse import urljoin


class _TownList(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.depth = 0
        self.title_open = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div" and "data-calendar-list-result" in attrs:
            self.depth = 1
            self.path = ""
            self.title = []
            self.times = []
            self.title_open = False
        elif not self.depth:
            return
        elif tag == "div":
            self.depth += 1
        elif tag == "a" and not self.path:
            path = attrs.get("href") or ""
            if re.fullmatch(r"/community-recreation/events/[a-zA-Z0-9_-]+/?", path):
                self.path = path
                self.title_open = True
        elif tag == "time" and attrs.get("datetime"):
            self.times.append(attrs["datetime"])

    def handle_data(self, data):
        if self.title_open:
            self.title.append(data)

    def handle_endtag(self, tag):
        if tag == "a":
            self.title_open = False
        if tag == "div" and self.depth:
            self.depth -= 1
            if not self.depth and self.path and self.times:
                title = " ".join("".join(self.title).split())
                if title and not re.match(r"^(?:cancell?ed|postponed)\b", title, re.I):
                    self.rows.append((self.path, title, self.times))


def innisfil_rows(source, load):
    body, base = load(source["url"])
    parser = _TownList()
    parser.feed(body.decode("utf-8", errors="replace"))
    parser.close()
    if not parser.rows:
        raise ValueError("No dated event list on the Innisfil calendar")
    seen = set()
    for path, title, times in parser.rows:
        # Recurrences share a URL containing the first date. Use the actual time elements.
        if (path, times[0]) in seen:
            continue
        seen.add((path, times[0]))
        yield {"title": title, "url": urljoin(base, path), "externalId": path,
               "start": times[0], "end": times[1] if len(times) > 1 else None}


def _barrie_details(body, url):
    from event_sources import clean_text
    fields = {}
    # City event submissions have labeled contact fields separate from descriptions.
    for label, value in re.findall(
        r'<div class="field__label">([^<]+)</div>\s*<div class="field__item">([^<]+)</div>',
        body.decode("utf-8", errors="replace")
    ):
        fields[label] = clean_text(value, 180)
    details = {}
    if "@" in fields.get("Contact", ""):
        fields.setdefault("Email", fields.pop("Contact"))
    if fields.get("Contact") or fields.get("Email") or fields.get("Phone"):
        details["contacts"] = [dict(name=fields.get("Contact") or fields.get("Organization"),
                                    role=(fields.get("Organization") if fields.get("Contact") else "") or "Published event contact",
                                    email=fields.get("Email"), phone=fields.get("Phone"), url=url)]
    if venue := fields.get("Location"):
        details["venue"] = ", ".join(filter(None, [venue, fields.get("Address")]))
        if venue.lower().startswith("friday harbour"):
            details["municipality"] = "Innisfil"
    cost = fields.get("Cost", "")
    if re.match(r"^(?:free to attend|complimentary admission|free$)", cost, re.I):
        details["price"] = "free"
    elif re.match(r"^\$[1-9]", cost):
        details["price"] = "paid"
    return details


def barrie_rows(source, window_start, window_end, load):
    """Try six show and festival pages for contacts. The calendar is independently usable."""
    import time
    from event_sources import SourceError
    from fullcalendar_source import fullcalendar_rows

    rows = list(fullcalendar_rows(source, window_start, window_end, load))
    candidates = {}
    start, end = window_start.isoformat(), window_end.isoformat()
    for row in rows:
        if not row.get("start") or row["start"][:10] >= end or (row.get("end") or row["start"])[:10] < start:
            continue
        url = row.get("url") or ""
        if not re.fullmatch(r"https://www\.barrie\.ca/community-recreation-environment/community-events/[a-z0-9-]+", url):
            continue
        if re.search(r"show|fest|expo|market|conference|convention|fair", row["title"], re.I):
            candidates.setdefault(url, row["start"])
    details = {}
    for url in sorted(candidates, key=candidates.get)[:6]:
        time.sleep(0.3)
        try:
            body, _ = load(url, allowed_hosts={"www.barrie.ca"})
            details[url] = _barrie_details(body, url)
        except (SourceError, OSError, ValueError):
            continue
    for row in rows:
        yield {**row, **details.get(row.get("url"), {})}
