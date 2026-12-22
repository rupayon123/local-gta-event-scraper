"""Narrow corrections where a production calendar disagrees with a syndicated feed."""

from collections import defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

_SHOW = "https://www.canadianstage.com/show/cinderella"
_VENUE = "https://www.heritagetrust.on.ca/ewg/calendar/cinderella"
_CITY_ID = "a2894d0f-4999-41e4-ac50-e6111313e99b"
_ZONE = ZoneInfo("America/Toronto")

# Canadian Stage's schedule and 100-minute runtime, checked Dec 22, 2026.
# The City's repeated evening template included Christmas Day and New Year's Day.
_HOURS = {
    "2026-12-22": (14,), "2026-12-23": (12, 17), "2026-12-24": (14,),
    "2026-12-26": (12, 17), "2026-12-27": (12, 17), "2026-12-29": (12, 17),
    "2026-12-30": (12, 17), "2026-12-31": (12,), "2027-01-02": (12, 17),
    "2027-01-03": (14,),
}
_CONTACTS = (
    dict(name="Lewis Rogan", role="Canadian Stage corporate sponsorships",
         email="lrogan@canadianstage.com", phone="416-367-8243 x249",
         url="https://www.canadianstage.com/support-us/corporate-sponsorship"),
    dict(name="Canadian Stage", role="Production box office",
         email="boxoffice@canadianstage.com", phone="416-368-3110", url=_SHOW),
    dict(name="Elgin & Winter Garden Theatres", role="Venue information",
         email="ewg@heritagetrust.on.ca", phone="416-314-3718", url=_VENUE),
)


def _production(event):
    if (event.get("title") != "Cinderella"
            or not "2026-12-22" <= event.get("localStartDay", "") <= "2027-01-03"):
        return False
    source, url = event.get("sourceId"), event.get("url", "")
    if source not in {"toronto-festivals", "togather-culture"}:
        return False
    if url == _SHOW:
        return True
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    return ((host == "toronto.ca" and parts.query == "event_id=" + _CITY_ID)
            or (host == "heritagetrust.on.ca" and parts.path.rstrip("/") == "/ewg/calendar/cinderella"))


def correct_performances(events, today):
    """Use the producer's slots for reported dates only, preserving matching saved IDs."""
    keep, days = [], defaultdict(list)
    for event in events:
        if not _production(event):
            keep.append(event)
        elif event["localStartDay"] >= today.isoformat():
            days[event["localStartDay"]].append(event)

    for day, rows in days.items():
        slots = [datetime.fromisoformat(day).replace(hour=h, tzinfo=_ZONE)
                 for h in _HOURS.get(day, ())]
        # Preserve demonstrated exact times first, then assign timed IDs to the
        # nearest showing. Use all-day records only to fill remaining times.
        timed = sorted((r for r in rows if not r.get("allDay")), key=lambda r: r["start"])
        assigned = {}
        for row in timed:
            dt = datetime.fromisoformat(row["start"]).replace(tzinfo=_ZONE)
            if dt in slots:
                assigned[dt] = row
        for row in timed:
            free = [dt for dt in slots if dt not in assigned]
            if free and row not in assigned.values():
                dt = datetime.fromisoformat(row["start"]).replace(tzinfo=_ZONE)
                assigned[min(free, key=lambda hour: abs(hour - dt))] = row
        floating = iter(r for r in rows if r.get("allDay"))
        template = next((r for r in rows if r["sourceId"] == "toronto-festivals"), rows[0])
        for dt in slots:
            start = dt.isoformat(timespec="minutes")
            end = (dt + timedelta(minutes=100)).isoformat(timespec="minutes")
            original = assigned.get(dt) or next(floating, None)
            identifier = original["id"] if original else sha256((_SHOW + start).encode()).hexdigest()[:24]
            row = dict(template, id=identifier, start=start, end=end, allDay=False,
                       localStartDay=day, localEndDay=day, category="arts", price="paid",
                       venue="Winter Garden Theatre, 189 Yonge Street, Toronto",
                       sourceId=(original or template)["sourceId"], source="Canadian Stage",
                       sourceUrl=_SHOW, url=_SHOW, contacts=[dict(c) for c in _CONTACTS],
                       discoveredAt=min((r.get("discoveredAt") for r in rows), key=lambda t: t or ""))
            keep.append(row)
    return keep
