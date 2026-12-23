#!/usr/bin/env python3
"""Find events in the public Local GTA & Ontario Event Hunter calendar."""

import argparse
import http.client
import json
import re
from pathlib import Path
import sys
import unicodedata
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from outreach import relevance, contact_plan

FEED = "https://local-gta-event-scraper.pages.dev/data/events.json"
MAX_FEED_BYTES = 64 * 1024 * 1024
GTA = ("toronto", "durham", "york", "peel", "halton")
REGIONS = (*GTA, "gta", "guelph", "hamilton", "huron", "kingston", "kitchener", "london", "muskoka", "niagara", "ottawa", "simcoe", "sudbury", "waterloo")
CATEGORIES = (
    "arts", "community", "family", "food", "learning", "music",
    "outdoors", "sports", "seasonal", "other",
)
ADMISSION = ("free", "paid", "unknown")
FOCUS_AUDIENCES = {
    "teachers": "teachers",
    "students": "post-secondary students",
    "first-responders": "first responders",
    "healthcare": "healthcare",
    "nurses": "nurses",
    "doctors": "doctors",
}
FOCUS_INTERESTS = (
    "halloween", "religion", "technology", "accessibility", "pets",
    "culture", "light-shows", "markets", "conventions", "seasonal", "orientation", "finance",
)
OPPORTUNITY_TYPES = {
    "cultural-festivals": "Cultural and religious festivals",
    "pet-shows": "Pet shows and conventions",
    "drive-through": "Drive-through experiences",
    "halloween": "Halloween events",
    "tech-accessibility": "Technology, accessibility and summits",
    "holiday-markets": "Holiday markets",
    "public-expos": "Public expos, conventions and trade shows",
    "community-events": "Community events",
}
OPPORTUNITY_STATUSES = ("organizer-invites", "review", "drive-through-visit")
PARTICIPATION_ACTIONS = (
    "exhibit", "vendor", "sponsor", "partner", "recruit", "volunteer", "present", "visit", "inquire",
)
SOCIAL_PLATFORMS = ("Luma", "Bluesky", "Facebook", "Eventbrite", "Meetup")
DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
EMAIL = re.compile(r"[\w.!#$%&'*+/=?^_`{|}~-]+@[\w-]+(?:\.[\w-]+)+\Z", re.ASCII)

try:
    TORONTO = ZoneInfo("America/Toronto")
except ZoneInfoNotFoundError:
    TORONTO = None


class NoRedirects(HTTPRedirectHandler):
    """Keep network requests on the known public feed."""

    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def load_feed():
    request = Request(FEED, headers={
        "Accept": "application/json",
        "User-Agent": "Local-GTA-Events-Agent-Skill/1.0",
    })
    with build_opener(NoRedirects()).open(request, timeout=20) as response:
        data = response.read(MAX_FEED_BYTES + 1)
    if len(data) > MAX_FEED_BYTES:
        raise ValueError("The public calendar exceeds the supported download size.")
    payload = json.loads(data)
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ValueError("The public calendar feed has an unexpected format.")
    return payload


def toronto_day(value):
    if TORONTO is not None:
        return value.astimezone(TORONTO).date()

    # Windows can lack zoneinfo data. Use current Toronto DST rules for the upcoming calendar.
    utc = value.astimezone(timezone.utc)
    march = datetime(utc.year, 3, 1, 7, tzinfo=timezone.utc)
    november = datetime(utc.year, 11, 1, 6, tzinfo=timezone.utc)
    spring = march + timedelta(days=(6 - march.weekday()) % 7 + 7)
    fall = november + timedelta(days=(6 - november.weekday()) % 7)
    hours = 4 if spring <= utc < fall else 5
    return (utc - timedelta(hours=hours)).date()


def as_day(value):
    if isinstance(value, str) and DATE_ONLY.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def as_timestamp(value):
    if not isinstance(value, str) or DATE_ONLY.fullmatch(value):
        return None
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp if stamp.tzinfo else None


def event_days(event, started, ended):
    first = as_day(event.get("localStartDay")) or as_day(event.get("start"))
    if first is None and started:
        first = toronto_day(started)
    if first is None:
        return None
    last = as_day(event.get("localEndDay"))
    if last is None:
        if ended is not None:
            last = toronto_day(ended)
        else:
            exclusive = as_day(event.get("end"))
            last = exclusive - timedelta(days=1) if exclusive and exclusive > first else first
    return first, max(first, last)


def clean_text(value, size):
    if not isinstance(value, str):
        return ""
    value = "".join(" " if unicodedata.category(char).startswith("C") else char for char in value)
    return " ".join(value.split())[:size]


def normalized(value):
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(char for char in value if not unicodedata.category(char).startswith("M"))
    return " ".join("".join(char if char.isalnum() else " " for char in value).split())


def web_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return ""
    if any(char.isspace() or unicodedata.category(char).startswith("C") for char in value):
        return ""
    try:
        url = urlsplit(value)
        if url.scheme in ("http", "https") and url.hostname and url.username is None:
            return value
    except ValueError:
        pass
    return ""


def feature(value):
    if isinstance(value, list):
        return [label for item in value[:12] if (label := clean_text(item, 120))]
    return value is True or clean_text(value, 180)


def opportunity_record(value):
    if not isinstance(value, dict):
        return None
    kind = value.get("type")
    status = value.get("status")
    if not isinstance(kind, str) or kind not in OPPORTUNITY_TYPES or status not in OPPORTUNITY_STATUSES:
        return None
    actions = value.get("actions")
    return {
        "type": kind,
        "status": status,
        "actions": [key for key in PARTICIPATION_ACTIONS if key in actions] if isinstance(actions, list) else [],
        "label": clean_text(value.get("label"), 160),
        "detail": clean_text(value.get("detail"), 750),
        "actionUrl": web_url(value.get("actionUrl")),
    }


def contacts_for(value):
    if not isinstance(value, list):
        return []
    contacts = []
    for item in value[:12]:
        if not isinstance(item, dict):
            continue
        email = clean_text(item.get("email"), 255)
        phone = clean_text(item.get("phone"), 60)
        url = web_url(item.get("url"))
        contact = {
            "name": clean_text(item.get("name"), 160),
            "role": clean_text(item.get("role"), 160),
            "email": email if len(email) <= 254 and EMAIL.fullmatch(email) else "",
            "phone": phone if re.fullmatch(r"[\d\s()+./#-]+(?:(?:ext\.?|x)\s*\d+)?", phone, re.I) else "",
            "url": url,
        }
        if contact["email"] or contact["phone"] or url:
            contacts.append({key: val for key, val in contact.items() if val})
    return contacts


def search_results(payload, filters, now, first_day, last_day, lead_day):
    today = toronto_day(now)
    terms = normalized(filters.query).split()
    campus_filter = filters.campus.strip().casefold() if filters.campus is not None else None
    focus = set(filters.focus or ())
    actions = set(filters.action or ())
    wanted_audiences = {FOCUS_AUDIENCES[key] for key in focus if key in FOCUS_AUDIENCES}
    if "healthcare" in focus:
        wanted_audiences.update(("doctors", "nurses"))
    matches = []
    omit = set(filters.exclude_id)
    preferences = [(phrase, normalized(phrase)) for phrase in filters.prefer if normalized(phrase)]
    if filters.near:
        from radius import distance_km
    for event in payload["events"]:
        if not isinstance(event, dict):
            continue
        if clean_text(event.get("id"), 130) in omit:
            continue
        platform = event.get("discoveryPlatform")
        if platform not in SOCIAL_PLATFORMS:
            if filters.social:
                continue
            platform = ""
        title = clean_text(event.get("title"), 300)
        region = clean_text(event.get("region"), 40)
        municipality = clean_text(event.get("municipality"), 100)
        category = event.get("category") if event.get("category") in CATEGORIES else "other"
        admission = event.get("price") if event.get("price") in ADMISSION else "unknown"
        if not title or (filters.region and region.casefold() not in filters.region
                         and not ("kitchener" in filters.region and region.casefold() == "waterloo"
                                  and municipality.casefold() == "kitchener")
                         and not ("gta" in filters.region and region.casefold() in GTA)):
            continue
        if filters.municipality and normalized(municipality) != normalized(filters.municipality):
            continue
        campus = clean_text(event.get("campus"), 180)
        if getattr(filters, "exclude_campus", False) and campus:
            continue
        if campus_filter is not None and (not campus or campus_filter not in campus.casefold()):
            continue
        if filters.category and category != filters.category:
            continue
        if filters.admission and admission != filters.admission:
            continue
        winter_holiday = event.get("winterHoliday") is True
        audiences = feature(event.get("audiences"))
        tags = event.get("interests")
        interests = [key for key in FOCUS_INTERESTS if key in tags] if isinstance(tags, list) else []
        if focus and not (
            ("winter-holidays" in focus and winter_holiday)
            or (isinstance(audiences, list) and wanted_audiences.intersection(audiences))
            or focus.intersection(interests)
        ):
            continue
        access = feature(event.get("accessibility"))
        seasonal = feature(event.get("seasonal")) or category == "seasonal"
        if (filters.accessibility and not access) or (filters.seasonal and not seasonal):
            continue
        opportunity = opportunity_record(event.get("opportunity"))
        if (filters.opportunities or filters.type or actions) and opportunity is None:
            continue
        if filters.type and opportunity["type"] not in filters.type:
            continue
        if actions and not actions.intersection(opportunity["actions"]):
            continue

        started = as_timestamp(event.get("start"))
        ended = as_timestamp(event.get("end"))
        dates = event_days(event, started, ended)
        if not dates:
            continue
        start, end = dates
        if end < first_day or start > last_day or (lead_day and start < lead_day):
            continue
        all_day = event.get("allDay") is True or as_day(event.get("start")) is not None
        if not all_day and (ended or started) and (ended or started) < now:
            continue

        venue = clean_text(event.get("venue"), 220)
        description = clean_text(event.get("description"), 650)
        source = clean_text(event.get("sourceName") or event.get("source"), 150)
        distance = None
        if filters.near:
            distance = distance_km(filters.near, event)
            if distance is None or distance > filters.radius_km:
                continue
        matched_terms = []
        if terms or preferences:
            text = [title, region, municipality, venue, category, description, source,
                    clean_text(event.get("audienceKeywords"), 750)]
            if campus:
                text.extend(("campus", campus))
            if platform:
                text.extend(("social", platform))
            if winter_holiday:
                text.append("winter holidays")
            text.extend(tag.replace("-", " ") for tag in interests)
            if "finance" in interests:
                text.append("money")
            if opportunity:
                text.extend((OPPORTUNITY_TYPES[opportunity["type"]], opportunity["label"], opportunity["detail"]))
                text.extend(opportunity["actions"])
            for labels in (access, seasonal):
                if isinstance(labels, list):
                    text.extend(labels)
                elif isinstance(labels, str):
                    text.append(labels)
            if isinstance(audiences, list):
                text.extend(audiences)
            searchable = normalized(" ".join(text))
            matched_terms = [word for word, key in preferences if " " + key + " " in " " + searchable + " "]
            if not all(term in searchable for term in terms):
                continue

        row = {
            "title": title,
            "localStartDay": start.isoformat(),
            "localEndDay": end.isoformat(),
            "allDay": all_day,
            "region": region,
            "municipality": municipality,
            "campus": campus,
            "venue": venue,
            "category": category,
            "admission": admission,
            "accessibility": access,
            "seasonal": seasonal,
            "audiences": audiences,
            "interests": interests,
            "winterHoliday": winter_holiday,
            "description": description,
            "source": source,
            "discoveryPlatform": platform,
            "opportunity": opportunity,
        }
        sort_key = (max(start, first_day), start < today, started or now, end, title.casefold())
        if distance is not None:
            row["distanceKm"] = distance
        if filters.brief:
            row["contacts"] = contacts_for(event.get("contacts"))
            sort_key = relevance(row, matched_terms, filters.action or [], start, today) + sort_key
        matches.append((sort_key, row, event))

    matches.sort(key=lambda item: item[0])
    rows = []
    contacted = set()
    for _, row, event in matches:
        if len(rows) >= filters.limit:
            break
        if filters.brief:
            # One approach per recurring event within a brief, with the next matching date.
            key = (row["title"].casefold(), web_url(event.get("url")), row["municipality"].casefold())
            if key[1] and key in contacted:
                continue
            contacted.add(key)
        row.update({
            "id": clean_text(event.get("id"), 130),
            "start": clean_text(event.get("start"), 40) or row["localStartDay"],
            "end": clean_text(event.get("end"), 40),
            "eventUrl": web_url(event.get("url")),
            "sourceUrl": web_url(event.get("sourceUrl")),
            "discoveryUrl": web_url(event.get("discoveryUrl")),
            "attendance": clean_text(event["attendance"].get("label"), 150)
                if isinstance(event.get("attendance"), dict) else "Attendance not published",
            "attendanceSource": web_url(event["attendance"].get("sourceUrl"))
                if isinstance(event.get("attendance"), dict) else "",
            "contacts": contacts_for(event.get("contacts")),
        })
        if filters.brief:
            contact_plan(row, filters.action or [], filters.business, filters.offer)
        rows.append({key: val for key, val in row.items() if val or key in ("allDay", "distanceKm", "leadDays")})
    return len(matches), rows


def number_between(low, high):
    def parse(value):
        try:
            number = int(value)
        except ValueError:
            number = low - 1
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"enter a whole number between {low} and {high}")
        return number
    return parse


def calendar_date(value):
    day = as_day(value)
    if day is None:
        raise argparse.ArgumentTypeError("enter a real date in YYYY-MM-DD format")
    return day


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", action="append", type=str.casefold, choices=REGIONS, help="repeat for multiple regions")
    parser.add_argument("--municipality", help="exact city or town, such as Mississauga")
    campus_group = parser.add_mutually_exclusive_group()
    campus_group.add_argument("--exclude-campus", action="store_true", help="exclude institutional listings")
    campus_group.add_argument("--campus", nargs="?", const="", metavar="INSTITUTION",
                        help="only campus events, optionally matching part of a college or university name")
    parser.add_argument("--query", default="", help="words to match across listing and opportunity details")
    parser.add_argument("--category", choices=CATEGORIES)
    parser.add_argument("--focus", action="append", choices=(*FOCUS_AUDIENCES, "winter-holidays", *FOCUS_INTERESTS),
                        help="match any selected audience or topic (repeatable). Students means post-secondary. "
                             "Healthcare covers doctors and nurses. Finance covers money and investing. "
                             "Orientation covers Frosh and welcome week. "
                             "Accessibility covers disability and assistive technology events.")
    parser.add_argument("--type", action="append", choices=tuple(OPPORTUNITY_TYPES),
                        help="event format for opportunities (repeat to include more than one)")
    parser.add_argument("--action", action="append", choices=PARTICIPATION_ACTIONS,
                        help="match any selected way to participate (repeatable)")
    parser.add_argument("--social", action="store_true",
                        help="only events discovered on " + ", ".join(SOCIAL_PLATFORMS))
    parser.add_argument("--opportunities", action="store_true", help="include only entries with participation or visit details")
    parser.add_argument("--admission", choices=ADMISSION)
    parser.add_argument("--accessibility", action="store_true", help="require listed access features such as wheelchair access")
    parser.add_argument("--seasonal", action="store_true", help="include only listings identified as seasonal")
    parser.add_argument("--lead-days", type=number_between(0, 366), default=0, help="minimum calendar days before an event begins")
    parser.add_argument("--from", dest="first_day", type=calendar_date, help="start the search window on this day (default: today)")
    window = parser.add_mutually_exclusive_group()
    window.add_argument("--days", type=number_between(0, 366), help="calendar days to include from the start date (default: 28)")
    window.add_argument("--weeks", type=number_between(1, 52), help="calendar weeks to include from the start date")
    window.add_argument("--until", type=calendar_date, help="last day in the search window, inclusive")
    parser.add_argument("--limit", type=number_between(1, 25), default=8, help="maximum matches to return (default: 8)")
    parser.add_argument("--near", metavar="CITY", help="municipal centre of an approximate search radius")
    parser.add_argument("--radius-km", type=number_between(1, 2000), help="straight-line km between municipal centres")
    parser.add_argument("--list-centres", action="store_true", help="list supported centres without downloading the feed")
    parser.add_argument("--brief", action="store_true", help="rank outreach matches and prepare unsent first-contact drafts")
    parser.add_argument("--prefer", action="append", default=[], help="boost an audience, product or topic in a brief, repeatable")
    parser.add_argument("--business", default="", help="optional public business name for a draft")
    parser.add_argument("--offer", default="", help="optional short description of what to offer")
    parser.add_argument("--exclude-id", action="append", default=[], help="skip an event already addressed, repeatable")
    args = parser.parse_args()
    if bool(args.near) != bool(args.radius_km):
        parser.error("use --near CITY and --radius-km KM together")
    if args.near:
        from radius import resolve_origin
        try:
            args.near = resolve_origin(args.near)
        except ValueError as exc:
            parser.error(str(exc))
    if not args.brief and (args.prefer or args.business or args.offer):
        parser.error("--prefer, --business and --offer require --brief")
    args.business = clean_text(args.business, 100)
    args.offer = clean_text(args.offer, 280)
    args.prefer = list(dict.fromkeys(clean_text(value, 100) for value in args.prefer))
    return parser, args


def main():
    parser, filters = arguments()
    if filters.list_centres:
        from radius import locations
        print(json.dumps(locations(), ensure_ascii=False))
        return 0
    now = datetime.now(timezone.utc)
    today = toronto_day(now)
    first_day = max(today, filters.first_day or today)
    days = filters.weeks * 7 if filters.weeks is not None else filters.days
    offset = 27 if days is None else max(0, days - 1)
    try:
        last_day = filters.until or (filters.first_day or today) + timedelta(days=offset)
    except OverflowError:
        parser.error("the search window goes beyond the supported calendar")
    if last_day < first_day:
        parser.error("the end date must be on or after the upcoming search start")
    lead_day = today + timedelta(days=filters.lead_days) if filters.lead_days else None

    from update_skill import start_update_check
    check = start_update_check()
    try:
        payload = load_feed()
    except (OSError, ValueError, http.client.HTTPException) as error:
        print(f"Unable to read the public calendar: {error}", file=sys.stderr)
        return 1
    count, rows = search_results(payload, filters, now, first_day, last_day, lead_day)
    result = {
        "feed": FEED,
        "updatedAt": clean_text(payload.get("updatedAt") or payload.get("generatedAt"), 40),
        "timeZone": "America/Toronto",
        "from": first_day.isoformat(),
        "until": last_day.isoformat(),
        "totalMatches": count,
        "events": rows,
    }
    if filters.near:
        result["radius"] = {"centre":filters.near, "km":filters.radius_km,
                            "basis":"Approximate straight-line distance between municipal centres. Unmapped locations excluded."}
    if filters.brief:
        result["brief"] = {"draftsOnly":True, "historyChecked":False,
                           "review":"Check prior conversations, opt-outs, eligibility and deadlines before using drafts."}
    notice = check()
    if notice:
        result["skillUpdate"] = notice
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
