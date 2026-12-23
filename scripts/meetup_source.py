"""Read event facts from the Togather open data commons, never social user profiles."""

from datetime import timedelta
from html.parser import HTMLParser
import json
import re
from urllib.parse import parse_qs, urlsplit

from event_sources import MAX_PAGES, SourceError, _schema_events, _with_query, web_url

HOST = "staging.toronto.togather.foundation"
MEETUP_HOST = "www.meetup.com"
MAX_GROUPS = 6
CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"
SOCIAL = {
    "meetup.com": ("Meetup", r"/[\w-]+/events/[\w-]+/?"),
    "facebook.com": ("Facebook", r"/events/\d+/?"),
    "eventbrite.ca": ("Eventbrite", r"/e/[\w-]+/?"),
    "eventbrite.com": ("Eventbrite", r"/e/[\w-]+/?"),
}
# Supplement direct feeds only with specific local organizers and event links.
ORGANIZERS = {
    "repaircafetoronto.ca", "harbourfrontcentre.com", "festivalofauthors.ca",
    "fanexpohq.com", "theartistproject.com", "moca.ca",
    "downsviewpark.ca", "soraurenpark.com", "torontoknittersguild.ca",
    "torontorailwaymuseum.com", "caribanatoronto.com", "heritagetrust.on.ca",
    "niacentre.org", "wavelengthmusic.ca", "icct.info", "kofflerarts.org",
}


def _meetup_key(url):
    parts = urlsplit(web_url(url) or "")
    if parts.scheme != "https" or parts.netloc not in {MEETUP_HOST, "meetup.com"}:
        return None
    match = re.fullmatch(r"/([a-zA-Z0-9_][\w-]{0,99})/events/([0-9]{1,20})/?", parts.path, re.ASCII)
    return match.groups() if match else None


class _MeetupCards(HTMLParser):
    """Read visible totals in the group's upcoming event cards, not member lists."""

    def __init__(self):
        super().__init__()
        self.counts = {}
        self.key = None
        self.link_depth = 0
        self.in_span = False

    def handle_starttag(self, tag, attrs):
        self.in_span = tag == "span"
        if tag != "a":
            return
        # Meetup embeds links in descriptions inside the surrounding card link.
        if self.key:
            self.link_depth += 1
            return
        attrs = dict(attrs)
        if attrs.get("data-event-label") != "Event Card":
            return
        href = web_url(attrs.get("href"), f"https://{MEETUP_HOST}/")
        if href and parse_qs(urlsplit(href).query).get("eventOrigin") == ["group_upcoming_events"]:
            self.key = _meetup_key(href)
            self.link_depth = 1 if self.key else 0

    def handle_endtag(self, tag):
        self.in_span = False
        if tag == "a" and self.link_depth:
            self.link_depth -= 1
            if not self.link_depth:
                self.key = None

    def handle_data(self, data):
        if self.key and self.link_depth == 1 and self.in_span:
            match = re.fullmatch(r"([0-9]{1,7}|[0-9]{1,3}(?:,[0-9]{3}){1,2}) attendees?", data.strip())
            if match:
                self.counts.setdefault(self.key, set()).add(int(match[1].replace(",", "")))


def attach_meetup_rsvps(rows, load):
    """Supplement the public feed with one optional homepage request per group."""
    groups = {}
    for row in rows:
        if (row.get("discoveryPlatform") != "Meetup"
                or row.get("attendance", {}).get("kind") not in {None, "capacity"}):
            continue
        key = _meetup_key(row.get("url"))
        if key:
            groups.setdefault(key[0], []).append((key, row))
    for group, entries in list(groups.items())[:MAX_GROUPS]:
        try:
            url = f"https://{MEETUP_HOST}/{group}/"
            body, resolved = load(url, allowed_hosts={MEETUP_HOST})
            if resolved.rstrip("/") != url.rstrip("/"):
                continue
            cards = _MeetupCards()
            cards.feed(body.decode("utf-8", errors="replace"))
            cards.close()
        except (SourceError, OSError, ValueError, AssertionError):
            # An unavailable or incomplete count must not invalidate the calendar.
            continue
        for key, row in entries:
            values = cards.counts.get(key)
            if values and len(values) == 1:
                row["attendance"] = {"kind": "rsvp", "count": next(iter(values)), "sourceUrl": url}


def _open_event(item):
    if not isinstance(item, dict) or item.get("sel:licenseStatus") != "cc0" or item.get("license") != CC0:
        return
    if item.get("takedownRequested") or item.get("tombstone"):
        return
    if item.get("eventAttendanceMode") != "https://schema.org/OfflineEventAttendanceMode":
        return
    link = web_url(item.get("url"))
    if not link:
        return
    parts = urlsplit(link)
    host = parts.hostname.removeprefix("www.")
    # These umbrella pages describe a whole program year, not individual dates.
    if host == "downsviewpark.ca" and parts.path.rstrip("/") in {
        "/events/french-language-programs", "/events/downsview-parkrun",
        "/events/jr-forest-explorers", "/events/nature-connection",
    }:
        return
    platform = SOCIAL.get(host)
    if platform:
        if not re.fullmatch(platform[1], parts.path):
            return
    elif host not in ORGANIZERS or not parts.path.strip("/"):
        return
    place = item.get("location")
    address = place.get("address") if isinstance(place, dict) else None
    if not isinstance(address, dict) or not address.get("addressLocality") or not place.get("name"):
        return
    if address.get("addressCountry", "CA") not in {"CA", "Canada"}:
        return
    if re.search(r"\b(virtual|online|webinar|sold out|cancelled|postponed)\b", str(item.get("name")), re.I):
        return
    for row in _schema_events(item, link):
        if row["online"] or row["url"] != link:
            continue
        # The staging library may rebuild IDs. Keep a stable public event URL.
        row.update(externalId=link, contacts=[])
        if host == "heritagetrust.on.ca" and parts.path == "/ewg/calendar/cinderella":
            row["url"] = "https://www.heritagetrust.on.ca/ewg/calendar/cinderella"
        elif host == "torontorailwaymuseum.com" and parts.path.rstrip("/") == "/event/holiday-chocolate-tasting-7":
            row["url"] = "https://tastytourstoronto.com/holiday-chocolate-tastings-food-tours/"
        if platform:
            row.update(discoveryPlatform=platform[0], discoveryUrl=link)
        yield row


def togather_rows(source, window_start, window_end, load):
    """Use bounded public API pages. The source end date is inclusive."""
    params = {"limit": 200, "context": "document", "startDate": window_start.isoformat(),
              "endDate": (window_end - timedelta(days=1)).isoformat()}
    cursors = set()
    for _ in range(MAX_PAGES):
        body, _resolved = load(_with_query(source["url"], params), allowed_hosts={HOST})
        data = json.loads(body)
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise SourceError("Unrecognized Togather event collection")
        for item in data["items"]:
            yield from _open_event(item)
        cursor = data.get("next_cursor")
        if not cursor:
            return
        if not isinstance(cursor, str) or cursor in cursors or len(cursor) > 512:
            raise SourceError("Invalid Togather cursor")
        params["after"] = cursor
        cursors.add(cursor)
