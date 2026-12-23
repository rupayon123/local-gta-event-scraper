"""Resolve overlapping organizer, venue, tourism and social listings conservatively."""

from collections import Counter, defaultdict
import re

# Alternate titles used by particular publishers. These still require matching
# dates, place and a single eligible listing from a different source.
_ALIASES = {
    ("tourism-london-special-events", "new year s eve in the park"): "new years eve in the park",
    ("ottawa-cohere-centre", "ottawa home and remodelling show"): "ottawa home remodelling show",
    ("metro-toronto-convention-centre", "auto show"): "canadian international autoshow",
    ("ask-a-punk-toronto", "toronto dark arts market winter bookish market"): "winter bookish market",
}


def _group(event, normalize):
    name = normalize(event["title"])
    title, _, year = name.rpartition(" ")
    if title and year in {event["localStartDay"][:4], event["localEndDay"][:4]}:
        name = title
    name = _ALIASES.get((event["sourceId"], name), name)
    return name, event["region"], normalize(event["municipality"])


_STREET = re.compile(r"(?:,\s*|\s+-\s+)(?=\d+\s)")


def _venue(event, normalize):
    # Recognize an appended street address without stripping room numbers.
    venue = _STREET.split(event["venue"], maxsplit=1)[0]
    if event["sourceId"] == "lead-ottawa-home-remodelling":
        venue = venue.removesuffix(" (formerly EY Centre)")
    return normalize(venue).removeprefix("the ")


def _same_venue(primary, other, normalize):
    if _STREET.search(primary["venue"]) and _STREET.search(other["venue"]):
        first = _STREET.split(primary["venue"], maxsplit=1)[1].split(",")[0]
        second = _STREET.split(other["venue"], maxsplit=1)[1].split(",")[0]
        if normalize(first) != normalize(second):
            return False
    a, b = _venue(primary, normalize), _venue(other, normalize)
    if a == b:
        return bool(a)
    # A convention venue sometimes publishes the entire building and another
    # source specifies its hall. Two explicitly different halls remain distinct.
    for name in ("enercare centre", "metro toronto convention centre"):
        if a == name + " exhibition grounds":
            a = name
        if b == name + " exhibition grounds":
            b = name
        if a == b or (a == name and b.startswith(name + " ")) or (b == name and a.startswith(name + " ")):
            return True
    return False


def _covers(primary, other, normalize):
    a, b = primary["sourceId"], other["sourceId"]
    if a == b:
        return False
    same_dates = (primary["start"], primary["end"]) == (other["start"], other["end"])
    if a == "lead-ottawa-outdoor-travel" and b == "ottawa-festivals":
        # Both listings identify the Sportsplex. The festival feed adds the gate and hours.
        return (primary["localStartDay"] == other["localStartDay"] and primary["localEndDay"] == other["localEndDay"]
                and all("nepean sportsplex" in normalize(row["venue"]) and "1701 woodroffe" in normalize(row["venue"])
                        for row in (primary, other)))
    if a.startswith("lead-") and not b.startswith("lead-"):
        # An institution may put a building on one listing and a room on the other.
        if (same_dates and primary.get("campus") and primary["campus"] == other.get("campus")
                and primary["url"] == other["url"]):
            return True
        if primary["allDay"] and (other["allDay"] or b == "toronto-festivals"):
            # City feeds can publish each day of one multi-day show separately.
            inside = (primary["localStartDay"] <= other["localStartDay"]
                      and other["localEndDay"] <= primary["localEndDay"])
            return inside and _same_venue(primary, other, normalize)
        return same_dates and _same_venue(primary, other, normalize)
    if a == "tourism-london-special-events" and b == "london-economic-development":
        if same_dates and "new-years-eve-in-the-park" in primary["url"] and "new-years-eve-park" in other["url"]:
            return True
        # One festival listing can cover multiple public hours at the same show.
        return (primary["allDay"] and primary["localStartDay"] <= other["localStartDay"]
                and other["localEndDay"] <= primary["localEndDay"]
                and (_same_venue(primary, other, normalize)
                     or (not other["venue"] and "london-bridal-expo" in primary["url"]
                         and "london-bridal-expo" in other["url"])))
    if a == "rcm-concerts" and b == "toronto-festivals":
        # Prefer the venue box office when the municipal calendar has the same
        # concert at the same address with a slightly different doors time.
        if all(re.search(r"\b273 bloor (?:st|street) w(?:est)?\b", normalize(row["venue"])) for row in (primary, other)):
            return primary["localStartDay"] == other["localStartDay"]
    if a == "social-oakville" and b == "visit-oakville":
        return same_dates and (not other["venue"] or _same_venue(primary, other, normalize))
    if a == "social-dark-arts-market" and b == "ask-a-punk-toronto":
        return same_dates and _same_venue(primary, other, normalize)
    if a == "burlington-performing-arts" and b in {"discover-burlington", "burlington-downtown-bia"}:
        return (primary["start"] == other["start"]
                and (not other["end"] or same_dates)
                and (other["venue"] == "Burlington Performing Arts Centre" or
                     (not other["venue"] and same_dates)))
    if a == "toronto-festivals" and b.startswith("togather-"):
        links = {contact.get("url") for contact in primary.get("contacts", [])}
        return (same_dates and other["url"] in links
                and _venue(other, normalize) in _venue(primary, normalize) and bool(other["venue"]))
    return False


def _merge(primary, other):
    # Null discovery means an original baseline listing, never newly discovered.
    primary["discoveredAt"] = min((primary.get("discoveredAt"), other.get("discoveredAt")), key=lambda d: d or "")
    if primary["sourceId"] == "lead-ottawa-outdoor-travel" and other["sourceId"] == "ottawa-festivals":
        for key in ("start", "end", "allDay", "venue"):
            primary[key] = other[key]
    if other.get("discoveryUrl") and not primary.get("discoveryUrl"):
        primary.update(discoveryUrl=other["discoveryUrl"], discoveryPlatform=other["discoveryPlatform"])
    if (other.get("attendance") and not primary.get("attendance") and primary["start"] == other["start"]
            and primary.get("end") == other.get("end")):
        primary["attendance"] = {**other["attendance"], "sourceUrl": other["attendance"].get("sourceUrl") or other["url"]}
    if other.get("campus"):
        primary.setdefault("campus", other["campus"])
    for key in ("audiences", "interests"):
        if other.get(key):
            primary[key] = list(dict.fromkeys(primary.get(key, []) + other[key]))
    if other.get("audienceKeywords"):
        primary["audienceKeywords"] = " ".join(dict.fromkeys(
            (primary.get("audienceKeywords", "") + " " + other["audienceKeywords"]).split()))
    for key in ("winterHoliday", "seasonal", "accessibility"):
        if other.get(key):
            primary[key] = True
    contacts = list(primary.get("contacts", []))
    if other["sourceId"] in {"toronto-festivals", "london-economic-development", "ottawa-festivals"} and not other["allDay"]:
        # Retain the city link to verify exact opening hours on each date.
        schedule = {"role": "Daily hours", "url": other["url"], "name": "", "email": "", "phone": ""}
        if schedule not in contacts:
            contacts.append(schedule)
    for contact in other.get("contacts", []):
        if contact not in contacts:
            contacts.append(contact)
    if contacts:
        primary["contacts"] = contacts[:8]


def deduplicate(events, normalize):
    """Prefer a single verified listing, keeping ambiguous places and showtimes."""
    groups = defaultdict(list)
    for event in events:
        groups[_group(event, normalize)].append(event)
    for group in groups.values():
        if len({row["sourceId"] for row in group}) < 2:
            yield from group
            continue
        # Do not fold several same-day performances into one all-day listing.
        by_day = Counter((row["sourceId"], row["localStartDay"]) for row in group)
        matches = {}
        for row in group:
            if by_day[row["sourceId"], row["localStartDay"]] > 1:
                continue
            candidates = [p for p in group if _covers(p, row, normalize)
                          and (p["sourceId"] != "rcm-concerts" or by_day[p["sourceId"], p["localStartDay"]] == 1)]
            if len(candidates) == 1:
                matches[row["id"]] = candidates[0]
        keep = []
        for row in group:
            primary = matches.get(row["id"])
            if primary and primary["id"] not in matches:
                _merge(primary, row)
            else:
                keep.append(row)
        yield from keep
