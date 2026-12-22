"""City of Toronto's public, organizer-submitted Festivals & Events calendar."""
import codecs
from datetime import date, datetime, timedelta
import json
import re
import time
from urllib.request import ProxyHandler, Request, build_opener

from event_sources import (SourceError, TORONTO, USER_AGENT, _approved_request,
                           _PublicRedirects, clean_text, web_url)

# The City's open-data file includes past events and can exceed 250 MiB.
# Only this one approved resource uses a larger, streaming download budget.
HOSTS = {"ckan0.cf.opendata.inter.prod-toronto.ca"}
MAX_DOWNLOAD = 384 * 1024 * 1024
MAX_RECORD = 1024 * 1024


def _chunks(url):
    request = Request(_approved_request(url, HOSTS), headers={
        "User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Encoding": "identity",
    })
    opener = build_opener(ProxyHandler({}), _PublicRedirects(HOSTS))
    deadline = time.monotonic() + 100
    total = 0
    with opener.open(request, timeout=20) as response:
        if response.length is not None and response.length > MAX_DOWNLOAD:
            raise SourceError("Toronto festival archive exceeds the size limit")
        while chunk := response.read1(128 * 1024):
            total += len(chunk)
            if total > MAX_DOWNLOAD or time.monotonic() > deadline:
                raise SourceError("Toronto festival download exceeded the size or time limit")
            yield chunk


def _records(chunks):
    """Incrementally decode the City's {"value":[...]} envelope, including split UTF-8."""
    utf8 = codecs.getincrementaldecoder("utf-8-sig")()
    decoder = json.JSONDecoder()
    pending = ""
    state = "header"
    for chunk in chunks:
        pending += utf8.decode(chunk)
        if state == "header":
            header = re.match(r'^\s*\{\s*"value"\s*:\s*\[', pending)
            if not header:
                if len(pending) > 512:
                    raise SourceError("Unexpected Toronto festival response")
                continue
            pending = pending[header.end():]
            state = "first"
        position = 0
        while position < len(pending) and state != "end":
            if pending[position].isspace():
                position += 1
                continue
            if state in ("first", "delimiter") and pending[position] == "]":
                state = "end"
                position += 1
                break
            if state == "delimiter":
                if pending[position] != ",":
                    raise SourceError("Invalid Toronto festival archive delimiter")
                state = "record"
                position += 1
                continue
            try:
                record, end = decoder.raw_decode(pending, position)
            except json.JSONDecodeError:
                break
            if not isinstance(record, dict) or end - position > MAX_RECORD:
                raise SourceError("Invalid Toronto festival record")
            yield record
            position, state = end, "delimiter"
        pending = pending[position:]
        if len(pending) > MAX_RECORD:
            raise SourceError("Toronto festival record exceeds the size limit")
    pending += utf8.decode(b"", final=True)
    if state != "end" or pending.strip() != "}":
        raise SourceError("Incomplete Toronto festival archive")


def _schedule(item, instant):
    locations = item.get("event_locations") or []
    if len(locations) == 1:
        place = locations[0]
        venue = ", ".join(dict.fromkeys(filter(None, [
            place.get("location_name"), place.get("location_address")
        ])))
        try:
            slots = json.loads(place.get("location_dates") or "[]")
        except (ValueError, TypeError):
            slots = []
    else:
        venue = next((", ".join(day.get("locations") or []) for day in item.get("event_dates", [])
                      if day.get("date") == int(instant.timestamp() * 1000)), "")
        slots = []
    day = instant.date()
    for slot in slots:
        if slot.get("allday_chk") == "Yes" and instant.hour == instant.minute == 0:
            if len(slots) == 1 and slot.get("event_frequency") == "Single Date":
                first = date.fromisoformat(slot["startdate"])
                last = date.fromisoformat(slot.get("enddate") or slot["startdate"])
                if first <= day <= last:
                    return first, last + timedelta(days=1), venue
            return day, day + timedelta(days=1), venue
        if slot.get("starttime") == instant.strftime("%I:%M %p") and slot.get("endtime"):
            end = datetime.strptime(slot["endtime"], "%I:%M %p").time()
            # For a single overnight booking the City may publish the same
            # start hour on BOTH dates. Resolve both rows to the original span.
            if (len(slots) == 1 and slot.get("event_frequency") == "Single Date"
                    and end < instant.time() and slot.get("startdate") and slot.get("enddate")):
                first = date.fromisoformat(slot["startdate"])
                last = date.fromisoformat(slot["enddate"])
                if last == first + timedelta(days=1) and day in (first, last):
                    return (datetime.combine(first, instant.time(), TORONTO),
                            datetime.combine(last, end, TORONTO), venue)
            if end > instant.time():
                return instant, datetime.combine(day, end, TORONTO), venue
    return instant, None, venue


# Official inquiries pages checked 2026-12-22. These are venue contacts,
# not necessarily the producer of a show using the venue.
_CITY_ARTS = "https://www.toronto.ca/explore-enjoy/history-art-culture/"
_VENUE_CONTACTS = {
    "Clark Centre for the Arts": (
        "Clark Centre for the Arts", "Venue bookings", "cca@toronto.ca", "416-396-4800",
        "https://www.toronto.ca/services-payments/venues-facilities-bookings/booking-city-facilities/rentals-parties/"),
    "Toronto Sculpture Garden": (
        "Katriina Campitelli", "Public Art Officer · Toronto Sculpture Garden",
        "Katriina.Campitelli@toronto.ca", "647-458-5657",
        _CITY_ARTS + "public-art/public-art-monuments-collection/comp-sculpture-garden/"),
    "Evergreen Brick Works": (
        "Evergreen Brick Works", "Venue inquiries", "info@evergreen.ca", "416-596-7670",
        "https://www.evergreen.ca/about-us/contact-us/"),
    "Leslie Grove Gallery": (
        "Artists’ Network", "Leslie Grove Gallery inquiries", "info@artistsnetwork.ca", "416-465-0302",
        "https://www.artistsnetwork.ca/contact"),
    "Urbanspace Gallery": (
        "Urbanspace Gallery", "Venue events", "events@urbanspace.org", "", "https://www.urbanspacegallery.ca/"),
    "Minami Toronto": (
        "Minami Toronto", "Venue inquiries", "info@minamitoronto.com", "416-519-9182",
        "https://www.minamitoronto.com/contact"),
    "Young People's Theatre": (
        "Young People’s Theatre", "Venue box office", "", "416-862-2222 x1",
        "https://www.youngpeoplestheatre.org/about-ypt/faqs/"),
    "Ignite Gallery": (
        "OCAD University", "Venue switchboard", "", "416-977-6000", "https://www.ocadu.ca/"),
    "Toronto Reference Library, TD Gallery": (
        "Toronto Public Library", "Answerline", "answerline@tpl.ca", "416-397-5981", "https://tpl.ca/locations/trl/"),
    "Meridian Hall": (
        "TO Live", "Venue box office", "boxoffice@tolive.com", "416-366-7723",
        "https://www.tolive.com/Event-Details-Page/reference/Giggly-Squad-2027"),
    "Toronto History Museums": (
        "Toronto History Museums", "Museum team", "tohistorymuseums@toronto.ca", "",
        _CITY_ARTS + "museums/global-table-toronto/"),
}


def _local_contacts(item):
    # Program pages take precedence over location. A market may have a
    # different operator from the host venue, even at the same street address.
    title = clean_text(item.get("event_name"), 220)
    if title.startswith("Skate Lending Library at "):
        yield ("Anthony De Laurentis", "Supervisor, Community Recreation · Skate Lending Library",
               "anthony.delaurentis@toronto.ca", "416-394-5433",
               "https://www.toronto.ca/explore-enjoy/parks-recreation/program-activities/"
               "ice-snow-activities/public-leisure-skating/skate-lending-library/")
    if title == "Allan Gardens Saturday Farmers' Market":
        yield ("Friends of Allan Gardens", "Farmers’ market inquiries", "market@friendsofallangardens.ca", "",
               "https://www.friendsofallangardens.ca/saturday-farmers-market")
        yield ("Friends of Allan Gardens", "General inquiries", "info@friendsofallangardens.ca", "",
               "https://www.friendsofallangardens.ca/saturday-farmers-market")
    if title == "Sorauren Farmers' Market":
        yield ("Sorauren Farmers’ Market", "Market contact form", "", "", "https://www.soraurenmarket.com/contact")
    places = item.get("event_locations") or []
    if len(places) == 1 and isinstance(places[0], dict):
        venue = clean_text(places[0].get("location_name"), 160)
        if venue in _VENUE_CONTACTS:
            yield _VENUE_CONTACTS[venue]
        if venue == "Evergreen Brick Works":
            yield ("Evergreen Brick Works", "Event space rental", "events@evergreen.ca", "416-586-1414",
                   "https://www.evergreen.ca/about-us/contact-us/")


def _organizer(item):
    # Sponsors, funders and internal submission owners are not inquiry contacts.
    partners = item.get("partnerships")
    if not isinstance(partners, list):
        return ""
    for key in ("event_produced_by", "event_presented_by"):
        names = [re.sub(r"^by\s+", "", clean_text(p.get("text"), 100), flags=re.I)
                 for p in partners if isinstance(p, dict) and p.get("value") == key]
        if any(names):
            return " / ".join(dict.fromkeys(filter(None, names)))
    return ""


def _contacts(item, listing):
    contacts = []
    organizer = _organizer(item)
    for prefix, role in (("event", "Event inquiries"), ("ticket", "Tickets")):
        email = item.get(prefix + "_email")
        phone = item.get(prefix + "_telephone")
        extension = item.get(prefix + "_telephone_ext")
        if phone and extension:
            phone = f"{phone} ext {extension}"
        target = clean_text(item.get(prefix + "_website"), 1800).rstrip(".,")
        if re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s]*)?", target, re.I):
            target = "https://" + target
        url = web_url(target)
        if email or phone or url or (prefix == "event" and organizer):
            contacts.append({"name": organizer if prefix == "event" else "", "role": role,
                             "email": email, "phone": phone, "url": url or listing})
    for name, role, email, phone, url in _local_contacts(item):
        contacts.append({"name": name, "role": role, "email": email, "phone": phone, "url": url})
    contacts.sort(key=lambda row: not (row.get("phone") or row.get("email")))
    for key, host, label in (("facebook_url", "facebook.com", "Facebook"),
                             ("instagram_url", "instagram.com", "Instagram")):
        value = clean_text(item.get(key), 240).lstrip("@")
        if re.fullmatch(r"[A-Za-z0-9._]{2,60}", value) and value not in ("..", "N/A"):
            value = f"https://www.{host}/{value}/"
        if web_url(value) and re.match(r"https?://(?:www\.)?" + re.escape(host) + r"/[^/]+", value, re.I):
            contacts.append({"role": label, "url": value})
    return contacts


def festival_rows(source, window_start, window_end):
    """Use calendar occurrences, preserving continuous all-day and overnight spans."""
    seen = set()
    for item in _records(_chunks(source["url"])):
        if item.get("event_status") != "Approved" or not item.get("submission_id"):
            continue
        try:
            instant = datetime.fromisoformat(item["calendar_date"]).astimezone(TORONTO)
            if not window_start <= instant.date() < window_end:
                continue
            start, end, venue = _schedule(item, instant)
        except (ValueError, TypeError, KeyError):
            continue
        identifier = item["submission_id"]
        key = (identifier, start)
        if key in seen:
            continue
        seen.add(key)
        listing = source["pageUrl"] + "?event_id=" + identifier
        yield {
            "externalId": identifier, "title": item.get("event_name"),
            "url": listing, "start": start, "end": end, "venue": venue,
            "tags": (item.get("event_category") or []) + (item.get("event_theme") or []),
            "description": item.get("event_description") or item.get("short_description"),
            "price": {"Yes": "free", "No": "paid"}.get(item.get("free_event"), "unknown"),
            "accessibility": item.get("accessible_event") == "Yes",
            "contacts": _contacts(item, listing),
        }
