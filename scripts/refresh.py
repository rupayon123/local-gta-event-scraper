"""Collect public GTA event metadata and publish a resilient static snapshot."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import sys
import unicodedata
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from event_dedup import deduplicate
from event_sources import CAMPUS_PARTNERS, fetch_source
from participation import label_actions
from attendance import attach_attendance, reported_count
from published_contacts import apply_directory
from verified_performances import correct_performances

TORONTO = ZoneInfo("America/Toronto")
ROOT = Path(__file__).resolve().parents[1]
TRUSTED_LEADS = {"curated", *CAMPUS_PARTNERS}
REGIONS = {
    "Toronto": ("Toronto", "East York", "Etobicoke", "North York", "Scarborough", "York", "Downtown Toronto",
                "Old Toronto", "The Beaches", "Parkdale", "Weston", "Toronto Islands"),
    "Durham": ("Ajax", "Brock", "Clarington", "Oshawa", "Pickering", "Scugog", "Uxbridge", "Whitby",
               "Bowmanville", "Courtice", "Newcastle", "Port Perry", "Brooklin", "Beaverton", "Sunderland", "Cannington"),
    "York": ("Aurora", "East Gwillimbury", "Georgina", "King", "Markham", "Newmarket", "Richmond Hill", "Vaughan",
             "Whitchurch-Stouffville", "Stouffville", "King City", "Keswick", "Sutton", "Sharon", "Holland Landing",
             "Woodbridge", "Maple", "Concord", "Unionville", "Thornhill", "Kleinburg", "Mount Albert", "Nobleton"),
    "Peel": ("Brampton", "Caledon", "Mississauga", "Bolton", "Caledon East", "Palgrave", "Alton", "Inglewood",
             "Cheltenham", "Mono Mills", "Port Credit", "Streetsville", "Malton"),
    "Waterloo": ("Waterloo", "Kitchener", "Cambridge", "Wilmot", "Wellesley", "Woolwich", "North Dumfries"),
    "Hamilton": ("Hamilton", "Ancaster", "Stoney Creek", "Flamborough", "Dundas", "Waterdown", "Glanbrook"),
    "Guelph": ("Guelph",),
    "London": ("London", "Byron", "Lambeth", "Middlesex Centre", "Komoka", "Dorchester", "Strathroy"),
    "Ottawa": ("Ottawa", "Nepean", "Kanata", "Stittsville", "Orléans", "Orleans", "Manotick", "Gloucester",
               "Barrhaven", "Richmond (Ottawa)", "Carp", "Blackburn Hamlet", "Munster", "Vanier", "Cumberland"),
    "Simcoe": ("Barrie", "Innisfil", "Alcona", "Stroud", "Cookstown", "Lefroy", "Angus", "Orillia",
               "Oro-Medonte", "Springwater", "Wasaga Beach", "Collingwood", "Bradford", "Bradford West Gwillimbury"),
    "Niagara": ("St. Catharines", "St Catharines", "Niagara Falls", "Niagara-on-the-Lake", "Thorold", "Welland",
                "Grimsby", "Fort Erie", "Port Colborne", "Lincoln", "Pelham", "Fonthill", "Beamsville"),
    "Kingston": ("Kingston", "Amherstview", "Sydenham", "Loyalist"),
    "Muskoka": ("Huntsville", "Bracebridge", "Gravenhurst", "Muskoka Lakes", "Port Carling", "Bala", "Dwight"),
    "Sudbury": ("Sudbury", "Greater Sudbury", "Val Caron", "Chelmsford", "Lively", "Hanmer", "Azilda"),
    "Huron": ("Goderich", "Bayfield", "Clinton", "Blyth", "Exeter", "Huron East", "Wingham", "Central Huron"),
    "Halton": ("Burlington", "Halton Hills", "Milton", "Oakville", "Acton", "Georgetown", "Glen Williams"),
}
CATEGORY_PATTERNS = {
    "seasonal": r"christmas|holiday market|new year|winter festival|spring festival|halloween|easter|diwali|lunar new year|hanukkah|ramadan|eid |canada day|thanksgiving|valentine|maple syrup|black history month|heritage month|seasonal",
    "sports": r"sports?|hockey|basketball|baseball|pickleball|volleyball|soccer|athletic|swim|skating|figure skat|fitness|aerobics|cycling|run club",
    "music": r"music|concert|symphony|orchestra|recital|choir|karaoke|live band|jazz|opera|songwriting",
    "food": r"food|farmers? market|baking|cook(?:ing|ery)|culinary|wine tasting|brewery|tastings",
    "outdoors": r"outdoors?|nature|hiking|hike|birding|garden|conservation|camping|trail|snowshoe",
    "arts": r"arts?|crafts?|cinema|films?|dance|theat(?:er|re)|museum|pottery|painting|galler(?:y|ies)|exhibition|photography|performance|comedy",
    "family": r"famil(?:y|ies)|children|kids?|teens?|bab(?:y|ies)|toddler|preschool|story\s*time|youth",
    "learning": r"learning|education|workshop|lecture|training|classes?|seminar|library|book club|course|tutorial|literacy|tech|conversation circle|esl",
    "community": r"community|volunteer|fundraiser|festival|meetup|social|civic|local history|fair|parade",
}
ACCESSIBILITY = re.compile(
    r"wheelchair[- ]accessible|wheelchair access(?:ibility)?\b|barrier[- ]free|sensory[- ]friendly|"
    r"relaxed (?:performance|screening)|(?:asl|american sign language) interpret|"
    r"live caption(?:ing|s)|closed caption(?:ing|s)|audio description|assisted listening|"
    r"step[- ]free access|accessible (?:seating|entrance|washrooms?|restrooms?)", re.I
)
NEGATION = re.compile(r"\b(?:no|not|without|never|isn't|aren't|unavailable|non-)\b", re.I)

OPPORTUNITY_RULES = (
    ("drive-through", "Drive-through event", r"drive[- ](?:thru|through).{0,40}(?:light|holiday|christmas)|(?:light|holiday|christmas).{0,40}drive[- ](?:thru|through)"),
    ("pet-shows", "Pet or animal show", r"(?:pet|cat|dog|reptile|aquatic|animal) (?:shows?|expos?|conventions?|festivals?)"),
    ("holiday-markets", "Seasonal market", r"(?:holiday|christmas|winter|spring|fall|autumn|seasonal) (?:night |bookish |artisan |craft |pop[- ]up )?(?:markets?|fairs?)|home for the holidays|santa claus parade"),
    ("halloween", "Halloween event", r"halloween (?:festival|parade|market|haunt|walk|night|event)|trunk[- ]or[- ]treat|pumpkin (?:festival|parade)|haunted (?:trail|walk|houses?)"),
    ("tech-accessibility", "Technology or accessibility event", r"(?:technology|tech|accessibility|disability|assistive tech|adaptive|innovation|mobility|ai) (?:summits?|expos?|conferences?|conventions?|trade shows?|fairs?|forums?)|(?:summit|expo|conference) (?:on |for )?(?:accessibility|disability|assistive tech)"),
    ("cultural-festivals", "Cultural festival", r"durga puja|diwali (?:mela|festival|celebration)|(?:lunar new year|ramadan|eid|holi|vaisakhi|navratri|caribana|cultural|heritage|multicultural|south asian) (?:festival|fair|mela|parade|celebration|expo)|(?:greek|italian|filipino|indigenous|ukrainian|polish|caribbean|arab) (?:street )?festival"),
    ("community-events", "Community event", r"winterfest|winter fun day|airshow weekend|alumni gala|career fair|employer showcase|university job fair|holiday lights by the lake|winter lights$|winter (?:music|craft beer|roots music) festival|tea festival|science fair|fire (?:&|and) ice festival|chinese new year gala"),
    ("public-expos", "Public show or convention", r"(?:trade|home|garden|sportsmen|outdoor|motorcycle|auto|car|boat|craft|outdoor adventure|travel) (?:and [a-z]+ )?(?:show|expo|convention|fair)|street festival|community fair|(?<!job )expo\b|comic ?con|fan expo|women[’']s show"),
)
OPPORTUNITY_TYPES = {kind for kind, _, _ in OPPORTUNITY_RULES}
OPPORTUNITY_STATUSES = {"organizer-invites", "review", "drive-through-visit"}
AUDIENCE_KEYWORDS = {
    "first responders": "first-responder emergency responders",
    "doctors": "physicians medical healthcare health care",
    "nurses": "nursing healthcare health care",
    "teachers": "educators teaching education",
    "post-secondary students": "postsecondary post secondary college university",
}

# Match a named audience, not a venue (e.g. "Durham College") or an incidental
# speaker. Curated listings and specialist calendars can supply explicit labels.
AUDIENCE_TERMS = {
    "first responders": r"(?:first|emergency) responders?|paramedics?|fire ?fighters?|police officers?|police (?:vs\.? (?:london )?|and |& )fire|emergency services",
    "doctors": r"physicians?|doctors?|surgeons?|family practitioners?",
    "nurses": r"nurses?|nurse practitioners?|nursing(?! (?:mothers?|students?))",
    "teachers": r"teachers?|educators?",
    "post-secondary students": r"(?:post ?secondary|college|university|undergraduate|graduate|nursing|medical) students?",
}
AUDIENCE_PATTERNS = {
    label: re.compile(
        rf"\b(?:for (?:all )?(?:{terms})|(?:{terms}) (?:s )?(?:annual )?"
        r"(?:conference|summit|symposium|expo|convention|networking|forum|training|"
        r"workshop|appreciation|career fair|career expo|job fair|orientation|open house))\b"
    )
    for label, terms in AUDIENCE_TERMS.items()
}
WINTER_HOLIDAY = re.compile(
    r"\b(?:christmas|xmas|hanukkah|chanukah|kwanzaa|yuletide|boxing day|"
    r"new years?|nye|winter ?fest(?:ival)?|winterlit|winter (?:break|carnival|village|"
    r"wonderland|wonders|wonderlearn festival|solstice|lights|light show|holidays?|(?:\w+ )?market)|"
    r"fire (?:and )?ice festival|"
    r"santa claus|holiday (?:markets?|fairs?|lights?)|tree lighting)\b"
)
WINTER_DATED = re.compile(
    r"\b(?:holidays?(?! inn\b)|santa|festive|(?:festival|fantasy|cavalcade) of lights|"
    r"(?:walk|drive) (?:through|thru) light(?:s| show))\b"
)
INTERESTS = (
    "halloween", "religion", "technology", "accessibility", "pets", "culture", "light-shows",
    "markets", "conventions", "seasonal", "orientation", "finance",
)
FAITH_FESTIVAL = re.compile(
    r"\b(?:durga ?puj[ao]|durgotsav|(?:saraswati|kali|lakshmi|ganesh|durga maa) (?:puj[ao]|pooja)|"
    r"diwali|deepavali|holi|navra?tri|janmashtami|maha shivratri|vaisakhi|baisakhi|gurpurab|"
    r"nagar kirtan|vesak|ramadan|ramzan|iftar|eid(?:ul)?|chand raat|hanukkah|chanukah|"
    r"passover|purim|rosh hashanah|yom kippur|sukkot|good friday|easter|holy week|"
    r"christmas (?:eve )?(?:carols|mass|service|worship)|nativity)\b"
)
FAITH_GATHERING = re.compile(
    r"\b(?:inter ?faith|multi ?faith|religio(?:n|us)|faith based|faith (?:festival|gathering|conference)|"
    r"worship|prayer(?:s)?|bible study|torah|quran|shabbat|puj[ao]|pooja|kirtan|aarti|"
    r"temple festival|church (?:service|picnic|fair|festival)|mosque open house|"
    r"(?:christian|catholic|muslim|islamic|jewish|hindu|sikh|buddhist|jain|bahai) "
    r"(?:(?:community|spirit|youth|cultural) )?(?:convention|conference|gathering|festival|"
    r"celebration|service|mass|expo|summit|retreat|gala|mela|fair))\b"
)
SHOWCASE = re.compile(
    r"\b(?:conferences?|summits?|showcases?|conventions?|expos?|exhibitions?|forums?|trade shows?|"
    r"symposi(?:um|a)|hackathons?|demo day|festivals?|fairs?|networking|events?|week)\b"
)
TECH_TOPIC = re.compile(
    r"\b(?:tech|technology|technologies|assistive tech|innovation|ai|artificial intelligence|"
    r"machine learning|data science|software|robotics|cyber ?security|digital health|"
    r"virtual reality|fintech|open banking|signal processing|computing|stem|hackathons?)\b"
)
ACCESS_TOPIC = re.compile(
    r"\b(?:accessibility(?! (?:details|information|requests|accommodations))|disabilit(?:y|ies)|"
    r"disabled|assistive (?:tech|technology|technologies|devices)|"
    r"accessible (?:design|technology|living|program|transit|housing|transportation|workplaces?)|"
    r"adaptive (?:sports?|equipment|concert|technology)|para ?sports?|paralympic|"
    r"neurodiver(?:sity|gent)|autism|autistic|deaf|hard of hearing|low vision|"
    r"visual impairments?|blindness|guide dogs?|dog guides?|wheelchair (?:sports?|basketball))\b"
)
TOPIC_PATTERNS = {
    # Use financial phrases for ambiguous terms such as credit, capital and banks.
    "finance": (
        r"finances?|financing|financial(?! district)|money|fin ?tech|banking|bank accounts?|credit unions?|"
        r"budgets?|budgeting|savings|saving (?:for|and investing)|cost saving|cost of living|"
        r"tax(?:es|ation)?|income (?:benefits?|support|planning)|cash flow|debt|loans?|mortgages?|"
        r"credit (?:scores?|reports?|cards?|history|ratings?|counselling)|build(?:ing)? (?:your )?credit|"
        r"investing(?! in (?:yourself|people|our community))|investors?|investments?|stock markets?|"
        r"capital markets?|venture capital|real capital (?:forum|conference|20[0-9]{2})|angel (?:funding|networks?)|"
        r"(?:startup|business|seed) funding|raising capital|wealth (?:management|building|planning)|"
        r"(?:re)?insurance|estate planning|retirement (?:planning|income|savings)|retiring with a plan|"
        r"pensions?|canada pension plan|old age security|cpp information|osap|rrsps?|resps?|tfsas?|fhsas?|"
        r"financially secure|litteratie financiere|gestion de l argent|epargne|impots?|placements financiers"
    ),
    "halloween": r"halloween|tr(?:ick|unk) or treat|pumpkin ?fest(?:ival)?|pumpkin parade|haunted (?:trail|walk|forest|house)",
    "pets": r"(?:pets?|dogs?|cats?|reptiles?|animals?) (?:adoption|shows?|expo|festival|convention|fair|training|rescue|assisted)|"
            r"therapy dogs?|dog guides?|guide dogs?|pawsitively pets|pet care|pet friendly (?:market|festival)|veterinary conference",
    "culture": r"cultures?|cultural|multicultural|heritage month|black history month|(?:lunar|chinese) new year|"
               r"kwanzaa|pow ?wow|caribana|(?:latin|caribbean|south asian|indigenous|italian|greek|filipino) festival",
    "light-shows": r"lights? (?:shows?|festivals?|displays?|trails?|experience)|(?:fantasy|festival|cavalcade) of lights|"
                   r"(?:holiday|winter|christmas) lights|winterlit|tree lighting|(?:drive|walk) (?:through|thru) lights?",
    "markets": r"(?<!job )(?<!housing )(?<!stock )(?<!capital )(?<!labour )(?<!financial )markets?(?! (?:research|trends|analysis))|"
               r"bazaars?|craft fairs?|vendor fairs?",
    "conventions": r"conventions?(?! cent(?:re|er))|expos?|trade shows?|comic ?con|comicon|auto ?show|"
                   r"(?:home|boat|sportsmen s|motorcycle|powersport) (?:super)?show|conference and exhibition",
    "seasonal": r"(?:fall|autumn|spring|summer) (?:market|fair|festival)|family day|march break",
}
TOPIC_PATTERNS = {label: re.compile(rf"\b(?:{pattern})\b") for label, pattern in TOPIC_PATTERNS.items()}


def winter_holiday(title, month):
    if 4 <= month <= 9:
        return False
    if re.search(r"\b(?:closed|closures?|reduced hours|tree drop off)\b", title):
        return False
    if re.fullmatch(r"(?:christmas|new year(?: s|s)?|boxing) (?:day|eve)", title):
        return False  # Holiday placeholders on municipal calendars.
    return bool(WINTER_HOLIDAY.search(title) or (month in (11, 12, 1, 2) and WINTER_DATED.search(title)))


def clean(value, limit=500):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def normalized(value):
    folded = unicodedata.normalize("NFKD", value)
    return " ".join(re.findall(r"[a-z0-9]+", folded.casefold().encode("ascii", "ignore").decode()))


CITIES = {normalized(city): (region, city) for region, cities in REGIONS.items() for city in cities}


def website(value):
    value = clean(value, 1800)
    try:
        parsed = urlsplit(value)
        if parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None:
            return value
    except ValueError:
        pass
    return ""


def public_contacts(values, fallback_url):
    if not isinstance(values, list):
        return []
    contacts = []
    for raw in values[:8]:
        if not isinstance(raw, dict):
            continue
        contact = {
            "name": clean(raw.get("name"), 100),
            "role": clean(raw.get("role"), 100),
            "email": clean(raw.get("email"), 200).removeprefix("mailto:"),
            "phone": clean(raw.get("phone"), 60).removeprefix("tel:"),
            "url": website(raw.get("url")) or fallback_url,
        }
        if not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+", contact["email"]):
            contact["email"] = ""
        if not re.fullmatch(r"[+0-9(). /xext#-]+", contact["phone"], re.I):
            contact["phone"] = ""
        if any(contact[key] for key in ("name", "role", "email", "phone")) and contact not in contacts:
            contacts.append(contact)
    return contacts


def parse_time(value):
    if not isinstance(value, str):
        raise ValueError("Missing event date")
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time.min, TORONTO), True
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=TORONTO)
    return parsed.astimezone(TORONTO), False


def source_accessibility(event, text):
    signal = event.get("accessibility")
    if signal is True or (isinstance(signal, list) and any(signal)):
        return True
    return any(
        not NEGATION.search(text[max(0, match.start() - 24):match.start()])
        and not re.match(r"\s+(?:is |are )?(?:unavailable|not available)\b", text[match.end():], re.I)
        for match in ACCESSIBILITY.finditer(text)
    )


def classify(event, source, title):
    raw_categories = event.get("category", "")
    if isinstance(raw_categories, list):
        raw_categories = " ".join(clean(category, 80) for category in raw_categories)
    raw_categories = clean(raw_categories, 300).lower()
    tags = event.get("tags") or []
    raw_tags = " ".join(clean(tag, 80) for tag in tags) if isinstance(tags, list) else clean(tags, 300)
    raw_tags = raw_tags.lower()
    signals = f"{title} {raw_categories} {raw_tags}".lower()
    seasonal = event.get("seasonal") is True or bool(re.search(CATEGORY_PATTERNS["seasonal"], signals))
    for segment in (raw_categories, raw_tags, title.lower(), clean(source.get("category")).lower()):
        if segment in CATEGORY_PATTERNS:
            return segment, seasonal
        for category, pattern in CATEGORY_PATTERNS.items():
            if re.search(rf"\b(?:{pattern})\b", segment):
                return category, seasonal
    return "other", seasonal


def event_opportunity(raw, source, title, category, link):
    curated = raw.get("opportunity")
    if source.get("kind") in TRUSTED_LEADS and isinstance(curated, dict):
        opportunity_type = curated.get("type")
        status = curated.get("status")
        if opportunity_type in OPPORTUNITY_TYPES and status in OPPORTUNITY_STATUSES:
            detail = clean(curated.get("detail"), 360)
            label = clean(curated.get("label"), 80)
            return {"type": opportunity_type, "status": status, "label": label,
                    "detail": detail, "actionUrl": website(curated.get("actionUrl")) or link}

    # These are small social walks whose host explicitly rules out pitches.
    if source.get("id") == "luma-exp-city":
        return None
    if re.search(r"\bcareer fair prep\b", title, re.I):
        return None
    is_program = re.search(r"\b(?:storytimes?|story time|classes?|camps?|workshops?)\b", title, re.I)
    at_library = re.search(r"\blibrar(?:y|ies)\b", source.get("name", ""), re.I)
    public_show = re.search(r"\b(?:fair|market|festival|parade|expo|convention)\b", title, re.I)
    restricted = re.search(r"\(for (?:newcomer|registered|school|library|[a-z]+ seniors?)|\bprivate event\b", title, re.I)
    if at_library and re.search(r"\bscience fair(?: how to| prep| workshop| registration)?\b", title, re.I):
        return None
    if restricted or (is_program and (category == "family" or at_library)) or (at_library and not public_show):
        return None
    name = normalized(title)
    suggested = source.get("opportunityType")
    if not suggested and (re.search(r"\b(?:startup pitch events?|\w+hacks build your startup)\b", name)
                          or (source.get("id") == "luma-dsi" and "talent showcase" in name)):
        suggested = "tech-accessibility"
    if not suggested and SHOWCASE.search(name):
        if TECH_TOPIC.search(name) or ACCESS_TOPIC.search(name):
            suggested = "tech-accessibility"
        elif FAITH_FESTIVAL.search(name) or FAITH_GATHERING.search(name):
            suggested = "cultural-festivals"
    # A finance workshop or tax clinic is a calendar listing. A conference
    # can be a lead to review, without implying that exhibitor space is open.
    if (not suggested and not is_program and not at_library
            and TOPIC_PATTERNS["finance"].search(name)
            and (re.search(r"\b(?:conferences?|summits?|conventions?|expos?|trade shows?)\b", name)
                 or (source.get("id") == "metro-toronto-convention-centre"
                     and re.fullmatch(r"real capital 20[0-9]{2}", name)))):
        suggested = "public-expos"
    for kind, label, pattern in OPPORTUNITY_RULES:
        if suggested == kind or re.search(rf"\b(?:{pattern})\b", title, re.I):
            return {
                "type": kind, "status": "review", "label": label,
                "detail": "Review the organizer’s event page for participation options.",
                "actionUrl": link,
            }
    return None


def set_audiences(event, labels):
    if not isinstance(labels, list):
        return
    audiences = [label for label in AUDIENCE_KEYWORDS if label in labels]
    if audiences:
        event["audiences"] = audiences
        event["audienceKeywords"] = " ".join(f"{label} {AUDIENCE_KEYWORDS[label]}" for label in audiences)


def set_interests(event, labels):
    event["interests"] = [label for label in INTERESTS if label in labels]
    if "seasonal" in event["interests"]:
        event["seasonal"] = True


def label_focus(event, declared):
    title = normalized(event["title"])
    labels = declared.get("audiences")
    inferred = [label for label, pattern in AUDIENCE_PATTERNS.items() if pattern.search(title)]
    set_audiences(event, (labels if isinstance(labels, list) else []) + inferred)
    if declared.get("winterHoliday") is True or winter_holiday(title, int(event["localStartDay"][5:7])):
        event.update(winterHoliday=True, seasonal=True)
    # Use event topics, never the venue name or an accessibility accommodation.
    # Composite opportunity types cannot tell us which of their topics applies.
    interests = {label for label, pattern in TOPIC_PATTERNS.items() if pattern.search(title)}
    if event.get("campus") and re.search(
        r"\b(?:frosh|phrosh|frost week|orientation|o week|welcome (?:back|yu|booth)|welcome (?:back |winter )?(?:days?|week)|"
        r"(?:fall|winter|campus|student) welcome|week of welcome|welcome to (?:campus|college|university))\b",
        title,
    ):
        interests.add("orientation")
    explicit = declared.get("interests")
    if isinstance(explicit, list):
        interests.update(label for label in INTERESTS if label in explicit)
    kind = (event.get("opportunity") or {}).get("type")
    if kind == "halloween":
        interests.add("halloween")
    if kind == "pet-shows":
        interests.add("pets")
    if kind == "cultural-festivals":
        interests.add("culture")
    if FAITH_FESTIVAL.search(title):
        interests.update(("religion", "culture", "seasonal"))
    if FAITH_GATHERING.search(title):
        interests.add("religion")
    if ACCESS_TOPIC.search(title):
        interests.add("accessibility")
    if (event.get("sourceId") == "techto" or "assistive tech" in title
            or re.search(r"\b(?:startup pitch events?|\w+hacks build your startup)\b", title)
            or (TECH_TOPIC.search(title) and (SHOWCASE.search(title) or kind == "tech-accessibility"))):
        interests.add("technology")
    if ("halloween" in interests or event.get("seasonal") or event.get("category") == "seasonal"
            or kind == "holiday-markets"):
        interests.add("seasonal")
    set_interests(event, interests)


def event_record(raw, source, start_day, end_day):
    title = clean(raw.get("title"), 240)
    link = website(raw.get("url")) or website(source.get("pageUrl") or source.get("site") or source["url"])
    if not title or not link:
        return None
    if source.get("discoveryPlatform") == "Luma" and re.search(r"\binterest list$", title, re.I):
        return None
    try:
        begins, date_only = parse_time(raw.get("start"))
    except (ValueError, OverflowError):
        return None
    ends = None
    try:
        ends, _ = parse_time(raw.get("end"))
        if ends <= begins:
            ends = None
    except (ValueError, OverflowError):
        pass
    all_day = date_only or raw.get("allDay") is True
    local_end = ends.date() if ends else begins.date()
    if ends and all_day:
        local_end -= timedelta(days=1)
    elif ends and ends.time() == time.min:
        local_end -= timedelta(days=1)
    if local_end < start_day or begins.date() >= end_day:
        return None

    published_region = raw.get("region") if source.get("kind") == "curated" else None
    region = published_region if published_region in REGIONS else source["region"]
    municipality = clean(raw.get("municipality"), 80)
    if not municipality and source.get("preferVenueCity"):
        venue_parts = clean(raw.get("venue"), 500).split(",")
        municipality = next((part.strip() for part in reversed(venue_parts) if normalized(part) in CITIES), "")
    short_city = re.sub(r"^(?:city|town|township) of ", "", municipality, flags=re.I)
    city_key = normalized(re.sub(r"[, ]+(?:ON|Ontario)(?:[, ]+Canada)?$", "", short_city, flags=re.I))
    if city_key in CITIES:
        region, municipality = CITIES[city_key]
    elif source.get("requireKnownCity") or (
        not published_region and city_key and city_key not in {"online", "virtual", "gta", "greater toronto area"}
    ):
        return None
    else:
        municipality = clean(source.get("municipality"), 80)

    venue = clean(raw.get("venue"), 160)
    if venue == "None":
        venue = ""
    category, seasonal = classify(raw, source, title)
    price = raw.get("price", "unknown")
    if price not in ("free", "paid", "unknown"):
        price = "unknown"
    access_text = f"{title}. {clean(raw.get('classificationText'), 2200)}. {clean(raw.get('description'), 400)}"
    start_value = begins.date().isoformat() if all_day else begins.isoformat(timespec="minutes")
    end_value = None
    if ends is not None:
        end_value = ends.date().isoformat() if all_day else ends.isoformat(timespec="minutes")
    external = clean(raw.get("externalId"), 200)
    # An organizer's venue correction must not invalidate a saved event.
    id_venue = (raw.get("originalVenue") or venue) if source.get("kind") == "curated" else venue
    id_parts = (source["id"], external, start_value) if external else (
        source["id"], normalized(title), start_value, normalized(id_venue)
    )
    public_source_url = website(source.get("pageUrl") or source.get("site") or source["url"]) or link
    contacts = public_contacts(raw.get("contacts"), link)
    for contact in public_contacts(source.get("contacts"), public_source_url):
        if contact not in contacts and len(contacts) < 8:
            contacts.append(contact)
    result = {
        "id": sha256("\x1f".join(id_parts).encode()).hexdigest()[:24],
        "title": title, "start": start_value, "end": end_value, "allDay": all_day,
        "localStartDay": begins.date().isoformat(), "localEndDay": local_end.isoformat(),
        "region": region, "municipality": municipality, "venue": venue, "url": link,
        "source": source["name"], "sourceId": source["id"], "sourceUrl": public_source_url,
        "category": category,
        "price": price, "opportunity": event_opportunity(raw, source, title, category, link),
        "accessibility": source_accessibility(raw, access_text), "seasonal": seasonal,
        "description": clean(raw.get("description"), 360) if source.get("descriptionAllowed") else "",
    }
    if count := reported_count(raw):
        result["attendance"] = count
    if contacts:
        result["contacts"] = contacts
    declared = raw if source.get("kind") == "curated" else source
    if source.get("kind") in {"waterloo-university", "waterloo-colleges", "gta-campus", "hamilton-campus", "london-campus"}:
        declared = {**source, **{key: [*source.get(key, []), *raw.get(key, [])]
                                 for key in ("audiences", "interests")}}
    # Campus is a verified affiliation, distinct from a possible student audience.
    campus = clean(declared.get("campus") or source.get("campus"), 100)
    if source["id"] == "humber-ignite" and re.search(r"\bUofGH\b", title, re.I):
        campus = "University of Guelph-Humber"
    if campus:
        result["campus"] = campus
    label_focus(result, declared)
    label_actions(result, curated=source.get("kind") in TRUSTED_LEADS and bool(raw.get("opportunity")))
    platform = clean(raw.get("discoveryPlatform") or source.get("discoveryPlatform"), 30)
    if platform in {"Bluesky", "Luma", "Mastodon", "Meetup", "Facebook", "Eventbrite"}:
        result["discoveryPlatform"] = platform
        result["discoveryUrl"] = website(raw.get("discoveryUrl")) or link
    return result


def event_key(event):
    return (
        normalized(event["title"]), event["start"], event["region"],
        normalized(event["municipality"]), normalized(event["venue"]),
    )


def visible_source(source):
    details = {key: source[key] for key in ("id", "name", "region", "municipality", "attribution", "licenseUrl")
               if key in source}
    details["url"] = website(source.get("pageUrl") or source.get("site") or source["url"])
    return details


def read_file(path, fallback):
    if not path.exists():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def write_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(path)


def write_digest_snapshots(path, events, now):
    timestamp = now.isoformat(timespec="seconds")
    fields = ("id", "title", "start", "end", "allDay", "localStartDay", "localEndDay", "region",
              "municipality", "venue", "url", "source", "sourceUrl", "category", "price", "description",
              "accessibility", "seasonal", "winterHoliday", "interests", "audiences", "audienceKeywords", "campus",
              "opportunity", "contacts", "attendance",
              "discoveryPlatform", "discoveryUrl", "discoveredAt")
    candidates = [
        {key: event[key] for key in fields if key in event}
        for event in events if event.get("discoveredAt")
    ]
    for suffix, days in (("", 4), ("-weekly", 10), ("-monthly", 35)):
        cutoff = (now - timedelta(days=days)).isoformat(timespec="seconds")
        eligible = [event for event in candidates if event["discoveredAt"] >= cutoff]
        output = path.with_name(f"{path.stem}{suffix}{path.suffix}")
        write_file(output, {"updatedAt": timestamp, "events": eligible})


def collect(source, today, until):
    try:
        is_curated = source.get("kind") == "curated"
        max_days = 366 if is_curated else source.get("windowDays")
        event_until = today + timedelta(days=max_days) if max_days else until
        rows = source["events"] if is_curated else fetch_source(source, today, event_until)
        events = [record for row in rows if (record := event_record(row, source, today, event_until))]
        return source, events, None
    except Exception as error:
        return source, [], f"{type(error).__name__}: {clean(str(error), 240)}"


def checked_today(details, today):
    if details.get("status") != "ok":
        return False
    try:
        checked = datetime.fromisoformat(details["lastSuccessAt"])
        return checked.tzinfo is not None and checked.astimezone(TORONTO).date() == today
    except (KeyError, TypeError, ValueError):
        return False


def collect_with_backup(source, today, until, earlier, last_check):
    """Use an alternative published calendar only if it returns usable data."""
    if os.environ.get("GTA_REGIONAL_READER") == "1":
        from regional_calendar import REGIONAL_IDS
        if source["id"] in REGIONAL_IDS:
            regional, events, issue = collect(dict(source, _regional=True), today, until)
            if not issue and events:
                print(f"{source['id']}: verified {len(events)} listings on the regional reader.")
                regional["reader"] = "regional"
                return regional, events, None
            print(f"{source['id']}: {issue or 'No regional records'}. Checking the publisher directly.")
    original, rows, error = collect(dict(source), today, until)
    if not error:
        return original, rows, None
    alternatives = []
    if source["id"] == "credit-valley-terra-cotta":
        venue = "https://www.inthehills.ca/venue/terra-cotta-conservation-area/"
        alternatives.append(dict(source, kind="jsonld", name="Terra Cotta Conservation Area · In The Hills",
                                 url=venue, pageUrl=venue, backup="In The Hills venue calendar"))
        alternatives.append(dict(source, kind="terra-cotta-mygta", _previous=earlier,
                                 backup="myGTA · Terra Cotta listings"))
    elif source["id"] == "conservation-halton":
        alternatives.append(dict(source, kind="halton-monthly", backup="Conservation Halton monthly calendar"))
    elif source["id"] == "halton-region":
        alternatives.append(dict(source, kind="halton-calendar", url="https://www.halton.ca/googlesitemap.xml",
                                 _previous=earlier, _previousAt=last_check.get("lastSuccessAt"),
                                 backup="Halton Region event pages"))
    for alternate in alternatives:
        verified, events, second_error = collect(alternate, today, until)
        if not second_error and events:
            print(f"{source['id']}: {error}. Recovered {len(events)} listings via {alternate['backup']}.")
            return verified, events, None
        error += f". {alternate['backup']}: {second_error or 'no verifiable events'}"
    return original, rows, error


def refresh(registry, output, digest_output, now, window_days, retry_missed=False, directory=None):
    today = now.astimezone(TORONTO).date()
    until = today + timedelta(days=window_days)
    timestamp = now.isoformat(timespec="seconds")
    previous = read_file(output, {})
    previous_events = previous.get("events", [])
    old_ids = {event["id"]: event for event in previous_events}
    old_keys = {event_key(event): event for event in previous_events}
    old_status = {source["id"]: source for source in previous.get("sources", [])}
    initial = not previous.get("updatedAt")
    could_be_new = None if initial else timestamp

    by_source = {}
    for item in previous_events:
        by_source.setdefault(item["sourceId"], []).append(item)

    def reuse(source):
        return retry_missed and source.get("kind") != "curated" and checked_today(old_status.get(source["id"], {}), today)

    def read_source(source):
        old = old_status.get(source["id"], {})
        earlier = by_source.get(source["id"], [])
        if reuse(source):
            return source, earlier, None
        return collect_with_backup(source, today, until, earlier, old)

    calendars = [s for s in registry if s.get("kind") != "curated"]
    if calendars and all(reuse(s) for s in calendars):
        print("All calendars already checked successfully today. No work required.")
        return previous
    refreshed = 0
    chosen = {}
    status = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        for source, rows, error in executor.map(read_source, registry):
            details = visible_source(source)
            old = old_status.get(source["id"], {})
            if reuse(source):
                details = dict(old)
            elif error:
                print(f"{source['id']}: {error}", file=sys.stderr)
                rows = [
                    event for event in previous_events
                    if event["sourceId"] == source["id"]
                    and event["localEndDay"] >= today.isoformat()
                    and event["localStartDay"] < (today + timedelta(days=source.get("windowDays", window_days))).isoformat()
                ]
                for row in rows:
                    if source.get("campus"):
                        row.setdefault("campus", source["campus"])
                    label_focus(row, row)
                    label_actions(row, curated=source.get("kind") in TRUSTED_LEADS)
                details.update(status="stale" if "lastSuccessAt" in old else "unavailable")
                if "lastSuccessAt" in old:
                    details["lastSuccessAt"] = old["lastSuccessAt"]
            else:
                if source.get("kind") != "curated":
                    refreshed += 1
                details.update(status="listed" if source.get("kind") == "curated" else "ok",
                               lastSuccessAt=source.get("checkedAt", timestamp))
            if not reuse(source):
                details["eventCount"] = len(rows)
                if source.get("reader") and not error:
                    details["reader"] = source["reader"]
                if source.get("backup"):
                    details["backup"] = source["backup"]
            status.append(details)
            for event in rows:
                key = event_key(event)
                prior = old_ids.get(event["id"]) or old_keys.get(key)
                if prior and source["id"] in {"credit-valley-terra-cotta", "halton-region", "conservation-halton", "uog-csa"} and prior["sourceId"] == source["id"]:
                    event["id"] = prior["id"]
                event["discoveredAt"] = prior.get("discoveredAt") if prior else could_be_new
                winner = chosen.get(key)
                if winner is None:
                    chosen[key] = event
                else:
                    if source.get("kind") == "curated":
                        winner, event = event, winner
                    if (event.get("attendance") and not winner.get("attendance")
                            and event.get("localEndDay") == winner.get("localEndDay")):
                        winner["attendance"] = {**event["attendance"], "sourceUrl": event["attendance"].get("sourceUrl") or event["url"]}
                    if event.get("campus"):
                        winner.setdefault("campus", event["campus"])
                    if event.get("audiences"):
                        set_audiences(winner, winner.get("audiences", []) + event["audiences"])
                    if event.get("winterHoliday"):
                        winner.update(winterHoliday=True, seasonal=True)
                    set_interests(winner, winner.get("interests", []) + event.get("interests", []))
                    if event.get("discoveryUrl") and not winner.get("discoveryUrl"):
                        winner.update(discoveryUrl=event["discoveryUrl"], discoveryPlatform=event["discoveryPlatform"])
                    chosen[key] = winner
    if not any(source["status"] == "ok" and not source["id"].startswith("lead-") for source in status):
        raise RuntimeError("Every source failed. The last public snapshot is retained.")
    if retry_missed and not refreshed:
        print("Recovery did not reach any additional calendars. Keeping the original publication time.")
        return previous
    unique = deduplicate(chosen.values(), normalized)
    unique = correct_performances(unique, today)
    events = sorted(unique, key=lambda event: (event["start"], event["region"], event["title"].casefold()))
    attach_attendance(events)
    if directory is not None:
        apply_directory(events, directory, public_contacts)
    event_counts = {region: sum(event["region"] == region for event in events) for region in REGIONS}
    envelope = {
        "generatedAt": timestamp, "updatedAt": timestamp, "events": events, "sources": status,
        "coverage": {"windowDays": window_days, "through": (until - timedelta(days=1)).isoformat(), "opportunityWindowDays": 366,
                     "regions": event_counts, "timeZone": "America/Toronto"},
    }

    write_digest_snapshots(digest_output, events, now)
    write_file(output, envelope)
    return envelope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=ROOT / "config/sources.json")
    parser.add_argument("--out", type=Path, default=ROOT / "site/data/events.json")
    parser.add_argument("--digest-out", type=Path, default=ROOT / "site/data/digest-events.json")
    parser.add_argument("--opportunities", type=Path, default=ROOT / "config/opportunities.json")
    parser.add_argument("--window-days", type=int, default=90, choices=range(1, 366), metavar="1–365")
    parser.add_argument("--retry-missed", action="store_true",
                        help="Only retry calendars without a successful check today in Toronto")
    parser.add_argument("--contacts", type=Path, default=ROOT / "config/contacts.json")
    parser.add_argument("--contacts-only", action="store_true",
                        help="Update published contacts without changing the calendar check times")
    args = parser.parse_args()
    directory = read_file(args.contacts, {})
    if args.contacts_only:
        previous = read_file(args.out, {})
        if not previous.get("updatedAt") or not previous.get("events"):
            parser.error("Contact updates require a prior calendar snapshot")
        apply_directory(previous["events"], directory, public_contacts)
        write_digest_snapshots(args.digest_out, previous["events"], datetime.fromisoformat(previous["updatedAt"]))
        write_file(args.out, previous)
        return
    sources = read_file(args.registry, [])
    curated = read_file(args.opportunities, {})
    for source in curated.get("sources", []):
        rows = [row for row in curated.get("events", []) if row.get("source") in (source["id"], source["name"])]
        if rows:
            source_region = source.get("region") or rows[0]["region"]
            sources.append({**source, "id": "lead-" + source["id"], "kind": "curated", "events": rows,
                            "region": source_region})
    ids = {source["id"] for source in sources}
    if not sources or len(ids) != len(sources) or any(source["region"] not in REGIONS for source in sources):
        parser.error("Registry must contain unique source IDs and valid regions.")
    result = refresh(sources, args.out, args.digest_out, datetime.now(timezone.utc), args.window_days, retry_missed=args.retry_missed, directory=directory)
    coverage = ", ".join(f"{name}: {count}" for name, count in result["coverage"]["regions"].items())
    calendar_checks = [source for source in result["sources"] if source["status"] != "listed"]
    active = sum(source["status"] == "ok" for source in calendar_checks)
    lead_count = sum(event["opportunity"] is not None for event in result["events"])
    print(f"{len(result['events'])} upcoming events ({coverage}), {lead_count} opportunities, "
          f"{active}/{len(calendar_checks)} calendar checks succeeded.")


if __name__ == "__main__":
    main()
