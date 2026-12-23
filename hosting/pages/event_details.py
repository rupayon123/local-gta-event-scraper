"""Public, server-rendered opportunity pages. The browser still owns saved lists."""
from datetime import date, datetime, timedelta
from hashlib import sha256
from html import escape
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

# The static Pages build also runs directly from hosting/pages.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from attendance import attendance_text

TORONTO = ZoneInfo("America/Toronto")
SITE = "https://local-gta-event-scraper.pages.dev"
FORMATS = {
    "cultural-festivals": "Cultural & religious festivals",
    "pet-shows": "Pet shows & conventions",
    "drive-through": "Drive-through experiences",
    "halloween": "Halloween events",
    "tech-accessibility": "Tech & accessibility summits",
    "holiday-markets": "Holiday markets",
    "public-expos": "Expos & conventions",
    "community-events": "Community events",
}


def _slug(value):
    text = unicodedata.normalize("NFKD", str(value).replace("’", "-")).encode("ascii", "ignore").decode().lower()
    return re.sub("[^a-z0-9]+", "-", text).strip("-")


def event_path(event):
    slug = _slug(event["title"])[:68].rstrip("-") or "event"
    key = str(event["id"]).lower()
    if not re.fullmatch("[a-z0-9]{12,}", key):
        key = sha256(key.encode()).hexdigest()
    return f"/events/{slug}-{key[:12]}"


def _href(value):
    if not isinstance(value, str) or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        return ""
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname and url.username is None:
            return escape(value)
    except ValueError:
        pass
    return ""


def _link(value, label, style=""):
    href = _href(value)
    if not href:
        return ""
    attr = f' class="{style}"' if style else ""
    return f'<a{attr} href="{href}" rel="noreferrer">{escape(label)} ↗</a>'


def attendance_line(event):
    # Listings are already links. Keep their content readable without a nested link.
    return f'<span class="entry-attendance">{escape(attendance_text(event))}</span>'


def _attendance_fact(event):
    value = event.get("attendance")
    source = _link(value.get("sourceUrl"), "Source") if isinstance(value, dict) else ""
    label = attendance_text(event).removeprefix("Attendance ")
    return escape(label[:1].upper() + label[1:]) + (f" · {source}" if source else "")


def _local(value):
    if not value:
        return None
    if len(value) == 10:
        return date.fromisoformat(value)
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment.astimezone(TORONTO) if moment.tzinfo else moment.replace(tzinfo=TORONTO)


def _bounds(event):
    start, end = _local(event["start"]), _local(event.get("end"))
    if not isinstance(start, datetime) or event.get("allDay"):
        # An iCalendar date-only DTEND is exclusive. The collector's explicit last day is inclusive.
        first = _local(event.get("localStartDay")) or date.fromisoformat(start.isoformat()[:10])
        last = _local(event.get("localEndDay"))
        if not last and end:
            last = end.date() if isinstance(end, datetime) else end - timedelta(days=1)
        return first, max(first, last or first)
    return start, end if isinstance(end, datetime) and end > start else None


def _day(value):
    return f"{value:%B} {value.day}, {value.year}"


def _schedule(event):
    first, last = _bounds(event)

    def stamp(value, show_day=True):
        label = _day(value) if show_day else ""
        if isinstance(value, datetime):
            label += (", " if show_day else "") + value.strftime("%I:%M %p").lstrip("0")
        return f'<time datetime="{value.isoformat()}">{label}</time>'

    text = stamp(first)
    timed = isinstance(first, datetime)
    if last and first != last:
        text += " to " + stamp(last, not timed or last.date() != first.date())
    return text + (" (Toronto time)" if timed else "")


def _description(event):
    # Collector summaries can end mid-word at their length limit.
    value = (event.get("description") or "").strip()
    if len(value) >= 318 and value[-1] not in ".!?…":
        value = value.rsplit(" ", 1)[0].rstrip(",.") + "…"
    return value


def _contacts(event):
    rows = []
    seen = set()
    for person in event.get("contacts") or []:
        role = person.get("role") or ""
        name = person.get("name") or role or "Contact the organizer"
        anchor = _link(person.get("url"), name)
        if not anchor or (anchor, role) in seen:
            continue
        seen.add((anchor, role))
        note = f"<span>{escape(role)}</span>" if role and name != role else ""
        rows.append(f"<li>{anchor}{note}</li>")
    if not rows:
        return ""
    return ('<section class="detail-contacts"><h2>Organizer contacts</h2>'
            '<p>Use the links below or copy the event info for published emails and phone numbers.</p>'
            f'<ul>{"".join(rows)}</ul></section>')


def _related(events):
    rows = []
    for event in events[:3]:
        when = _day(_bounds(event)[0])
        city = event.get("municipality") or event["region"]
        rows.append(f'<li><a href="{event_path(event)}">{escape(event["title"])}</a>'
                    f'<span>{when} · {escape(city)}</span>{attendance_line(event)}</li>')
    if not rows:
        return ""
    return f'<section class="detail-related"><h2>More events</h2><ul>{"".join(rows)}</ul></section>'


def detail(event, source, related):
    """Return the content of the page's main element. All feed text is escaped."""
    item = event["opportunity"]
    region = event["region"]
    tags = [FORMATS.get(item.get("type"), "Events"), event.get("campus")]
    place = event.get("venue") or "Check the event website for the venue"
    city = event.get("municipality") or region
    if city.casefold() not in place.casefold():
        place += ", " + city
    price = {"free": "Free", "paid": "Paid"}.get(event.get("price"), "Check with the organizer")
    blurb = _description(event)
    overview = f'<p class="detail-description">{escape(blurb)}</p>' if blurb else ""
    key = escape(event["id"])
    action = {
        "organizer-invites": "See participation details",
        "drive-through-visit": "Plan a visit",
    }.get(item.get("status"), "Check with the organizer")
    action_link = _link(item.get("actionUrl"), action, "secondary-button")
    label = item.get("label") or "How to take part"
    note = item.get("detail") or "Ask the organizer about availability and participation requirements."
    source = source or {}
    name = source.get("name") or event.get("source") or "Event listing"
    website = event.get("sourceUrl") or source.get("page") or source.get("url")
    attribution = _link(website, name) or escape(name)
    return f'''<nav class="detail-breadcrumbs" aria-label="Event directory">
  <a href="/events">Events</a> <span aria-hidden="true">›</span>
  <a href="/events/{_slug(region)}">{escape(region)}</a>
</nav>
<article class="event-detail">
  <header>
    <p class="detail-type">{escape(" · ".join(filter(None, tags)))}</p>
    <h1>{escape(event["title"])}</h1>
  </header>
  <dl class="detail-facts">
    <div><dt>When</dt><dd>{_schedule(event)}</dd></div>
    <div><dt>Where</dt><dd>{escape(place)}</dd></div>
    <div><dt>Admission</dt><dd>{price}</dd></div>
    <div><dt>Attendance</dt><dd>{_attendance_fact(event)}</dd></div>
  </dl>
  {overview}
  <div class="detail-actions">
    {_link(event.get("url"), "Event website", "primary-button")}
    <button class="secondary-button" id="detail-save" type="button" data-event-id="{key}" aria-pressed="false" hidden>Save event</button>
    <button class="secondary-button" id="detail-copy" type="button" data-event-id="{key}" hidden>Copy event info</button>
  </div>
  <p id="detail-status" role="status"></p>
  <section class="detail-outreach">
    <h2>{escape(label)}</h2>
    <p>{escape(note)}</p>
    {action_link}
  </section>
  {_contacts(event)}
  <p class="detail-source">Listed by {attribution}</p>
</article>
{_related(related)}'''


def event_ld(event, source):
    """Restrict Event markup to public, physical listings with a named venue and street."""
    venue = event.get("venue") or ""
    city = event.get("municipality")
    item = event.get("opportunity") or {}
    notes = " ".join(event.get(key) or "" for key in ("title", "description", "venue"))
    notes += " " + (item.get("detail") or "")
    if not city or not event.get("title") or not event.get("start") or event.get("campus") or not _href(event.get("url")):
        return None
    if re.search(r"\b(virtual|online only|invitation|invite.only|members? only|membership required|"
                 r"approval required|private|cancelled|canceled|postponed|tbd|tba)\b", notes, re.I):
        return None
    if event.get("price") not in {"free", "paid"} and not (
        item.get("type") == "cultural-festivals" and "markets" in (event.get("interests") or [])
    ):
        return None
    address = re.search(r",\s*(\d+[A-Za-z]?(?:[-–]\d+)?\s+[^,]+)", venue)
    if not address or not venue[:address.start()].strip():
        return None
    try:
        first, last = _bounds(event)
    except (KeyError, ValueError, TypeError):
        return None
    data = {
        "@context": "https://schema.org", "@type": "Event", "name": event["title"],
        "url": SITE + event_path(event), "startDate": first.isoformat(),
        "location": {
            "@type": "Place", "name": venue[:address.start()].strip(),
            "address": {"@type": "PostalAddress", "streetAddress": address[1].strip(),
                        "addressLocality": city, "addressRegion": "ON", "addressCountry": "CA"},
        },
    }
    postal_code = re.search(r"\b[A-Z]\d[A-Z] ?\d[A-Z]\d\b", venue)
    if postal_code:
        data["location"]["address"]["postalCode"] = postal_code[0]
    if last:
        data["endDate"] = last.isoformat()
    if _description(event):
        data["description"] = _description(event)
    return data
