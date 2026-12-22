"""Public Ottawa Festival Network and Rogers Centre listings with visible event links."""
import json
import re
from datetime import date, datetime, time, timedelta
from urllib.parse import urljoin

from event_sources import SourceError, clean_text, web_url


def ottawa_rows(source, load):
    body, page = load(source["url"])
    html = body.decode("utf-8", "replace")
    if source.get("id") == "ottawa-conventions":
        yield from convention_rows(html)
        return
    block = re.search(r'<script\b[^>]*\bid="wix-warmup-data"[^>]*>(.*?)</script>', html, re.S)
    if not block:
        raise SourceError("Missing Ottawa Festivals calendar")
    records = json.loads(block[1])["appsWarmupData"]["dataBinding"]["dataStore"]["recordsByCollectionId"]["EventCalendar"]
    links = {urljoin(page, path) for path in re.findall(r'href="([^"]+)"', html)}
    for item in records.values():
        address = item.get("address") or {}
        if address.get("subdivision") != "ON" or address.get("city") != "Ottawa":
            continue
        path = item.get("link-event-calendar-1-title") or ""
        url = urljoin(page, path)
        if not path.startswith("/calendar/") or url not in links:
            continue
        try:
            start = date.fromisoformat(item["eventStartDate"])
            end = date.fromisoformat(item.get("eventEndDate") or item["eventStartDate"])
            if item.get("startTime") and item.get("endTime"):
                start = datetime.combine(start, time.fromisoformat(item["startTime"]))
                end = datetime.combine(end, time.fromisoformat(item["endTime"]))
                if end < start and end.date() == start.date():
                    end += timedelta(days=1)
            else:
                end += timedelta(days=1)
        except (KeyError, TypeError, ValueError):
            continue
        venue = item.get("location") or ""
        area = address.get("formatted") or ""
        if area and area != "Ottawa, ON, Canada":
            venue = ", ".join(filter(None, (venue, area)))
        contact = {"role": "Event inquiries", "name": item["title"], "url": web_url(item.get("eventWebsite")) or url,
                   "email": item.get("emailAddress"), "phone": item.get("phoneNumber")}
        yield {"title": item["title"], "externalId": item.get("_id"), "url": url, "start": start, "end": end,
               "municipality": "Nepean" if "Nepean" in venue else "Ottawa", "venue": venue,
               "description": item.get("shortDescription"), "tags": item.get("eventCategories") or [],
               "price": "free" if "Free Event" in (item.get("specialDetails") or []) else "unknown",
               "contacts": [contact]}


CONVENTION_CONTACTS = {
    "cannexus-2027": {"name": "Heba Elhalees", "role": "Events manager · partnership inquiries",
                      "email": "heba@ceric.ca", "url": "https://cannexus.ceric.ca/partnership-opportunities/"},
    "2027-humane-canadas-summit-for-animals": {
        "name": "Humane Canada", "role": "Organizer · official summit dates",
        "url": "https://humanecanada.ca/en/sector-professionals/events"},
    "dpis-professional-development-week-pdw-2027": {
        "name": "DPI", "role": "Professional Development Week organizer", "url": "https://dpi-canada.com/pdw/"},
}


def convention_rows(html):
    # Calendar cards omit the year. Use only cards with an explicit year in their title.
    links = re.findall(r'<a href="(https://rogers-centreottawa[.]ca/events/[^"]+)"[^>]*>(.*?)</a>', html, re.S)
    if not links and "pl-cards__card-title" not in html:
        raise SourceError("Missing Rogers Centre event calendar")
    for url, card in links:
        title_match = re.search(r'<h3 class="pl-cards__card-title">(.*?)</h3>', card, re.S)
        span = re.search(r'<p class="pl-cards__eyebrow[^"]*">([A-Za-z]{3}) (\d{1,2})(?:[-–](\d{1,2}))?</p>', card)
        if not title_match or not span:
            continue
        title = clean_text(title_match[1], 180)
        year = re.search(r"\b20\d{2}\b", title)
        if not year or re.search(r"\b(virtual|online)\b", title, re.I):
            continue
        try:
            first = datetime.strptime(f"{span[1]} {span[2]} {year[0]}", "%b %d %Y").date()
            last = first.replace(day=int(span[3])) if span[3] else first
        except ValueError:
            continue
        if last >= first:
            contact = CONVENTION_CONTACTS.get(url.rstrip("/").rsplit("/", 1)[-1])
            yield {"contacts": [contact] if contact else [], "title": title, "url": url, "start": first, "end": last + timedelta(days=1),
                   "externalId": url, "venue": "Rogers Centre Ottawa, 55 Colonel By Drive", "municipality": "Ottawa"}
