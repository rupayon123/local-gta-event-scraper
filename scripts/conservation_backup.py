"""Alternate public calendars used only after the conservation APIs fail."""

from datetime import timedelta
import json
import re
from time import sleep

from defusedxml import ElementTree

from event_sources import SourceError, _StructuredPage, _jsonld_parse, _schema_events


_MYGTA = "https://mygta.ca/sitemaps/events.xml"
# This group contains CVC venues, including Island Lake. The slug is only for
# discovery. Confirm both the venue and the official event link on each page.
_CANDIDATE = re.compile(r"https://mygta\.ca/events/[a-z0-9-]+-calbe-\d+/?")
_CVC = re.compile(r"https://cvc\.ca/event/[a-zA-Z0-9_%-]+(?:/[a-zA-Z0-9_%-]+)*/?")
_HALTON = "https://www.conservationhalton.ca/"
_MONTH = _HALTON + "events-listing/month/"
_LAST = re.compile(rb"<button\b[^>]*tribe-events-c-top-bar__nav-link--next[^>]*\bdisabled\b[^>]*>")


def _terra_detail(body, url):
    page = _StructuredPage()
    page.feed(body.decode("utf-8", "replace"))
    for block in page.blocks:
        node = json.loads(block)
        if not isinstance(node, dict) or node.get("@type") != "Event" or node.get("url") != url:
            continue
        location = node.get("location")
        if not isinstance(location, dict) or not location.get("name"):
            break
        if location["name"] != "Terra Cotta Conservation Area":
            return None
        organizer = node.get("organizer")
        official = organizer.get("url") if isinstance(organizer, dict) else None
        if not isinstance(official, str) or not _CVC.fullmatch(official):
            break
        row = next(_schema_events(dict(node, url=official), url), None)
        if not row or not row.get("title") or not row["start"]:
            break
        # The directory's city is a search area. Use the source registry's
        # municipality for this fixed venue, as on the CVC calendar.
        row.pop("municipality", None)
        return row
    raise SourceError("Unverifiable myGTA event detail")


def _terra_rows(source, start, end, load):
    data, _ = load(_MYGTA, allowed_hosts={"mygta.ca"})
    sitemap = ElementTree.fromstring(data)
    links = {(item.findtext("{*}loc") or "").strip() for item in sitemap.findall("{*}url")}
    candidates = sorted(url for url in links if _CANDIDATE.fullmatch(url))
    if not 1 <= len(candidates) <= 40:
        raise SourceError("Missing or unexpectedly large myGTA conservation calendar")
    rows = {}
    for url in candidates:
        sleep(0.4)
        body, resolved = load(url, allowed_hosts={"mygta.ca"})
        if resolved != url:
            raise SourceError("myGTA event page redirected")
        if row := _terra_detail(body, url):
            rows[row["url"], row["start"]] = row

    # Never report an incomplete third-party listing as a full recovery.
    # Previous entries are used only for comparison, never as new observations.
    expected = {item["url"] for item in source.get("_previous", [])
                if _CVC.fullmatch(item.get("url", ""))
                and item.get("localEndDay", "") >= start.isoformat()
                and item.get("localStartDay", "") < end.isoformat()}
    if not rows or expected - {url for url, _ in rows}:
        raise SourceError("Incomplete myGTA Terra Cotta calendar")
    return list(rows.values())


def _halton_rows(start, end, load):
    month = start.replace(day=1)
    rows = {}
    while month < end:
        url = _MONTH + month.strftime("%Y-%m/")
        body, resolved = load(url, allowed_hosts={"www.conservationhalton.ca"})
        if resolved != url or f'datetime="{month}"'.encode() not in body:
            raise SourceError("Unexpected Conservation Halton calendar month")
        # The publisher splits occurrences between @graph and a separate
        # Event list. Adjacent month grids also show some of the same days.
        entries, links = _jsonld_parse(body, resolved)
        listed = {link for link in links if link.startswith(_HALTON + "event/")}
        verified = set()
        for row in entries:
            link = row["url"]
            if link.startswith(_HALTON + "event/") and row["start"] and row["title"]:
                verified.add(link)
                rows[link, row["start"]] = row
        if not verified or listed - verified:
            raise SourceError("Incomplete Conservation Halton month data")
        month = (month + timedelta(days=31)).replace(day=1)
        if month >= end or _LAST.search(body):
            break
        if _MONTH + month.strftime("%Y-%m/") not in links:
            raise SourceError("Conservation Halton next month could not be verified")
    if not rows:
        raise SourceError("No Conservation Halton calendar entries")
    return list(rows.values())


def conservation_rows(source, window_start, window_end, load):
    if source["kind"] == "terra-cotta-mygta":
        return _terra_rows(source, window_start, window_end, load)
    if source["kind"] == "halton-monthly":
        return _halton_rows(window_start, window_end, load)
    raise SourceError("Unrecognized conservation backup")
