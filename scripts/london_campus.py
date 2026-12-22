"""London campus listings from Western's public event hub and Fanshawe Student Union."""
from datetime import datetime, timedelta
import json
import re
from urllib.parse import urljoin

from event_sources import SourceError, _ical_rows, clean_text

OFFSITE = re.compile(r'\b(?:online|zoom|virtual|webinar|windsor|sarnia|toronto|ottawa|tbd|multi-access|hybrid)\b', re.I)
CLOSED = re.compile(r'\b(?:deadline|no classes|cancelled|canceled|postponed|webinar|virtual|online)\b', re.I)


def _western(data):
    events = json.loads(data).get('events')
    if not isinstance(events, list):
        raise SourceError('Western campus calendar unavailable')
    for item in events:
        details = item.get('additionDetails') or []
        venue = next((clean_text(x.get('text'), 160) for x in details if 'fa-map-marker' in x.get('icon', '')), '')
        title = clean_text(item.get('title'), 180)
        link = item.get('url') or ''
        if not venue or OFFSITE.search(venue) or CLOSED.search(title) or not link.startswith('https://www.uwo.ca/events/'):
            continue
        start = datetime.fromisoformat(item['startDate'])
        end = datetime.fromisoformat(item['endDate']) if item.get('endDate') else None
        if str(item.get('allDay')).lower() == 'true':
            start, end = start.date(), (end or start).date() + timedelta(days=1)
        contact = item.get('contactDetails') or {}
        contacts = []
        if any(contact.get(field) for field in ('email', 'phone', 'name')):
            contacts.append(dict(name=contact.get('name') or next(iter(item.get('filter5') or []), ''),
                                 email=contact.get('email'), phone=contact.get('phone'),
                                 role='Event inquiries', url=link))
        free = any('fa-ticket' in x.get('icon', '') and re.match(r'free\b', x.get('text', ''), re.I)
                   for x in details)
        students = any('Students' in group for group in item.get('filter4') or [])
        yield dict(title=title, url=link, venue=venue, start=start, end=end, externalId=item.get('id'),
                   contacts=contacts, price='free' if free else 'unknown', tags=item.get('filter1') or [],
                   description=item.get('description'), audiences=['post-secondary students'] if students else [])


def _fanshawe(source, start, end, load):
    # The iCalendar feed has exact times but omits campus names. Match its links
    # to the site's London cards to exclude listings held at regional campuses.
    page = load(source['pageUrl'])[0].decode('utf-8', 'replace')
    if 'conbix__filter-active' not in page:
        raise SourceError('Fanshawe Student Union campus listing unavailable')
    london = set()
    for card in page.split('col-xl-4 col-lg-6 mb-30 ')[1:]:
        if 'LondonCampus' not in card.split('"', 1)[0].split():
            continue
        link = re.search(r'href="(eventInfo/[A-Za-z0-9_-]+)"', card)
        if link:
            london.add(urljoin(source['pageUrl'], link[1]))
    yield from london_ical(source, start, end, load(source['url'])[0], london)


def london_ical(source, start, end, content, london):
    for event in _ical_rows(content, source, start, end):
        link = str(event['url'] or '')
        if link not in london:
            continue
        if re.search(r'\b(?:orientation|frosh|welcome-week)\b', link, re.I):
            event['interests'] = ['orientation']
        if re.search(r'\bPrice:\s*Free\b', str(event['description']), re.I):
            event['price'] = 'free'
        yield event


def london_rows(source, window_start, window_end, load):
    if source['id'] == 'western-university-campus':
        yield from _western(load(source['url'])[0])
    elif source['id'] == 'fanshawe-student-union':
        yield from _fanshawe(source, window_start, window_end, load)
    else:
        raise SourceError('Unknown London campus calendar')
