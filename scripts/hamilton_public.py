"""City and tourism calendar cards, independent from the university feeds."""
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
import re
import time

from event_sources import SourceError, clean_text, web_url

_CITY = "www.hamilton.ca"
_TOURISM = "tourismhamilton.com"
_CITY_PATH = "/things-do/festivals-events/events-calendar"


def _listing(base, href, name, start, end, venue=""):
    url = web_url(href, base)
    title = clean_text(name, 180)
    if not url or not title or urlsplit(url).hostname != urlsplit(base).hostname:
        return
    # Both publishers show inclusive end dates. Normalized date-only ends are exclusive.
    if end and len(end) == 10:
        end = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    yield {"url": url, "externalId": urlsplit(url).path, "title": title, "start": start,
           "end": end, "venue": clean_text(venue, 160)}


def _municipal(body, base):
    for card in re.findall(r'<article class="node node--type-event[^"]*">(.*?)</article>', body, re.S):
        link = re.search(r'<a href="(/things-do/festivals-events/events-calendar/[^"]+)"', card)
        title = re.search(r'class="event--title">(.*?)</div>', card, re.S)
        times = re.findall(r'<time datetime="([^"]+)"', card)
        place = re.search(r'class="event--location">(.*?)</div>', card, re.S)
        if link and title and times and "Upcoming Events at Hamilton Civic Museums" not in title[1]:
            yield from _listing(base, link[1], title[1], times[0], times[1] if len(times) > 1 else None,
                                place[1] if place else "")


def _tourism(body, base):
    for card in body.split('<div class="block__info">')[1:]:
        line = re.search(r'<h4 [^>]*>\s*<a href="([^"]+/event/[^"]+)">(.*?)</a>', card, re.S)
        dates = re.search(r'class="block__date">([^<]+)<', card)
        if not line or not dates or "/event/long-term-exhibits-and-events/" in line[1]:
            continue
        try:
            days = [datetime.strptime(day.replace(",", "").strip(), "%B %d %Y").date().isoformat()
                    for day in dates[1].split(" to ")]
        except ValueError:
            continue
        partner = re.search(r'class="block__partner">([^<]+)<', card)
        for row in _listing(base, line[1], line[2], days[0], days[-1], partner[1] if partner else ""):
            # This edition's vendor page already points at applications for the next year.
            if row["externalId"] == "/event/hamilton-adventure-expo/" and days[0] == "2027-01-23":
                row["venue"] = "Ancaster Fairgrounds"
                row["description"] = "The 2027 vendor booths are sold out. The organizer accepts 2028 inquiries from outdoor and adventure businesses."
                row["contacts"] = [{"name": "Breton Kennedy", "email": "breton@hamiltonadventureexpo.com",
                                    "role": "Vendor inquiries for 2028 · 2027 sold out",
                                    "url": "https://hamiltonadventureexpo.com/become-a-vendor.html"}]
            yield row


def public_rows(source, window_start, window_end, load):
    host = urlsplit(source["url"]).hostname
    if host not in {_CITY, _TOURISM}:
        raise SourceError("Unrecognized Hamilton calendar")
    city = host == _CITY
    parser = _municipal if city else _tourism
    seen = set()
    for page in range(1, 21):
        if page == 1:
            url = source["url"]
        elif city:
            url = f"https://{_CITY}{_CITY_PATH}?page={page-1}"
        else:
            url = f"https://{_TOURISM}/events-calendar/page/{page}/"
        if page > 1:
            # Gentle sequential paging. The shared reader retries transient network errors.
            time.sleep(0.45)
        data, base = load(url, allowed_hosts={host})
        body = data.decode("utf-8", errors="replace")
        found = False
        for row in parser(body, base):
            key = (row["url"], row["start"])
            if key not in seen:
                found = True
                seen.add(key)
                yield row
        if not found:
            # Never overwrite a good snapshot with a truncated list. The refresh layer
            # retains the last verified records and retries failed calendars later today.
            raise SourceError(f"Hamilton calendar page {page} missing or repeated")
        marker = (f'href="?page={page}" title="Go to next page"' if city else
                  f'class="next page-numbers" href="/events-calendar/page/{page+1}/"')
        if marker not in body:
            break
