"""Public student association calendars and George Brown's Drupal event cards."""
import re
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlsplit

from event_sources import TORONTO, SourceError, _ical_rows, _jsonld_parse, _tribe_rows, clean_text


def _george_brown(body, url):
    # The second timestamp is rendered as local time with a spurious UTC suffix.
    for block in body.decode(errors='replace').split('class="description-wrapper"')[1:]:
        dates = re.findall(r'<time datetime="([0-9T:-]+)Z?"', block)
        link = re.search(r'<a href="(/event/[^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not dates or not link:
            continue
        start = datetime.fromisoformat(dates[0])
        # Drupal mixes UTC and local values within the same list, so the
        # visible time printed alongside the first date is authoritative.
        clock = re.search(r'(\d{1,2}):(\d\d) ([ap])\.m\.', block)
        if clock:
            start = start.replace(hour=int(clock[1]) % 12 + (12 if clock[3] == 'p' else 0),
                                  minute=int(clock[2]))
        desc = re.search(r'views-field-field-description"[^>]*>\s*<div[^>]*>(.*?)</div>', block, re.S)
        description = clean_text(desc[1], 1000) if desc else ''
        venue = ''
        for campus in ('St. James', 'Waterfront', 'Casa Loma'):
            if re.search(re.escape(campus) + r'\s*[-–—]\s*' + start.strftime('%B ') + str(start.day) + r'\b', description):
                venue = campus + ' Campus'
        yield dict(title=link[2], start=start, end=datetime.fromisoformat(dates[1]) if len(dates)>1 else None,
                   url=urljoin(url, link[1]), description=description, venue=venue)


def _pad(match):
    # EventON uses strings such as 2027-1-8T11:00-5:00.
    year, month, day, clock, sign, offset, minutes = match.groups()
    return b'%s-%02d-%02dT%s%s%02d:%s' % (year, int(month), int(day), clock, sign, int(offset), minutes)


def _ssf_rows(body, source, window_start, window_end):
    rows = list(_ical_rows(body, source, window_start, window_end))

    def same_program(row):
        return row['title'], row.get('venue'), row['start'].isoformat()[:10]

    # An untimed placeholder sometimes stays online after SSF posts the hours.
    timed = {same_program(r) for r in rows if isinstance(r['start'], datetime)}
    for row in rows:
        if isinstance(row['start'], datetime) or same_program(row) not in timed:
            yield row


def college_rows(source, window_start, window_end, load):
    host = urlsplit(source['url']).hostname
    if host == 'ignitestudentunion.ca':
        rows = _tribe_rows(source, window_start, window_end)
    else:
        body, url = load(source['url'])
        if host == 'www.georgebrown.ca':
            rows = _george_brown(body, url)
        elif host == 'ccsai.ca':
            body = re.sub(rb'(\d{4})-(\d{1,2})-(\d{1,2})T(\d\d:\d\d(?::\d\d)?)([+-])(\d{1,2}):(\d\d)', _pad, body)
            rows, _ = _jsonld_parse(body, url)
        elif host == 'ssfinc.ca':
            # SSF publishes local clock times with an invalid numeric TZID.
            body = body.replace(b'TZID=+00:00:', b'TZID=America/Toronto:')
            rows = _ssf_rows(body, source, window_start, window_end)
        else:
            raise SourceError('Unknown college calendar')
    for row in rows:
        title = clean_text(row.get('title'), 200)
        if re.search(r'\b(?:closed|applications?|opens?|bursary|snow valley|niagara falls|blue mountain|grade appeal)\b', title, re.I) and not re.search(r'\bopen house\b', title, re.I):
            continue
        if host == 'ignitestudentunion.ca':
            # Retain eligibility information without reproducing the publisher's copy.
            text = clean_text(row.get('description'), 12000).lower()
            row['description'] = ''
            if 'humber' in text and 'uofgh' in text and re.search(r'no guests|guests (?:are )?not (?:allowed|permitted)', text):
                row['description'] = 'Humber and University of Guelph-Humber students only. No guests.'
            if isinstance(row.get('start'), datetime) and isinstance(row.get('end'), datetime):
                start, end = (row[k].astimezone(TORONTO) for k in ('start', 'end'))
                if (start.date() == end.date() and not (start.hour or start.minute)
                        and end.hour >= 12 and 'clubs fair' in title.lower()):
                    row.update(start=start.date(), end=start.date() + timedelta(days=1))
                    row['description'] = ('Confirm the start time with IGNITE. ' + row['description']).strip()
        if row.get('venue'):
            row['venue'] = re.sub(r'\s+,', ',', str(row['venue'])).strip()
        if source.get('campusVenue'):
            row['venue'] = ', '.join(filter(None, (row.get('venue'), source['campusVenue'])))
        elif '📍' in title:
            row['venue'] = title.split('📍')[-1].strip()
        yield row
