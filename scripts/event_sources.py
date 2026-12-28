"""Fetch public listings and normalize event facts for a Toronto date window."""

import gzip
import html
import ipaddress
from io import BytesIO
import json
import re
import socket
import time
from datetime import date, datetime, time as local_time, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import recurring_ical_events
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from icalendar import Calendar

TORONTO = ZoneInfo("America/Toronto")
MAX_BYTES = 12 * 1024 * 1024
MAX_ROWS = 12_000
TIMEOUT_SECONDS = 15
MAX_PAGES = 12
CAMPUS_PARTNERS = {"utsc-welcome", "waterloo-university", "gta-campus", "waterloo-colleges", "hamilton-campus", "guelph-campus"}
USER_AGENT = "AroundTheGTA-Events/1.0 (public events index)"
CANCELLED = {"canceled", "cancelled", "postponed", "eventcancelled", "eventpostponed"}
# THEMUSEUM mixes opening schedules with public programs in the same iCal.
# Match whole titles so shows such as "Noon Year" and after-hours programs stay.
MUSEUM_NOTICE = re.compile(
    r"(?:themuseum\s+)?(?:(?:is |will be )?closed(?: today| for .+)?"
    r"|(?:(?:winter|spring|march|summer|fall)(?: break)? |holiday |special |regular |extended |operating |opening )?hours"
    r"|(?:new year['’]?s? (?:day|eve)|christmas (?:day|eve)|boxing day|canada day)(?: hours)?)"
    r"[.!]?", re.I,
)
NON_EVENT_TITLE = re.compile(
    r"^(?:"
    r"(?:[\w' .’&-]{1,50} )?(?:libraries|library|branch|office|city hall|town hall|community centre)"
    r" (?:is |are |will be )?(?:closed|closure)\b"
    r"|closed (?:for|on|all day|today)\b"
    r"|(?:holiday|statutory holiday|christmas|new year['’]?s?) closures?\b"
    r"|closed\s*[-–—:]|.*\b(?:locations closed|closed for the holiday)\b"
    r"|.*\((?:closed|cancelled|canceled|postponed)\)\s*$"
    r"|\*+(?:cancelled|canceled|postponed)\*+"
    r"|no (?:events|programs) (?:scheduled|today)\b"
    r"|(?:cancelled|canceled|postponed)\s*[:–—-]"
    r"|\[(?:cancelled|canceled|postponed)\]"
    r")",
    re.IGNORECASE,
)


class SourceError(Exception):
    """The publisher's listing could not be retrieved or interpreted."""


def web_url(value, base=""):
    """Resolve a public-facing link without accepting credentials or non-web schemes."""
    if not isinstance(value, str):
        return None
    try:
        url = urljoin(base, value.strip())
        parts = urlsplit(url)
        if (
            parts.scheme not in {"https", "http"}
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.port not in {None, 80, 443}
            or any(char.isspace() for char in url)
            or "\\" in url
            or any(ord(char) < 32 or ord(char) == 127 for char in value.strip())
        ):
            return None
        address = parts.hostname
        try:
            return url if ipaddress.ip_address(address).is_global else None
        except ValueError:
            return url if "." in address and not address.endswith((".local", ".localhost", ".internal")) else None
    except ValueError:
        return None


def _approved_request(url, allowed_hosts=None):
    url = web_url(url)
    if not url:
        raise SourceError("Unsupported source URL")
    parts = urlsplit(url)
    if allowed_hosts is not None and (
        parts.scheme != "https" or parts.hostname not in allowed_hosts or parts.port not in {None, 443}
    ):
        raise SourceError("Publisher host is outside the source allowlist")
    try:
        addresses = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
        if not addresses or any(not ipaddress.ip_address(info[4][0]).is_global for info in addresses):
            raise SourceError("Source resolved outside the public internet")
    except OSError as exc:
        raise SourceError("Publisher hostname could not be resolved") from exc
    return url


class _PublicRedirects(HTTPRedirectHandler):
    max_redirections = 4
    max_repeats = 1

    def __init__(self, allowed_hosts=None):
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = _approved_request(newurl, self.allowed_hosts)
        if req.type == "https" and urlsplit(newurl).scheme != "https":
            raise SourceError("Publisher redirected HTTPS to HTTP")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _load(url, json_data=None, *, allowed_hosts=None):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/xml, text/calendar, text/html, */*;q=0.5",
        "Accept-Encoding": "identity",
    }
    payload = None
    if json_data is not None:
        payload = json.dumps(json_data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(
        _approved_request(url, allowed_hosts),
        data=payload,
        headers=headers,
    )
    opener = build_opener(ProxyHandler({}), _PublicRedirects(allowed_hosts))
    attempts = 1 if payload is not None else 2
    for attempt in range(attempts):
        try:
            return _read_response(opener, request)
        except HTTPError as exc:
            exc.close()
            retry_after = exc.headers is not None and exc.headers.get("Retry-After")
            if attempt + 1 == attempts or exc.code not in {502, 503, 504} or retry_after:
                raise SourceError(f"Publisher returned HTTP {exc.code}") from exc
        except (OSError, URLError) as exc:
            if attempt + 1 == attempts:
                raise SourceError(f"Publisher request failed ({type(getattr(exc, 'reason', exc)).__name__})") from exc
        time.sleep(1)


def _read_response(opener, request):
    timeout = 45 if urlsplit(request.full_url).hostname == "tccsa.on.ca" else TIMEOUT_SECONDS
    deadline = time.monotonic() + timeout
    with opener.open(request, timeout=timeout) as response:
        body = bytearray()
        while chunk := response.read1(128 * 1024):
            body.extend(chunk)
            if len(body) > MAX_BYTES:
                raise SourceError("Publisher response exceeded the size limit")
            if time.monotonic() > deadline:
                raise SourceError("Publisher response exceeded the download time limit")
        result = bytes(body)
        if result.startswith(b"\x1f\x8b"):
            try:
                with gzip.GzipFile(fileobj=BytesIO(result)) as compressed:
                    result = compressed.read(MAX_BYTES + 1)
            except (OSError, EOFError) as exc:
                raise SourceError("Publisher returned an unreadable compressed response") from exc
            if len(result) > MAX_BYTES:
                raise SourceError("Decompressed publisher response exceeded the size limit")
        return result, response.geturl()


class _Text(HTMLParser):
    _separators = {"br", "li", "ol", "ul", "p", "div", "section", "h1", "h2", "h3", "h4"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in self._separators:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1
        if tag in self._separators:
            self.parts.append(" ")


def clean_text(value, limit):
    if not isinstance(value, str):
        return ""
    value = html.unescape(value[:16_384])
    if re.search(r"</?[A-Za-z][^>]*>", value):
        reader = _Text()
        reader.feed(value)
        value = "".join(reader.parts)
    value = re.sub(r"[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]", " ", value)
    return " ".join(value.split())[:limit]


def _date_value(value, timezone=TORONTO):
    if isinstance(value, str):
        value = value.strip()
        try:
            if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
                return date.fromisoformat(value)
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            for pattern in ("%B %d, %Y", "%b %d, %Y"):
                try:
                    return datetime.strptime(value, pattern).date()
                except ValueError:
                    continue
            try:
                value = parsedate_to_datetime(value)
            except (ValueError, TypeError):
                return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone) if value.tzinfo is None else value.astimezone(TORONTO)
    return value if isinstance(value, date) else None


def _local_instant(value):
    return value.astimezone(TORONTO) if isinstance(value, datetime) else datetime.combine(value, local_time.min, TORONTO)


def _truth(value):
    return value is True or (isinstance(value, str) and value.strip().lower() in {"true", "yes", "1"})


def _false(value):
    return value is False or (isinstance(value, str) and value.strip().lower() in {"false", "no", "0"})


def _cancelled(value):
    if not isinstance(value, str):
        return False
    return value.strip().lower().rstrip("/").rsplit("/", 1)[-1] in CANCELLED


def _price(value):
    if not isinstance(value, (str, float, int)) or isinstance(value, bool):
        return "unknown"
    value = clean_text(str(value), 160).lower()
    if re.fullmatch(r"(admission:? )?(free( admission| to attend| event)?|no (fee|charge|cost))", value):
        return "free"
    if re.search(r"(included (in|with) (paid )?admission|regular (museum )?admission applies)", value):
        return "paid"
    amounts = re.findall(r"[0-9]+(?:\.[0-9]{1,2})?", value.replace(",", ""))
    if amounts and re.fullmatch(r"[cadusd\$\d.,\s–—-]+", value):
        return "paid" if any(float(amount) > 0 for amount in amounts) else "free"
    return "unknown"


def _event_link(raw, source, base):
    target = raw.get("url")
    if isinstance(target, str):
        target = web_url(html.unescape(target), base)
        if target:
            return target
    if source.get("eventUrlTemplate") and raw.get("externalId"):
        safe_id = re.fullmatch(r"[A-Za-z0-9_-]+", str(raw["externalId"]))
        if safe_id:
            target = source["eventUrlTemplate"]
            for token in ("{id}", "{EventID}", "{uid}"):
                target = target.replace(token, safe_id[0])
            target = web_url(target)
            if target:
                return target
    return web_url(source.get("pageUrl") or source.get("site")) or web_url(base)


def _normalize(raw, source, base, window_start, window_end):
    if _cancelled(raw.get("status")):
        return None
    start = _date_value(raw.get("start"))
    end = _date_value(raw.get("end"))
    title = clean_text(raw.get("title"), 180)
    labelled_cancelled = title.startswith(("CANCELLED ", "CANCELED ", "POSTPONED "))
    if not title or start is None or labelled_cancelled or NON_EVENT_TITLE.search(title):
        return None
    if source.get("id") == "kitchener-themuseum" and MUSEUM_NOTICE.fullmatch(title):
        return None
    if ("library" in source.get("name", "").lower()
            and re.fullmatch(r"new year['’]?s? day|christmas day|boxing day", title, re.I)):
        return None
    all_day = not isinstance(start, datetime)
    if end is not None and isinstance(end, datetime) == all_day:
        end = None
    start_time = _local_instant(start)
    end_time = _local_instant(end) if end is not None else start_time
    if end_time <= start_time:
        end = None
        end_time = start_time + (timedelta(days=1) if all_day else timedelta(seconds=1))
    if start_time >= _local_instant(window_end) or end_time <= _local_instant(window_start):
        return None
    link = _event_link(raw, source, base)
    if not link:
        return None
    raw_tags = raw.get("tags", [])
    tags = list(dict.fromkeys(tag for value in raw_tags if (tag := clean_text(value, 80))))[:14]
    category = clean_text(raw.get("category"), 80) or clean_text(source.get("category"), 80)
    if not category and tags:
        category = tags[0]
    raw_price = raw.get("price", "unknown")
    price = raw_price if raw_price in {"free", "paid"} else source.get("defaultPrice", "unknown")
    price = price if price in {"free", "paid"} else "unknown"
    description = clean_text(raw.get("description"), 1_200)
    event = {
        "title": title,
        "start": start.isoformat(),
        "end": end.isoformat() if end is not None else None,
        "allDay": all_day,
        "venue": clean_text(raw.get("venue"), 160)
        or ("Online" if raw.get("online") is True else clean_text(source.get("venue"), 160)),
        "url": link,
        "category": category,
        "tags": tags,
        "price": price,
        "description": description[:320] if source.get("descriptionAllowed") is True else "",
        "classificationText": description,
    }
    if isinstance(raw.get("attendance"), dict):
        event["attendance"] = raw["attendance"]
    for key in ("externalId", "municipality"):
        value = clean_text(str(raw[key]), 240) if raw.get(key) else ""
        if value:
            event[key] = value
    if raw.get("discoveryPlatform") in {"Bluesky", "Meetup", "Facebook", "Eventbrite", "Luma"} and (post_link := web_url(raw.get("discoveryUrl"))):
        event["discoveryPlatform"] = raw["discoveryPlatform"]
        event["discoveryUrl"] = post_link
    for key in ("online", "seasonal", "accessibility"):
        if isinstance(raw.get(key), bool):
            event[key] = raw[key]
    if isinstance(raw.get("accessibility"), list):
        event["accessibility"] = [cleaned for value in raw["accessibility"] if (cleaned := clean_text(value, 80))][:14]
    if source.get("kind") in {"waterloo-university", "waterloo-colleges", "gta-campus", "hamilton-campus", "london-campus"}:
        for key in ("audiences", "interests"):
            if isinstance(raw.get(key), list):
                event[key] = raw[key]
    if source.get("kind") in CAMPUS_PARTNERS and isinstance(raw.get("opportunity"), dict):
        event["opportunity"] = raw["opportunity"]
    if isinstance(raw.get("contacts"), list):
        event["contacts"] = raw["contacts"][:8]
    return event


# Only consume structured public inquiry fields. Calendar attendees, private
# events, technical invitation senders and arbitrary text are not contacts.
_CONTACT_EMAIL = re.compile(
    r"[a-z0-9_+.'-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24}", re.I | re.ASCII,
)
_CONTACT_PHONE = re.compile(
    r"(?:\+?1[ .-]?)?(?:\([2-9]\d{2}\)|[2-9]\d{2})[ .-]?[2-9]\d{2}[ .-]?\d{4}"
    r"(?:\s*(?:x|ext\.?|#)\s*\d{1,7})?", re.I | re.ASCII,
)


def _inquiry_email(value):
    if not isinstance(value, str) or re.search(r"[\r\n]", value):
        return ""
    address = re.sub(r"^mailto:", "", html.unescape(value).strip(), flags=re.I)
    if len(address) > 200 or not _CONTACT_EMAIL.fullmatch(address):
        return ""
    local, domain = address.casefold().split("@")
    if (re.fullmatch(r"(?:do[._-]?not|no)[._-]?reply.*|calendar[._-]?invite.*|mailer-daemon|bounce.*", local)
            or local.startswith(".") or local.endswith(".") or ".." in local
            or domain.endswith(".calendar.google.com") or domain in {"example.invalid", "calendar.google.com"}):
        return ""
    return address


def _inquiry_phone(value):
    text = re.sub("^tel:", "", clean_text(value, 160), flags=re.I)
    text = re.sub(r"\bextension\b", "ext.", text, flags=re.I)
    text = re.sub(r"(?:;ext=|\s\*)(\d{1,7})$", r" ext. \1", text, flags=re.I)
    if not _CONTACT_PHONE.fullmatch(text):
        return ""
    if len(text) == 10 and text.isdecimal():
        return f"{text[:3]}-{text[3:6]}-{text[6:]}"
    return text


def _ical_contacts(component, source, link):
    if str(component.get("CLASS", "PUBLIC")).upper() != "PUBLIC":
        return []
    contacts = []
    for value in _taxons(component.get("CONTACT"))[:4]:
        # Public library calendars use CONTACT:Name\, Email\, Phone.
        parts = re.split(r"\s*[,;]\s*", clean_text(value, 512))
        email = next((email for part in parts if (email := _inquiry_email(part))), "")
        phone = next((phone for part in parts if (phone := _inquiry_phone(part))), "")
        if email or phone:
            name = parts[0] if re.fullmatch(r"[^@:\d<>]{2,100}", parts[0]) else source.get("name")
            contacts.append(dict(name=name, role="Program inquiries", email=email, phone=phone))
    for value in _taxons(component.get("ORGANIZER"))[:4]:
        name = clean_text(getattr(value, "params", {}).get("CN"), 100)
        # Calendar addresses duplicated as CN can be technical IDs or invites.
        if not name or "@" in name or name.casefold() == "luma event":
            continue
        if (email := _inquiry_email(value)):
            if not any(item["email"].casefold() == email.casefold() for item in contacts):
                contacts.append(dict(name=name, role="Event organizer", email=email))
        elif source.get("icalLinkStyle") == "luma" and web_url(link):
            contacts.append(dict(name=name, role="Host via Luma", url=link))
    return contacts


def _tribe_contacts(item, venue, base):
    contacts = []
    for entry, field, role in [
        *((o, "organizer", "Event organizer") for o in _taxons(item.get("organizer"))[:6]),
        (venue, "venue", "Venue inquiries"),
    ]:
        if not isinstance(entry, dict) or not (name := clean_text(entry.get(field), 100)):
            continue
        email = _inquiry_email(entry.get("email"))
        phone = _inquiry_phone(entry.get("phone"))
        url = web_url(entry.get("url"), base) or web_url(entry.get("website"))
        if email or phone or (field == "organizer" and url):
            contacts.append(dict(name=name, role=role, email=email, phone=phone, url=url))
    return sorted(contacts, key=lambda row: not (row["phone"] or row["email"]))


def _library_count(registered, capacity):
    # Libraries may publish zero registrations for externally ticketed events.
    # In that case a stated capacity is the only reliable figure in this feed.
    for value, kind in ((registered, "registered"), (capacity, "capacity")):
        if re.fullmatch(r"[1-9][0-9]{0,6}", str(value)):
            return {"kind": kind, "count": int(value)}
    return None


_COMMUNICO_CALENDARS = {
    "ajaxlibrary.libnet.info", "attend.bpl.on.ca", "attend.opl.on.ca",
    "bramlib.libnet.info", "caledon.libnet.info",
}


def _communico_attendance(source, window_start, window_end):
    """The libraries' public list view supplies registration totals omitted from iCal."""
    host = urlsplit(source.get("url") or "").hostname
    if host not in _COMMUNICO_CALENDARS:
        return {}
    options = {"private": False, "date": window_start.isoformat(),
               "days": max(0, min((window_end - window_start).days - 1, 89))}
    query = urlencode({"event_type": "0", "req": json.dumps(options, separators=(",", ":"))})
    try:
        body, _ = _load(f"https://{host}/eeventcaldata?{query}", allowed_hosts={host})
        events = json.loads(body)
    except (SourceError, ValueError, RecursionError):
        return {}
    if not isinstance(events, list) or len(events) > MAX_ROWS:
        return {}
    counts = {}
    for event in events:
        if (not isinstance(event, dict) or str(event.get("private_event")) != "0"
                or event.get("event_type") != "INPERSON" or event.get("changed") not in (None, "0", 0)):
            continue
        identifier = str(event.get("id"))
        start = _date_value(event.get("event_start"))
        count = _library_count(event.get("total_registrants"), event.get("max_attendee"))
        if identifier.isdigit() and isinstance(start, datetime) and count:
            counts[identifier, start] = count
    return counts


def _ical_rows(body, source, window_start, window_end):
    calendar = Calendar.from_ical(body)
    participants = calendar.walk("VEVENT")
    if len(participants) > MAX_ROWS:
        raise SourceError("Calendar contains too many entries")
    for component in participants:
        rule = component.get("RRULE")
        if rule is not None and (
            not hasattr(rule, "get")
            or any(value in {"SECONDLY", "MINUTELY", "HOURLY"} for value in rule.get("FREQ", []))
        ):
            calendar.subcomponents.remove(component)
            continue
        if source.get("id", "").startswith("seneca-ssf-"):
            start, end = (component.decoded(key, None) for key in ("DTSTART", "DTEND"))
            # Do not let recurrence expansion swap a bad end time into the start.
            if (isinstance(start, datetime) and isinstance(end, datetime)
                    and start.date() == end.date() and end.time() < start.time()):
                component.pop("DTEND")
        if source.get("treatIcalTimesAsLocal") is True:
            start = component.decoded("DTSTART", None)
            end = component.decoded("DTEND", None)
            date_only = source.get("midnightIcalDatesAreAllDay") is True and all(
                isinstance(value, datetime) and value.time() == local_time.min for value in (start, end)
            )
            for key in ("DTSTART", "DTEND", "RECURRENCE-ID"):
                value = component.decoded(key, None)
                if not isinstance(value, datetime):
                    continue
                if date_only:
                    adjusted = value.date() + (timedelta(days=1) if key == "DTEND" else timedelta())
                else:
                    adjusted = value.replace(tzinfo=TORONTO)
                component.pop(key)
                component.add(key, adjusted)
    events = recurring_ical_events.of(calendar, skip_bad_series=True).between(
        _local_instant(window_start), _local_instant(window_end)
    )
    counts = _communico_attendance(source, window_start, window_end)
    for component in events:
        categories = component.get("CATEGORIES")
        categories = categories if isinstance(categories, list) else [categories]
        tags = [str(value) for category in categories if category for value in category.cats]
        link = component.get("URL")
        venue = component.get("LOCATION")
        municipality = ""
        description = component.get("DESCRIPTION") or component.get("X-ALT-DESC")
        if source.get("icalLinkStyle") == "luma":
            match = re.search(
                r"^Get up-to-date information at:\s*(https://luma\.com/[A-Za-z0-9_-]+)\s*$",
                str(description or ""), re.MULTILINE,
            )
            link = match[1] if match else link
            if not link:
                continue
            if isinstance(venue, str):
                # An event URL in LOCATION indicates a venue revealed at registration.
                if web_url(venue):
                    venue = ""
                else:
                    city = re.search(r",\s*([^,]+),\s*(?:ON|Ontario)\b", venue, re.IGNORECASE)
                    municipality = city[1].strip() if city else ""
        start = component.decoded("DTSTART", None)
        attendance = counts.get((str(component.get("UID")), _date_value(start))) if counts else None
        yield {
            **({"attendance": attendance} if attendance else {}),
            "externalId": component.get("UID"),
            "title": component.get("SUMMARY"),
            "start": start,
            "end": component.decoded("DTEND", None),
            "status": component.get("STATUS"),
            "venue": venue,
            "municipality": municipality,
            "description": description,
            "url": link,
            "tags": tags,
            "price": _price(component.get("X-COST")),
            "contacts": _ical_contacts(component, source, link),
        }


def _local_tag(tag):
    return re.sub(r"[\W_]", "", tag.rsplit("}", 1)[-1]).lower()


def _find(parent, *names):
    return next((child for child in parent if _local_tag(child.tag) in names), None) if parent is not None else None


def _xml_text(parent, *names):
    item = _find(parent, *names)
    return "".join(item.itertext()).strip() if item is not None else ""


def _xml_href(parent):
    link = _find(parent, "link", "url", "eventurl")
    return (link.get("href") or (link.text or "").strip()) if link is not None else ""


def _xml_schedule(item, start_names, end_names):
    start = _xml_text(item, *start_names) or _xml_text(item, "startdatelocal")
    end = _xml_text(item, *end_names) or _xml_text(item, "enddatelocal")
    day = _xml_text(item, "date")
    if re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        if re.fullmatch(r"\d\d?:\d\d(?::\d\d)?", start):
            start = day + "T" + start.zfill(8 if start.count(":") == 2 else 5)
        if re.fullmatch(r"\d\d?:\d\d(?::\d\d)?", end):
            end = day + "T" + end.zfill(8 if end.count(":") == 2 else 5)
        start = start or day
    return start, end


def _rss_contacts(item, publisher):
    # BiblioCommons embeds a program contact on the item. The channel owner
    # and metadata author can be different from the event organizer.
    for node in item:
        if _local_tag(node.tag) != "contact":
            continue
        email = _inquiry_email(_xml_text(node, "email"))
        phone = _inquiry_phone(_xml_text(node, "phone", "telephone"))
        if email or phone:
            name = clean_text(_xml_text(node, "name"), 100) or publisher
            yield dict(name=name, role="Program inquiries", email=email, phone=phone)


def _library_attendance(item):
    """Use only aggregate BiblioCommons event fields, never branch numbers or attendee identities."""
    info = _find(item, "registrationinfo")
    if info is None:
        return None
    return _library_count(_xml_text(info, "numberregistered"), _xml_text(info, "capacity"))


def _rss_rows(body, publisher=""):
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        # Some LibCal feeds leave raw ampersands in image URLs.
        without_images = re.sub(
            rb"<libcal:feat_image\b[^>]*>[^<]*</libcal:feat_image>", b"", body
        )
        if without_images == body:
            raise
        root = ElementTree.fromstring(without_images)
    if _local_tag(root.tag) not in {"rss", "rdf", "feed", "events", "calendar", "response"}:
        raise SourceError("Publisher response is not a recognized event feed")
    for item in root.iter():
        if _local_tag(item.tag) not in {"item", "entry", "event"}:
            continue
        if _truth(_xml_text(item, "cancelled", "iscancelled", "iscanceled")):
            continue
        location = _find(item, "location", "venue")
        tags = [
            "".join(child.itertext()).strip()
            for child in item
            if _local_tag(child.tag) in {"category", "eventtype"}
            and child.get("domain", "Type") not in {"Audience", "Language"}
        ]
        start_names = ("startdate", "startdatetime", "starttime", "dtstart", "eventstartdate", "start")
        end_names = ("enddate", "enddatetime", "endtime", "dtend", "eventenddate", "end")
        start, end = _xml_schedule(item, start_names, end_names)
        venue = _xml_text(location, "name", "venue", "title") if location is not None else ""
        if not venue and location is not None:
            venue = (location.text or "").strip()
        venue = _xml_text(item, "campus") or venue
        attendance = _library_attendance(item)
        yield {
            **({"attendance": attendance} if attendance else {}),
            "title": _xml_text(item, "title", "summary", "name", "eventname"),
            "start": start,
            "end": end,
            "venue": venue,
            "municipality": _xml_text(location, "city", "addresslocality"),
            "url": _xml_href(item),
            "externalId": _xml_text(item, "guid", "id", "eventid"),
            "contacts": list(_rss_contacts(item, publisher))[:8],
            "description": _xml_text(item, "description", "summary", "content"),
            "online": _truth(_xml_text(item, "isvirtual", "isonline")),
            "status": _xml_text(item, "status", "eventstatus"),
            "price": _price(_xml_text(item, "cost", "price", "fee")),
            "tags": tags,
        }


def _with_query(url, values):
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update(values)
    return urlunsplit(parts._replace(query=urlencode(query)))


def _tribe_rows(source, window_start, window_end, load=None):
    base = source["url"]
    for page in range(1, MAX_PAGES + 1):
        request_url = _with_query(
            base, {
                "start_date": window_start.isoformat(),
                "end_date": window_end.isoformat(),
                "per_page": 50,
                "page": page,
            },
        )
        body, resolved = (load or _load)(request_url)
        data = json.loads(body)
        if not isinstance(data, dict) or not isinstance(data.get("events"), list):
            raise SourceError("Publisher returned an unexpected events API response")
        for item in data["events"]:
            if not isinstance(item, dict):
                continue
            venue = item.get("venue")
            venue = venue if isinstance(venue, dict) else {}
            venue_city = venue.get("city")
            province = str(venue.get("province") or venue.get("stateprovince") or "").strip().lower()
            country = str(venue.get("country") or "").strip().lower()
            if (province and province not in {"on", "ontario"}) or (country and country not in {"canada", "ca"}):
                continue
            start = _date_value(item.get("start_date"))
            end = _date_value(item.get("end_date"))
            if _truth(item.get("all_day")):
                start = start.date() if isinstance(start, datetime) else start
                # Tribe uses inclusive local dates for all-day events.
                end = (end.date() if isinstance(end, datetime) else end) + timedelta(days=1) if end else None
            else:
                try:
                    event_tz = ZoneInfo(item.get("timezone") or "America/Toronto")
                except (ValueError, ZoneInfoNotFoundError, TypeError):
                    event_tz = TORONTO
                utc = ZoneInfo("UTC")
                start = _date_value(item.get("utc_start_date"), utc) or _date_value(item.get("start_date"), event_tz)
                end = _date_value(item.get("utc_end_date"), utc) or _date_value(item.get("end_date"), event_tz)
            cost = item.get("cost")
            details = item.get("cost_details")
            price = _price(cost)
            if price == "unknown" and isinstance(details, dict) and isinstance(details.get("values"), list):
                prices = {_price(amount) for amount in details["values"]}
                if "free" in prices:
                    price = "free"
                elif prices == {"paid"}:
                    price = "paid"
            categories = item.get("categories") or []
            yield {
                "externalId": item.get("id"),
                "title": item.get("title"),
                "start": start,
                "end": end,
                "url": web_url(item.get("url"), resolved),
                "venue": venue.get("venue"),
                "contacts": _tribe_contacts(item, venue, resolved),
                "municipality": venue_city,
                "description": item.get("description"),
                "price": price,
                "status": item.get("event_status"),
                "online": _truth(item.get("virtual")) or _truth(item.get("virtual_event")),
                "_categoryIds": [str(category.get("id")) for category in categories if isinstance(category, dict)],
                "tags": [category.get("name") for category in categories if isinstance(category, dict)],
            }
        total_pages = data.get("total_pages")
        if isinstance(total_pages, int) and page >= total_pages:
            break
        if not data.get("next_rest_url") or not data["events"]:
            break


def _tpl_attendance():
    """Enrich the City catalogue with one public feed, limited to its matching sessions."""
    counts = {}
    try:
        body, _ = _load("https://tpl.bibliocommons.com/events/rss/all",
                        allowed_hosts={"tpl.bibliocommons.com"})
        for row in _rss_rows(body):
            if not row.get("attendance"):
                continue
            match = re.fullmatch(r"https://tpl\.bibliocommons\.com/(?:v2/)?events/([0-9a-f]{24})", row["url"])
            start = _date_value(row["start"])
            if match and isinstance(start, datetime):
                counts[match[1], start] = row["attendance"]
    except (SourceError, DefusedXmlException, ElementTree.ParseError, ValueError, LookupError):
        # Registration counts are optional. The primary calendar remains usable.
        return {}
    return counts


def _tpl_rows(body, counts=None):
    data = json.loads(body)
    if not isinstance(data, list):
        raise SourceError("Publisher returned an unexpected library events response")
    for item in data:
        if not isinstance(item, dict):
            continue
        tags = [tag.strip() for tag in str(item.get("EventTypes") or "").split(",")]
        venue = item.get("LocationName")
        # The catalog also emits closed branch aliases under the same event ID.
        if isinstance(venue, str) and venue.strip().casefold().endswith(" - closed"):
            continue
        start = item.get("StartTime") or item.get("StartDateLocal")
        attendance = counts.get((str(item.get("EventID")), _date_value(start))) if counts else None
        yield {
            **({"attendance": attendance} if attendance else {}),
            "externalId": item.get("EventID"),
            "title": item.get("Title"),
            "start": start,
            "end": item.get("EndTime"),
            "venue": venue,
            "url": item.get("EventURL"),
            "status": item.get("Status"),
            "tags": tags,
            "online": isinstance(venue, str) and venue.lower() == "online",
        }


class _StructuredPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.links = []
        self._block = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and (attrs.get("type") or "").split(";", 1)[0].lower().strip() == "application/ld+json":
            self._block = []
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "script" and self._block is not None:
            self.blocks.append("".join(self._block))
            self._block = None

    def handle_data(self, data):
        if self._block is not None:
            self._block.append(data)


def _taxons(values):
    return values if isinstance(values, list) else [values] if values is not None else []


def _schema_price(node):
    if _truth(node.get("isAccessibleForFree")):
        return "free"
    if _false(node.get("isAccessibleForFree")):
        return "paid"
    offers = [offer for offer in _taxons(node.get("offers")) if isinstance(offer, dict)]
    prices = {_price(offer.get("lowPrice", offer.get("price"))) for offer in offers}
    if "free" in prices:
        return "free"
    return "paid" if prices == {"paid"} else "unknown"


def _schema_contacts(node, page_url):
    contacts = []
    for organizer in _taxons(node.get("organizer")):
        if not isinstance(organizer, dict):
            continue
        types = _taxons(organizer.get("@type"))
        if not any(isinstance(value, str) and value.endswith(("Organization", "Business", "Association")) for value in types):
            continue
        for entry in [organizer, *_taxons(organizer.get("contactPoint"))]:
            if not isinstance(entry, dict):
                continue
            email = _inquiry_email(entry.get("email"))
            phone = _inquiry_phone(entry.get("telephone"))
            url = web_url(entry.get("url") or organizer.get("url"), page_url) or page_url
            if email or phone:
                contacts.append({"name": organizer.get("name"), "role": entry.get("contactType") or "Organizer",
                                 "email": email, "phone": phone, "url": url})
    return contacts[:8]


def _schema_capacity(node):
    """Only event-level, in-person limits are relevant for outreach."""
    mode = str(node.get("eventAttendanceMode", "")).rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    virtual = any(isinstance(place, dict) and "VirtualLocation" in _taxons(place.get("@type"))
                  for place in _taxons(node.get("location")))
    if mode == "OnlineEventAttendanceMode":
        return
    value = node.get("maximumPhysicalAttendeeCapacity")
    if value is None and mode in {"", "OfflineEventAttendanceMode"} and not virtual:
        value = node.get("maximumAttendeeCapacity")
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,6}", value.strip()):
        value = int(value)
    if type(value) is int and 0 < value < 10_000_000:
        return {"kind": "capacity", "count": value}


def _schema_events(node, page_url):
    if isinstance(node, list):
        for child in node:
            yield from _schema_events(child, page_url)
    elif isinstance(node, dict):
        types = [name.rsplit("/", 1)[-1].rsplit(":", 1)[-1] for name in _taxons(node.get("@type")) if isinstance(name, str)]
        if any(name.endswith("Event") for name in types) and node.get("startDate"):
            locations = [place for place in _taxons(node.get("location")) if isinstance(place, (str, dict))]
            place = locations[0] if locations else {}
            venue_name = place.get("name") if isinstance(place, dict) else place
            address = place.get("address") if isinstance(place, dict) else None
            municipality = address.get("addressLocality") if isinstance(address, dict) else ""
            province = address.get("addressRegion") if isinstance(address, dict) else ""
            if isinstance(province, str) and province.strip().lower() not in {"", "on", "ontario"}:
                return
            online = (isinstance(place, dict) and "VirtualLocation" in _taxons(place.get("@type"))) or (
                str(node.get("eventAttendanceMode", "")).rsplit("/", 1)[-1] == "OnlineEventAttendanceMode"
            )
            accessibility = [value for value in _taxons(node.get("accessibilityFeature")) if isinstance(value, str)]
            tags = [name.removesuffix("Event") for name in types if name not in {"Event", "SocialEvent"}]
            end = _date_value(node.get("endDate"))
            start = _date_value(node.get("startDate"))
            if isinstance(start, date) and not isinstance(start, datetime) and isinstance(end, date) and not isinstance(end, datetime):
                end += timedelta(days=1)
            keywords = node.get("keywords")
            keywords = keywords.split(",") if isinstance(keywords, str) else _taxons(keywords)
            event_url = web_url(node.get("url") or node.get("@id"), page_url)
            if not event_url:
                event_url = next(
                    (target for offer in _taxons(node.get("offers")) if isinstance(offer, dict)
                     if (target := web_url(offer.get("url"), page_url))),
                    page_url,
                )
            row = {
                "title": node.get("name"),
                "start": start,
                "end": end,
                "url": event_url,
                "status": node.get("eventStatus"),
                "externalId": node.get("identifier") if isinstance(node.get("identifier"), str) else "",
                "venue": venue_name,
                "municipality": municipality,
                "description": node.get("description"),
                "price": _schema_price(node),
                "online": online,
                "tags": tags + keywords,
                "accessibility": accessibility,
                "contacts": _schema_contacts(node, page_url),
            }
            if not online and (capacity := _schema_capacity(node)):
                row["attendance"] = capacity
            yield row
        for key in ("@graph", "itemListElement", "item", "subEvent", "event", "mainEntity"):
            if key in node:
                yield from _schema_events(node[key], page_url)


def _jsonld_parse(body, page_url):
    reader = _StructuredPage()
    reader.feed(body.decode("utf-8", errors="replace"))
    rows = []
    for block in reader.blocks:
        try:
            node = json.loads(block)
        except json.JSONDecodeError:
            continue
        rows.extend(_schema_events(node, page_url))
    if rows and urlsplit(page_url).hostname == "luma.com":
        from social_sources import attach_luma_rsvps
        attach_luma_rsvps(rows, page_url, body)
    return rows, reader.links


def _jsonld_rows(source):
    body, page_url = _load(source["url"])
    rows, candidates = _jsonld_parse(body, page_url)
    yield from rows
    empty_marker = source.get("emptyMarker")
    page_text = body.decode("utf-8", errors="ignore") if isinstance(body, (bytes, bytearray)) else str(body)
    event_path = source.get("eventPath")
    if not event_path:
        if not rows:
            if empty_marker and empty_marker in page_text:
                return
            raise SourceError("Publisher page has no recognized structured event records")
        return
    pattern = re.compile(event_path)
    page_parts = urlsplit(page_url)
    known_links = {row["url"] for row in rows}
    known_links.add(page_url)
    detail_limit = min(int(source.get("maxDetails", 12)), 20)
    attempts = 0
    for candidate in candidates:
        target = web_url(candidate, page_url)
        parts = urlsplit(target) if target else None
        if not parts or parts.netloc != page_parts.netloc or not pattern.search(parts.path):
            continue
        target = urlunsplit(parts._replace(fragment=""))
        if target in known_links:
            continue
        if attempts >= detail_limit:
            break
        known_links.add(target)
        attempts += 1
        try:
            detail_body, detail_url = _load(target)
            detail_rows, _ = _jsonld_parse(detail_body, detail_url)
        except SourceError:
            continue
        rows.extend(detail_rows)
        yield from detail_rows
    if not rows:
        if empty_marker and empty_marker in page_text:
            return
        raise SourceError("Publisher page has no recognized structured event records")


def fetch_source(source, window_start, window_end):
    """Fetch a configured source for a half-open Toronto window of date objects."""
    kind = source["kind"]
    base = source["url"]
    if source.get("_regional"):
        from regional_calendar import regional_rows
        rows = regional_rows(source, window_start, window_end, _load)
    elif kind in {"tribe", "tribe-json"}:
        rows = _tribe_rows(source, window_start, window_end)
    elif kind == "london-events":
        from london_source import london_rows
        rows = london_rows(source, _load)
    elif kind == "hamilton-public":
        from hamilton_public import public_rows
        rows = public_rows(source, window_start, window_end, _load)
    elif kind == "innisfil-community":
        from simcoe_source import innisfil_rows
        rows = innisfil_rows(source, _load)
    elif kind == "ottawa-festivals":
        from ottawa_source import ottawa_rows
        rows = ottawa_rows(source, _load)
    elif kind == "lakes-calendar":
        from lakes_source import lakes_rows
        rows = lakes_rows(source, _load)
    elif kind == "barrie-community":
        from simcoe_source import barrie_rows
        rows = barrie_rows(source, window_start, window_end, _load)
    elif kind == "london-campus":
        from london_campus import london_rows
        rows = london_rows(source, window_start, window_end, _load)
    elif kind == "jsonld":
        rows = _jsonld_rows(source)
    elif kind == "guelph-campus":
        from guelph_campus import guelph_rows
        rows = guelph_rows(source, window_start, window_end, _load)
    elif kind in {"terra-cotta-mygta", "halton-monthly"}:
        from conservation_backup import conservation_rows
        rows = conservation_rows(source, window_start, window_end, _load)
    elif kind == "halton-calendar":
        from halton_calendar import halton_rows
        rows = halton_rows(source, window_start, window_end, _load)
    elif kind == "waterloo-university":
        from waterloo_uni import waterloo_rows
        rows = waterloo_rows(source, window_start, window_end, _load)
    elif kind == "waterloo-colleges":
        from waterloo_colleges import waterloo_college_rows
        rows = waterloo_college_rows(source, window_start, window_end, _load)
    elif kind == "gta-campus":
        from gta_campuses import gta_rows
        rows = gta_rows(source, window_start, window_end, _load)
    elif kind == "hamilton-campus":
        from hamilton_campus import hamilton_rows
        rows = hamilton_rows(source, window_start, window_end, _load)
    elif kind == "tccsa":
        from tccsa_feed import tccsa_rows
        rows = tccsa_rows(source, window_start, window_end, _tribe_rows)
    elif kind == "utsc-welcome":
        from utsc_source import utsc_rows
        rows = utsc_rows(source, _load)
    elif kind == "ocad":
        from campus_ocad import ocad_rows
        rows = ocad_rows(source, _load)
    elif kind == "york-campus":
        from campus_york import york_rows
        rows = york_rows(source, _load)
    elif kind == "sheridan-ssu":
        from campus_sheridan import sheridan_rows
        rows = sheridan_rows(source, _load)
    elif kind == "campus-durham":
        from campus_durham import durham_rows
        rows = durham_rows(source, window_start, window_end, _load)
    elif kind == "tmu":
        from campus_tmu import tmu_rows
        rows = tmu_rows(source, window_start, window_end, _load)
    elif kind == "campus-college":
        from campus_colleges import college_rows
        rows = college_rows(source, window_start, window_end, _load)
    elif kind == "bluesky":
        from social_sources import bluesky_rows

        rows = bluesky_rows(source, window_start)
    elif kind in {"fullcalendar", "drupal-calendar"}:
        from fullcalendar_source import fullcalendar_rows

        rows = fullcalendar_rows(source, window_start, window_end, _load)
    elif kind == "toronto-festivals":
        from toronto_festivals import festival_rows

        rows = festival_rows(source, window_start, window_end)
    elif kind == "togather":
        from meetup_source import togather_rows

        rows = togather_rows(source, window_start, window_end, _load)
    elif kind == "experience-brampton":
        from brampton_tourism import brampton_rows

        rows = brampton_rows(source, _load)
    elif kind == "mississauga":
        from mississauga_source import mississauga_rows

        rows = mississauga_rows(source, window_start, window_end, _load)
    elif kind == "caledon":
        from mississauga_source import caledon_rows

        rows = caledon_rows(source, window_start, window_end, _load)
    elif kind == "squarespace":
        from mississauga_source import squarespace_rows

        rows = squarespace_rows(source, window_start, window_end, _load)
    elif kind == "kentico":
        from kentico_source import kentico_rows

        rows = kentico_rows(source, window_start, window_end, _load)
    else:
        body, base = _load(base)
        if kind == "ics":
            rows = _ical_rows(body, source, window_start, window_end)
        elif kind in {"rss", "xml"}:
            rows = _rss_rows(body, source.get("name", ""))
        elif kind == "tpl-json":
            rows = _tpl_rows(body, _tpl_attendance() if source.get("id") == "toronto-public-library" else None)
        else:
            raise SourceError(f"Unsupported source kind: {kind}")
    try:
        result = []
        for index, raw in enumerate(rows):
            if index >= MAX_ROWS:
                raise SourceError("Publisher calendar contains too many records")
            if event := _normalize(raw, source, base, window_start, window_end):
                result.append(event)
        if result and kind == "ics" and source.get("icalLinkStyle") == "luma":
            from social_sources import attach_luma_rsvps
            attach_luma_rsvps(result, source.get("pageUrl"))
        if result and kind == "togather":
            from meetup_source import attach_meetup_rsvps
            attach_meetup_rsvps(result, _load)
        return result
    except (DefusedXmlException, ElementTree.ParseError, ValueError, TypeError, RecursionError) as exc:
        raise SourceError("Unable to parse publisher event data") from exc
