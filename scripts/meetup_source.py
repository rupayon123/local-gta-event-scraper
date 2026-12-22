"""Read event facts from the Togather open data commons, never social user profiles."""

from datetime import timedelta
import json
import re
from urllib.parse import urlsplit

from event_sources import MAX_PAGES, SourceError, _schema_events, _with_query, web_url

HOST = "staging.toronto.togather.foundation"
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
