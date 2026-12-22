"""Read SSU events without relying on its incomplete campus category filters."""
import calendar
from datetime import date, datetime
import html
import json
import re
from urllib.parse import urljoin

from event_sources import TORONTO
from mississauga_source import _milliseconds_timestamp

CAMPUSES = {
    "HMC": ("Mississauga", "Hazel McCallion Campus"),
    "DAV": ("Brampton", "Davis Campus"),
    "TRAF": ("Oakville", "Trafalgar Campus"),
}
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if i}
SCHEDULE = re.compile(
    r"\b([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\s*@\s*(DAV|HMC|TRAF)\b", re.I
)


def _contacts(city):
    # Public campus offices, never individual accommodation contacts.
    offices = {"Mississauga": ("hmc", "2335"), "Brampton": ("dav", "5005"),
               "Oakville": ("trc", "2304")}
    contacts = []
    if city in offices:
        code, ext = offices[city]
        contacts.append({"name": f"Sheridan Student Union · {city}", "role": "Campus office",
                         "email": f"ssui.{code}@sheridancollege.ca", "phone": f"905.845.9430 x {ext}",
                         "url": "https://www.thessu.ca/contact-us"})
    contacts.append({"name": "Sheridan Student Union", "role": "Programming and events directory",
                     "url": "https://www.thessu.ca/staff"})
    return contacts


def _visits(start, end, body):
    """SSU groups several campus stops under a single range, sometimes months long."""
    seen = set()
    for name, number, code in SCHEDULE.findall(body):
        month = MONTHS.get(name.lower())
        if not month:
            continue
        code = code.upper()
        try:
            day = date(start.year + int(month < start.month), month, int(number))
        except ValueError:
            continue
        if not start.date() <= day <= end.date() or (code, day) in seen:
            continue
        seen.add((code, day))
        begins = datetime.combine(day, start.timetz())
        ends = datetime.combine(day, end.timetz())
        yield code, begins, ends if ends > begins else None


def sheridan_rows(source, load):
    raw, _ = load(source["url"])
    items = json.loads(raw).get("upcoming")
    if not isinstance(items, list):
        raise ValueError("Expected SSU upcoming events")
    for item in items:
        if not isinstance(item, dict) or not item.get("fullUrl"):
            continue
        start = _milliseconds_timestamp(item.get("startDate"))
        end = _milliseconds_timestamp(item.get("endDate"))
        if not start:
            continue
        start, end = start.astimezone(TORONTO), end.astimezone(TORONTO) if end else None
        title = html.unescape(item.get("title") or "")
        location = item.get("location") or {}
        venue = location.get("addressTitle") or ""
        body = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", item.get("body") or "")).split())
        tags = item.get("categories") or []
        description = ""
        if re.search(r"Sheridan Students Only", body[:150], re.I):
            description = "Sheridan students only."
        elif "Sheridan Students, Staff & Faculty" in body[:150]:
            description = "For Sheridan students, staff and faculty."
        elif "Open to Sheridan Students + 2 Guests" in body[:150]:
            description = "For Sheridan students and up to two guests."
        free = "FREE" in tags or body.startswith(("FREE EVENT", "FREE DROP-IN EVENT"))
        row = {
            "externalId": item.get("id"), "title": title, "start": start, "end": end,
            "url": urljoin(source["pageUrl"], item["fullUrl"]), "venue": venue,
            "description": description, "tags": tags,
            "price": "free" if free else "paid" if re.search(r"\$\d+/ticket", body[:150]) else "unknown",
        }
        if re.search(r"all campuses", f"{title} {venue}", re.I):
            if not end:
                continue
            for code, begins, ends in _visits(start, end, body):
                city, campus = CAMPUSES[code]
                info = description
                # This listing's date index and Thursday label agree, but the
                # second printed day number conflicts and its time differs.
                if (code == "TRAF" and begins.date() == date(2027, 1, 28)
                        and "winter-clubs-fair-2027" in row["url"]):
                    ends = None
                    info += " The organizer lists conflicting dates for Trafalgar. Confirm before visiting."
                yield {**row, "title": re.sub(r"\s*\(all campuses\)", "", title, flags=re.I),
                       "externalId": f"{item.get('id') or row['url']}-{code}",
                       "venue": campus, "municipality": city, "start": begins, "end": ends,
                       "description": info.strip(), "contacts": _contacts(city)}
            continue
        city = (location.get("addressLine2") or "").split(",")[0].strip()
        marker = re.search(r"\b(DAV|HMC|TRAF)\b", f"{title} {venue}", re.I)
        if marker:
            city = CAMPUSES[marker.group().upper()][0]
        elif "Trafalgar Campus" in venue:
            city = "Oakville"
        elif "Davis Campus" in venue:
            city = "Brampton"
        if city:
            yield {**row, "municipality": city, "contacts": _contacts(city)}
