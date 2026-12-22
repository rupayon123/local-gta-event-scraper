"""Public U of G, employer and Central Student Association calendars."""
from datetime import date, datetime, timedelta
import json
import re
from urllib.parse import urljoin, urlsplit

from event_sources import SourceError, TORONTO, _tribe_rows, clean_text


def _campus(source, start, end):
    for row in _tribe_rows(source, start, end):
        title = clean_text(row['title'], 200)
        # Only local venues. Employer fairs are imported from the registration
        # calendar below, which includes both days instead of only day one.
        if (row.get('municipality') or '').strip().casefold() != 'guelph':
            continue
        if re.search(r'\b(?:virtual|online|experience guelph job fair)\b', title, re.I):
            continue
        # Skip the camp with a conflicting year in its published description.
        if 'AGG Camp Create' in title and 'March 19, 2026' in clean_text(row['description'], 1000):
            continue
        if 'arboretum' in (row.get('venue') or '').casefold():
            row['contacts'] = source.get('arboretumContacts', [])
        yield row


def _union_session(day, title, url, venue, clock, clubs):
    venue = clean_text(venue, 160)
    if not re.search(r'\b(?:Guelph|University Cent(?:re|er)|Gryphon|the Bullring)\b', venue, re.I):
        return
    row = dict(title=clean_text(title, 160), url=url, venue=venue, start=date.fromisoformat(day))
    times = re.findall(r'\b(\d{1,2})(?::(\d\d))?\s*([AP])M\b', clean_text(clock, 90), re.I)
    for key, (hour, minute, ap) in zip(('start', 'end'), times):
        hours = int(hour) % 12 + (12 if ap.lower() == 'p' else 0)
        row[key] = datetime.fromisoformat(day).replace(hour=hours, minute=int(minute or 0), tzinfo=TORONTO)
    if row.get('end') and row['end'] < row['start']:
        row['end'] += timedelta(days=1)
    if clubs:
        row['contacts'] = [dict(name='CSA Clubs', role='Club inquiries', email='csaclubs@uoguelph.ca',
                                url='https://csaonline.ca/services/csa-clubs/')]
    yield row


def _union(html, url):
    cards = re.findall(r'<li\b[^>]*class="csa-ev-item"[^>]*data-day="(\d{4}-\d\d-\d\d)"[^>]*>(.*?)</li>', html, re.S)
    if not cards and 'Nothing coming up' not in html:
        raise SourceError('No CSA calendar found')
    for day, card in cards:
        link = re.search(r'class="csa-ev-title">\s*<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', card, re.S)
        location = re.search(r'class="csa-ev-where">(.*?)</span>', card, re.S)
        clock = re.search(r'class="csa-ev-time">(.*?)</span>', card, re.S)
        if not link or not location:
            continue
        yield from _union_session(day, link[2], urljoin(url, link[1]), location[1],
                                  clock[1] if clock else '', 'CSA Clubs' in card)


def _union_calendar(url, start, end, load):
    try:
        body, resolved = load(url)
        return list(_union(body.decode('utf-8', errors='replace'), resolved))
    except (SourceError, ValueError):
        # The association's calendar also publishes a date-range JSON feed.
        # Both paths use the same title, local time and venue for stable saved IDs.
        body, _ = load(f'https://csaonline.ca/wp-json/csa/v1/events?from={start}&to={end}')
        return union_sessions(json.loads(body), url)


def union_sessions(sessions, url):
    if not isinstance(sessions, list) or not sessions:
        raise SourceError('No verifiable dates on the backup CSA calendar')
    rows = []
    for item in sessions:
        if not isinstance(item, dict) or not all(item.get(key) for key in ('day', 'title', 'url')):
            raise SourceError('Invalid CSA calendar response')
        rows.extend(_union_session(item['day'], item['title'], urljoin(url, item['url']),
                                   item.get('where'), item.get('time'), item.get('host') == 'CSA Clubs'))
    return rows


def _fairs(source, html, url):
    # Use only concretely dated entries on the employer's public calendar.
    if 'Job and Career Fairs' not in html:
        raise SourceError('Missing employer calendar')
    items = re.findall(r'<li\b[^>]*class="uofg-list-item[^"]*"[^>]*>(.*?)</li>', html, re.S)
    if not items:
        # The no-JavaScript response sometimes carries the fair list only
        # in the page's serialized content. Decode the JSON without executing it.
        for payload in re.findall(r'self\.__next_f\.push\((\[1,.*?\])\)\s*;?</script>', html, re.S):
            try:
                chunk = json.loads(payload)[1]
            except (IndexError, ValueError):
                continue
            if isinstance(chunk, str):
                items.extend(re.findall(r'<li\b[^>]*data-list-item-id="[^"]+"[^>]*>(.*?)</li>', chunk, re.S))
    if not items:
        raise SourceError("Employer calendar could not be read")
    for item in items:
        link = re.search(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', item, re.S)
        if not link:
            continue
        name = clean_text(link[2], 160)
        if not re.search(r'\b(?:fair|expo)\b', name, re.I) or re.search(r'\b(?:P4E|virtual|online)\b', name, re.I):
            continue
        text = clean_text(item[link.end():], 200)
        year = re.search(r',\s*(20\d\d)\b', text)
        dates = re.findall(r'\b([A-Z][a-z]+ \d{1,2})\b', text)
        if not dates or not year:
            continue
        action = urljoin(url, link[1])
        if urlsplit(action).hostname not in {'www.uoguelph.ca', 'experienceguelph.ca', 'www.eventcreate.com'}:
            continue
        for day in dates:
            try:
                start = datetime.strptime(day+' '+year[1], '%B %d %Y').date()
            except ValueError:
                continue
            detail = 'Check the employer page for registration fees, requirements and remaining space.'
            row = dict(title=name, url=action, start=start, venue='University of Guelph')
            session = source.get('verifiedSessions', {}).get(start.isoformat(), {})
            if session.get('title') == name:
                row.update(venue=session['venue'], price='paid')
                for key in ('start', 'end'):
                    row[key] = datetime.fromisoformat(f'{start}T{session[key]}').replace(tzinfo=TORONTO)
                detail = session['detail']
            row['opportunity'] = dict(type='community-events', status='organizer-invites',
                                      label='Employer registration', detail=detail, actionUrl=action)
            yield row


def guelph_rows(source, window_start, window_end, load):
    if source['id'] == 'uog-events':
        return _campus(source, window_start, window_end)
    if source['id'] == 'uog-csa':
        try:
            return _union_calendar(source['url'], window_start, window_end, load)
        except (SourceError, ValueError):
            from guelph_groups import csa_backup_rows
            rows = csa_backup_rows(window_start, window_end, load)
            source['backup'] = 'University of Guelph GryphLife · CSA and Clubs Office'
            return rows
    body, url = load(source['url'])
    html = body.decode('utf-8', errors='replace')
    return _fairs(source, html, url)
