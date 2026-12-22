"""Waterloo academic calendars, affiliated colleges and WUSA's student calendar."""

import re
from datetime import datetime, timedelta
from urllib.parse import urlencode, urljoin, urlsplit

from event_sources import TORONTO, SourceError, _ical_rows, _tribe_rows, clean_text

SCHOOL_HOST = {"uwaterloo.ca"}
CITY = re.compile(r"\b(Waterloo|Kitchener|Cambridge|Guelph|Hamilton|Toronto|Mississauga|Brampton|Oakville)\s*,?\s+ON(?:TARIO)?\b", re.I)
SCHEDULE = re.compile(
    r"\w+, (\w+ \d+, \d{4})(?: (\d{1,2}:\d\d [ap]m))?"
    r"(?: - (?:(?:\w+, )?(\w+ \d+, \d{4}) ?)?(\d{1,2}:\d\d [ap]m)?)?"
    r"(?: E[SD]T.*| \(all day\))?$", re.I)
EVENT = re.compile(r'class="card__title">\s*<a href="(/[-a-zA-Z0-9_]+/events/[-a-zA-Z0-9_]+)">(.*?)</a>', re.S)
VENUE = re.compile(r'class="card__address">(.*?)</div>', re.S)
STUDENT = ["post-secondary students"]
CAREER = re.compile(r"\b(?:careers? day|(?:job|career|volunteer|employer) fair|recruitment|expo|showcase)\b", re.I)


def _schedule(label):
    match = SCHEDULE.fullmatch(label)
    if not match:
        return None
    day, start, last, end = match.groups()
    try:
        if not start:
            return (datetime.strptime(day, "%B %d, %Y").date(),
                    datetime.strptime(last or day, "%B %d, %Y").date() + timedelta(days=1))
        def local(d, t):
            return datetime.strptime(d + ' ' + t, "%B %d, %Y %I:%M %p").replace(tzinfo=TORONTO)
        return local(day, start), local(last or day, end) if end else None
    except ValueError:
        return None


def _cards(body, url):
    for block in body.split('class="card__date"')[1:]:
        link = EVENT.search(block)
        date = re.search(r'class="uw-date">(.*?)</span>', block, re.S)
        if not link or not date:
            continue
        dates = _schedule(clean_text(date[1], 140))
        if not dates:
            continue
        title = clean_text(link[2], 180)
        tag_end = block.partition('</article>')[0]
        text = clean_text(tag_end.split('class="card__content">')[-1].partition('class="card__tags"')[0], 700)
        yield dict(title=title, start=dates[0], end=dates[1], url=urljoin(url, link[1]),
                   description=text, audiences=STUDENT if "Current students" in tag_end else [])


def _directory(source, start, end, load):
    # Drupal's iCal export only includes the most recently edited nodes.
    # Traverse the dated card list for full coverage, using iCal for room details.
    base = source["url"]
    for page in range(10):
        url = base + "?" + urlencode({"date[value]": start.strftime("%m/%d/%Y"), "page": page})
        body = load(url, allowed_hosts=SCHOOL_HOST)[0].decode("utf-8", "replace")
        cards = list(_cards(body, base))
        if not cards:
            if "No events found using the current filter settings" in body:
                return
            raise SourceError("Waterloo events calendar structure changed")
        for row in cards:
            first = row['start']
            if (first.date() if isinstance(first, datetime) else first) < end:
                yield row
        if 'pager__link--next' not in body:
            return


def _academic(source, start, end, load):
    cards = list(_directory(source, start, end, load))
    if not cards:
        return
    locations = {}
    if len(cards) > 4:
        try:
            body = load(source["url"] + "/ical", allowed_hosts=SCHOOL_HOST)[0]
            for item in _ical_rows(body, source, start, end):
                if item.get("venue"):
                    locations[item['url'], item['start']] = clean_text(item['venue'], 230)
        except (SourceError, ValueError):
            pass
    details = {}
    failures = 0
    for row in cards:
        title, url = row["title"], row["url"]
        if re.search(r"\b(webinar|ski days?|bus trip|online only|virtual|deadline|cancelled|postponed)\b", title, re.I):
            continue
        if (source["id"] == "uw-career" and not CAREER.search(title)
                or re.match(r"preparing for", title, re.I)):
            continue
        if url.endswith("/math/events/faculty-math-job-fair"):
            continue  # Same fair is published with employer details in the career calendar.
        if title.startswith("Community Well-being Fruits and Veg Market"):
            continue  # WUSA lists the same markets with a venue, date and organizer.
        venue = locations.get((url, row['start']))
        if not venue and url not in details and len(details) < 15:
            try:
                page = load(url, allowed_hosts=SCHOOL_HOST)[0].decode("utf-8", "replace")
            except SourceError:
                failures += 1
                if failures >= 2:
                    # Preserve the last good source instead of publishing an empty school.
                    raise SourceError("Waterloo event detail pages unavailable")
                details[url] = ""
            else:
                failures = 0
                address = VENUE.search(page)
                details[url] = clean_text(address[1], 230).removeprefix("Location Address:").strip() if address else ""
        venue = venue or details.get(url) or ""
        city = CITY.search(venue)
        if city:
            row.update(venue=venue[:city.start()].rstrip(" ,"), municipality=city[1].title())
        elif "Soup Kitchen in Kitchener" in row['description']:
            row.update(venue="St. John's Soup Kitchen", municipality="Kitchener")
        else:
            continue
        if source['id'] == "uw-career":
            if url.endswith("/events/p4e-job-fair"):
                row["opportunity"] = dict(type="community-events", status="review",
                    label="Employer registration and sponsorship",
                    detail="Partnerships for Employment lists employer registration and sponsorship. Check booth costs, deadlines and remaining space.",
                    actionUrl="https://www.partners4employment.ca/fair-registration/")
                row["contacts"] = [
                    dict(name="Partnerships for Employment", role="Employer inquiries", url="https://www.partners4employment.ca/contact/"),
                    dict(name="Partnerships for Employment", role="Sponsorship", url="https://www.partners4employment.ca/sponsorship/")]
            else:
                row["opportunity"] = dict(type="community-events", status="review",
                    label="Check employer or organization eligibility",
                    detail="Ask the university which organizations may participate and whether registration is still open.",
                    actionUrl=url)
        if url.endswith("/events/tech-horizons-executive-forum"):
            row['interests'] = ['technology']
            row["opportunity"] = dict(type="tech-accessibility", status="review",
                label="Check forum registration", detail="Confirm executive forum eligibility and registration with WatSPEED.",
                actionUrl="https://techhorizons.uwaterloo.ca/")
        yield row


def _wusa(source, start, end):
    for item in _tribe_rows(source, start, end):
        venue = clean_text(item.get('venue'), 160)
        if not venue or item.get('online') or re.search(r"nominations?|deadline", item["title"], re.I):
            continue
        if not item.get("municipality") and not re.search(
                r"\b(SLC|CIF|E7|Hagey Hall|Waterloo|Campus|Student Life Centre|PAC|The Bomber)\b", venue, re.I):
            continue
        if "Welcome Week" in item.get("tags", []):
            item["interests"] = ["orientation"]
            item["contacts"] = [dict(name="WUSA", role="Local business partnerships",
                                     email="partnerships@wusa.ca", url="https://wusa.ca/welcomeweek/")]
            item["opportunity"] = dict(type="community-events", status="review",
                label="Partner with WUSA for Welcome Week",
                detail="WUSA invites local businesses to propose student offers. Confirm event eligibility and dates with its partnerships team.",
                actionUrl="https://wusa.ca/welcomeweek/")
        yield item


def waterloo_rows(source, window_start, window_end, load):
    if urlsplit(source["url"]).hostname == "wusa.ca":
        yield from _wusa(source, window_start, window_end)
    else:
        yield from _academic(source, window_start, window_end, load)
