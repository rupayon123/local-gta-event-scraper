"""University of Toronto Scarborough orientation and winter welcome calendars."""
import re
from datetime import date, timedelta
from html import unescape

CONTACT = "https://www.utsc.utoronto.ca/studentlife/contact"
LIFE = dict(name="UTSC Student Life Programs", role="Student Life inquiries", url=CONTACT,
            email="studentlife.utsc@utoronto.ca", phone="+14162085129")
CLUBS = dict(name="UTSC Campus Groups", role="Club inquiries", url=CONTACT,
             email="campusgroups.utsc@utoronto.ca")


def _text(fragment):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def utsc_rows(source, load):
    body, url = load(source["url"])
    if isinstance(body, bytes):
        body = body.decode("utf-8", "replace")
    cards = re.split(r'<div\s+class="event-details"\s*>', body)[1:]
    if not cards:
        raise ValueError("No UTSC orientation event cards found")
    valid = False
    for card in cards:
        title = re.search(r"<h2[^>]*>(.*?)</h2>", card, re.S)
        day = re.search(r'<time[^>]*datetime="(\d{4}-\d\d-\d\d)', card)
        place = re.search(r'<span class="location">(.*?)</span>', card, re.S)
        if not title or not day:
            continue
        try:
            start = date.fromisoformat(day[1])
        except ValueError:
            continue
        valid = True
        name = _text(title[1])
        # The separate careers listing has actual hours and employer registration.
        if re.search(r"summer (?:and|&) full.time job fair|^askme\b|cancelled|canceled", name, re.I):
            continue
        text = _text(card.split("details-content", 1)[-1].split("</li>", 1)[0])
        if re.search(r"\bclubs? fair\b", text, re.I) and "clubs fair" not in name.lower():
            name += " and Clubs Fair"
        row = dict(title=name if "UTSC" in name else "UTSC " + name,
                   # Drupal emits noon UTC for date-only entries.
                   start=start, end=start + timedelta(days=1),
                   venue=_text(place[1]) if place else "University of Toronto Scarborough",
                   url=url, contacts=[LIFE], category="community")
        if re.search(r"clubs? fair|\bexpo\b|community/campus booths", name+" "+text, re.I):
            row["contacts"] = [LIFE, CLUBS]
            label = "Check community or club partnerships"
            detail = "Ask Student Life or Campus Groups whether a student club can work with an outside organization. Confirm booth eligibility and campus rules first."
        elif re.search(r"orientation|frosh|welcome day|learning abroad fair", name, re.I):
            label = "Ask Student Life about participation"
            detail = "This program is for students. Ask Student Life which organizers accept outside contributions and check registration restrictions before attending."
        else:
            yield row
            continue
        row["opportunity"] = dict(type="community-events", status="review", label=label,
                                  detail=detail, actionUrl=CONTACT)
        yield row
    if not valid:
        raise ValueError("UTSC event cards contained no valid dates")
