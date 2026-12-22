"""Public Wilfrid Laurier and Conestoga events in Waterloo Region and Milton."""
from datetime import datetime, timedelta
import json
import re
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit

from event_sources import clean_text, SourceError, TORONTO

CITIES = ('Waterloo', 'Kitchener', 'Cambridge', 'Milton')
OUTSIDE = re.compile(r'\b(?:Brantford|Guelph|London|Ingersoll|Stratford|virtual|webinar|online|Zoom)\b', re.I)
STUDENTS = ['post-secondary students']


def _city(venue):
    if OUTSIDE.search(venue):
        return None
    if re.search(r'\b(?:Doon|DTK)\b', venue, re.I):
        return 'Kitchener'
    if re.search(r'\b(?:Conestoga Skilled Trades Campus|Reuter Drive|Fountain Street)\b', venue, re.I):
        return 'Cambridge'
    cities = [c for c in CITIES if re.search(rf'\b{c}\b', venue, re.I)]
    return cities[0] if len(cities) == 1 else None


def _laurier(body):
    events = json.loads(body)['events']
    if not isinstance(events, list):
        raise SourceError('Missing Laurier events')
    for event in events:
        title = clean_text(event.get('title'), 180)
        if re.search(r'\b(?:deadline|closed|last day|no classes|cancelled|virtual|webinar)\b', title, re.I):
            continue
        tags = set(event.get('filter1') or [])
        local = tags.intersection(CITIES)
        if not local:
            continue
        details = event.get('additionDetails') or []
        venue = ', '.join(dict.fromkeys(clean_text(item.get('text'), 120) for item in details
                                       if re.search(r'fa-(?:building|map-marker)', item.get('icon', ''))))
        if OUTSIDE.search(venue):
            continue
        # Multiple campuses can be eligible. The venue determines the event location.
        city = _city(venue)
        if not city and len(tags) == 1:
            city = next(iter(local))
        if not city:
            continue
        start = datetime.fromisoformat(event['startDate'])
        end = datetime.fromisoformat(event['endDate']) if event.get('endDate') else None
        if str(event.get('allDay')).lower() == 'true':
            # Laurier uses inclusive calendar days, typically ending at 23:59.
            start, end = start.date(), (end or start).date() + timedelta(days=1)
        cost = next((item.get('text', '') for item in details if 'fa-dollar' in item.get('icon', '')), '')
        price = 'free' if cost.strip().lower() == 'free' else 'paid' if re.search(r'\$\s*[1-9]', cost) else 'unknown'
        contact = event.get('contactDetails') or {}
        contacts, metadata = [], {}
        if any(contact.get(key) for key in ('email', 'phone', 'name')):
            contacts.append(dict(contact, role='Event inquiries', url=event['url']))
        for item in details:
            url = item.get('link') or ''
            if 'fa-ticket' in item.get('icon', '') and url.startswith('https://'):
                contacts.append(dict(name='Registration', role=clean_text(item.get('text'), 80), url=url))
                if urlsplit(url).hostname in {'eventbrite.ca', 'www.eventbrite.ca', 'www.eventbrite.com'}:
                    metadata.update(discoveryPlatform='Eventbrite', discoveryUrl=url)
        if 'Career Centre' in (event.get('filter5') or []) and re.search(r'\b(?:job expo|career fair)\b', title, re.I):
            employer_url = 'https://www.wlu.ca/information-for/community-members/employers/career-centre/on-campus.html'
            contacts.append(dict(name='Laurier Employer Relations', role='Employer inquiries',
                                 email='drams@wlu.ca', phone='548-889-3938', url=employer_url))
            metadata['opportunity'] = dict(type='community-events', status='review',
                label='Check employer participation',
                detail='Ask Employer Relations about recruiting at this event. Confirm availability and any fees before planning a visit.',
                actionUrl=employer_url)
        orientation = 'Orientation' in (event.get('filter5') or [])
        student_event = orientation or any('Student' in label for label in event.get('filter2') or [])
        if orientation and city == 'Waterloo':
            contacts.append(dict(name='Laurier Students’ Union', role='Waterloo general inquiries',
                                 phone='548-889-5583', url='https://www.yourstudentsunion.ca/club-events'))
        yield dict(title=title, start=start, end=end, url=event['url'], venue=venue,
                   municipality=city, price=price, contacts=contacts, externalId=event.get('id'),
                   description=event.get('description'), tags=event.get('filter3') or [],
                   audiences=STUDENTS if student_event else [], interests=['orientation'] if orientation else [], **metadata)


def _times(day, text):
    stamps = re.findall(r'\b(\d{1,2})(?::(\d\d))?\s*([ap])\.?m\.?', text, re.I)
    if not stamps:
        return day, None
    times = [datetime(day.year, day.month, day.day, int(hour) % 12 + (12 if period.lower() == 'p' else 0),
                      int(minutes or 0), tzinfo=TORONTO) for hour, minutes, period in stamps]
    return times[0], times[1] if len(times) > 1 else None


def _month(html, base):
    day = None
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', html, re.I | re.S):
        header = re.search(r'<th\b[^>]*>(.*?)</th>', row, re.I | re.S)
        if header:
            try:
                day = datetime.strptime(clean_text(header[1], 40), '%B %d, %Y').date()
            except ValueError:
                day = None
            continue
        fields = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.I | re.S)
        if not day or len(fields) != 3:
            continue
        time_label, title, venue = [clean_text(field, 200) for field in fields]
        link = re.search(r'href="([^"]+\.php)"', fields[1], re.I)
        if link:
            yield from college_event(day, time_label, title, venue, urljoin(base, link[1]))


def college_event(day, time_label, title, venue, url):
    city = _city(venue)
    # Mixed "various campuses" schedules require a private student login.
    if not city:
        return
    start, end = _times(day, time_label)
    contacts = []
    if title.lower() == 'discover night':
        contacts.append(dict(name='Conestoga Tours', role='Discover Night inquiries',
                             email='tours@conestogac.on.ca',
                             url='https://www.conestogac.on.ca/visit-us/open-house-events#discover-night'))
    yield dict(title=title, start=start, end=end, venue=venue, municipality=city, contacts=contacts,
               url=url, audiences=STUDENTS if 'orientation' in title.lower() else [])


def _college_page(url, load):
    # The event index and each archive publish the same HTML at index.php.
    # Retry transport failures only, without retrying HTTP refusals.
    try:
        return load(url)
    except SourceError as exc:
        if not isinstance(exc.__cause__, OSError) or isinstance(exc.__cause__, HTTPError):
            raise
        try:
            return load(urljoin(url, 'index.php'))
        except SourceError as retry:
            reason = type(getattr(retry.__cause__, 'reason', retry.__cause__)).__name__ if retry.__cause__ else str(retry)
            raise SourceError(f'Conestoga calendar {urlsplit(url).path} unavailable ({reason})') from retry


def _college(body, base, start, end, load):
    links = set(re.findall(r'href="(https://blogs1\.conestogac\.on\.ca/events/\d{4}/\d\d/)"',
                           body.decode('utf-8', 'replace')))
    if not links:
        raise SourceError('Conestoga monthly event archives missing')
    month = start.replace(day=1)
    while month < end:
        url = f"{base.rstrip('/')}/{month:%Y/%m}/"
        if url in links:
            page, resolved = _college_page(url, load)
            yield from _month(page.decode('utf-8', 'replace'), resolved)
        month = (month + timedelta(days=32)).replace(day=1)


def _student_union(body, base):
    text = body.decode('utf-8', 'replace')
    if 'There are no upcoming events' in text:
        return
    parsed = False
    for card in re.split(r'class="[^"]*\bevent_item\b[^"]*"', text)[1:]:
        def field(key):
            match = re.search(r'<(\w+)\s+[^>]*class="[^"]*\bmsl_event_' + key +
                              r'\b[^"]*"[^>]*>(.*?)</\1>', card, re.I | re.S)
            return clean_text(match[2], 180) if match else ''
        venue, title, when = field('location'), field('name'), field('time')
        link = re.search(r'href="([^"]*/(?:ents/)?event/\d+/?)"', card)
        when = re.sub(r'(?<=\d)(st|nd|rd|th)\b', '', when, flags=re.I)
        stamp = re.search(r'\b(\d\d? [A-Za-z]+,? \d{4}|[A-Za-z]+ \d\d?,? \d{4})\b', when)
        if not link or not stamp or not title:
            continue
        for fmt in ('%d %B %Y', '%B %d %Y', '%d %b %Y', '%b %d %Y'):
            try:
                day = datetime.strptime(stamp[1].replace(',', ''), fmt).date()
                break
            except ValueError:
                continue
        else:
            continue
        parsed = True
        city = _city(venue)
        if city:
            start, end = _times(day, when)
            yield dict(title=title, url=urljoin(base, link[1]), start=start, end=end,
                       venue=venue, municipality=city, audiences=STUDENTS)
    if not parsed:
        raise SourceError('Conestoga student activity listings changed')


def waterloo_college_rows(source, window_start, window_end, load):
    if source['url'] == 'https://blogs1.conestogac.on.ca/events/':
        body, _ = _college_page(source['url'], load)
        yield from _college(body, source['url'], window_start, window_end, load)
        return
    body, base = load(source['url'])
    host = urlsplit(base).hostname
    if host == 'events.wlu.ca':
        yield from _laurier(body)
    elif host == 'www.conestogastudents.com':
        yield from _student_union(body, base)
    else:
        raise SourceError('Unrecognized Waterloo campus calendar')
