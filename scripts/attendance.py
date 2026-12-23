"""Aggregate participant evidence only. No guest lists, personal data, or inferred ticket sales."""

from functools import lru_cache
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

CONFIG = Path(__file__).resolve().parents[1] / 'config'
UNKNOWN = 'Attendance not published'
DIRECT = ('expected', 'registered', 'rsvp', 'capacity')
KINDS = (*DIRECT, 'historical', 'typical', 'venue', 'average', 'appointment')


def positive(n):
    return type(n) is int and 0 < n <= 100_000_000


def public_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return False
    try:
        u = urlsplit(value)
        return u.scheme in ('https', 'http') and bool(u.hostname) and not u.username and not u.password
    except ValueError:
        return False


def attendance_text(event):
    info = event.get('attendance')
    if not isinstance(info, dict) or not positive(info.get('count')):
        return UNKNOWN
    kind = info.get('kind')
    n = f"{info['count']:,}"
    if positive(info.get('upper')) and info['upper'] > info['count']:
        n += f"–{info['upper']:,}"
    elif info.get('atLeast'):
        n += '+'
    elif info.get('approximate'):
        n = 'About ' + n
    year = info.get('year')
    scope = ' · full event' if info.get('wholeEvent') else ''
    if kind == 'expected':
        return n + ' expected' + scope
    if kind == 'registered':
        return n + ' registered'
    if kind == 'rsvp':
        return n + (' RSVP' if n == '1' else ' RSVPs')
    if kind == 'capacity':
        return 'Capacity · ' + n
    if kind == 'venue':
        return 'Venue seats · ' + n
    if kind == 'appointment':
        return '1 person per appointment'
    if kind == 'historical' and year:
        return n + (' visits' if info.get('visits') else ' attended') + f" in {year}" + scope
    if kind == 'typical':
        return n + ' typical turnout' + (' per date' if info.get('perDate') else scope)
    if kind == 'average' and year:
        return f"{year} {info.get('group', 'library')} avg. · {n} per session"
    return UNKNOWN


def aggregate(raw, *, reviewed=False):
    if not isinstance(raw, dict) or raw.get('kind') not in (KINDS if reviewed else DIRECT):
        return None
    if not positive(raw.get('count')):
        return None
    info = {'kind':raw['kind'], 'count':raw['count']}
    if positive(raw.get('upper')) and raw['upper'] > raw['count']:
        info['upper'] = raw['upper']
    for key in ('atLeast', 'approximate'):
        if raw.get(key) is True:
            info[key] = True
    if public_url(raw.get('sourceUrl')):
        info['sourceUrl'] = raw['sourceUrl']
    if reviewed:
        for key in ('wholeEvent', 'perDate', 'visits'):
            if raw.get(key) is True:
                info[key] = True
        if type(raw.get('year')) is int and 2000 <= raw['year'] <= 2100:
            info['year'] = raw['year']
        if raw.get('note'):
            info['note'] = str(raw['note'])[:280]
    return info


# Read explicit aggregate statements only. Avoid age ranges, phone numbers,
# available seats, waitlists, venue marketing, club membership and past crowds.
_NUMBER = r'([1-9](?:\d{0,2}(?:,\d{3})+|\d{0,6}))'
_PEOPLE = r'(?:participants|people|guests|attendees|visitors|delegates|students|persons|registrants)'
_HEAD = r'(?:^|[.!?•|;]\s*|\n)\s*'
_TAIL = r'(?=\s*(?:$|\.(?!\d)|[!?•|;\n]))'
_PATTERNS = [
    ('expected', rf'(?:expected (?:turnout|attendance|crowd(?: size)?)|estimated attendance|expected number of (?:attendees|participants))\s*(?:is|of|[:–-])\s*{_NUMBER}(\+)?(?:\s+{_PEOPLE})?'),
    ('expected', rf'(?:we (?:are expecting|expect)|this event (?:expects|is expected to attract))\s+{_NUMBER}(\+)?\s+{_PEOPLE}'),
    ('registered', rf'(?:registered (?:participants|attendees)|registrations)\s*:\s*{_NUMBER}()'),
    ('registered', rf'{_NUMBER}()\s+(?:{_PEOPLE}\s+)?(?:have )?registered'),
    ('rsvp', rf'{_NUMBER}()\s+(?:RSVPs|people going)'),
    ('capacity', rf'(?:event capacity|maximum capacity|capacity|class size|participant limit|registration limit|maximum participants)\s*(?:is|of|[:–-])\s*{_NUMBER}()(?:\s+(?:{_PEOPLE}|seats))?'),
    ('capacity', rf'(?:(?:this (?:event|program|workshop|session|class) is |registration is )?limited to|maximum of)\s+{_NUMBER}()\s+(?:{_PEOPLE}|seats|spots)'),
]
_STATEMENTS = [(k,re.compile(_HEAD + body + _TAIL, re.I)) for k,body in _PATTERNS]


def published_count(text):
    if not isinstance(text, str):
        return None
    # Avoid an apparent match caused by a description truncated mid-sentence.
    text = text[:4000]
    candidates = set()
    for kind, pattern in _STATEMENTS:
        for m in pattern.finditer(text):
            if m.end() == len(text) and len(text) in (320, 360, 1200, 4000):
                continue
            n = int(m.group(1).replace(',', ''))
            if positive(n):
                candidates.add((kind, n, bool(m.group(2))))
    if len(candidates) != 1:
        return None
    kind, n, minimum = candidates.pop()
    return dict(kind=kind, count=n, **({'atLeast':True} if minimum else {}))


def reported_count(raw):
    return aggregate(raw.get('attendance')) or published_count(raw.get('classificationText') or raw.get('description'))


# Ontario reports library visits to programs separately from branch footfall.
# Match a narrow program category only with a substantial recorded sample.
_GROUPS = [
    ('301', 'early learning', r'story ?time|baby time|toddler time|family time|baby bounce|preschool stories|rhyme time'),
    ('319', 'book club', r'book club|book discussion|reading circle'),
    ('304', 'homework help', r'homework (?:help|club)'),
    ('303', 'summer reading', r'summer reading'),
    ('307', 'newcomer program', r'english conversation|esl|newcomer|settlement worker'),
    ('308', 'career program', r'job search|employment|resum[eé]|career (?:counselling|help)'),
    ('311a', 'makerspace', r'makerspace|3d print(?:er|ing)|media lab|maker lab'),
    ('311', 'digital skills', r'computer basics|digital literacy|tech help|internet basics'),
    ('312', 'local history', r'local history|genealogy'),
    ('314', 'seniors program', r'seniors|older adults'),
    ('306', 'teen program', r'teens?|youth council'),
]
_GROUPS = [(code, name, re.compile(r'\b(?:' + pattern + r')\b', re.I)) for code, name, pattern in _GROUPS]
_APPOINTMENT = re.compile(r'\b(?:1\s*:\s*1|(?:one|1)[- ]on[- ](?:one|1))\b', re.I)


_NO_COMPARISON = re.compile(
    r'\b(?:appointments?|consultations?|clinics?|screening tests?|pick[- ]?ups?|board meetings?|'
    r'interviews?|exhibits?|exhibitions?|cancell?ed|closures?|closed|virtual|online|zoom|webinars?)\b', re.I)


@lru_cache(maxsize=1)
def library_data():
    return json.loads((CONFIG / 'library-attendance.json').read_text())


def comparable_program(event):
    data = library_data()
    stats = data['systems'].get(event.get('sourceId'))
    if not stats:
        return None
    title = event['title']
    if _APPOINTMENT.search(title):
        return {'kind':'appointment', 'count':1}
    if (event.get('opportunity') or event.get('localStartDay') != event.get('localEndDay')
            or _NO_COMPARISON.search(title + ' ' + (event.get('venue') or ''))):
        return None
    group, pair = 'library system', stats['all']
    for code, label, pattern in _GROUPS:
        values = stats.get(code)
        if values and values[1] >= 10 and values[0] and pattern.search(title):
            group, pair = label, values
            break
    attendance, programs = pair
    if not attendance or programs < 10:
        return None
    avg = (attendance + programs // 2) // programs
    if avg < 1:
        return None
    return {'kind':'average', 'count':avg, 'year':data['year'], 'group':group, 'sourceUrl':data['dataset']}


@lru_cache(maxsize=1)
def directory():
    evidence = json.loads((CONFIG / 'attendance.json').read_text())
    matches = {(r['url'], r['title'], r['start']):r for r in evidence['events']}
    venues = {(r['sourceId'], r['venue']):r for r in evidence['venues']}
    return matches, venues


def attach_attendance(events):
    reviewed, venues = directory()
    for event in events:
        # Recompute all comparisons from original evidence on every publication.
        original = event.pop('attendance', None)
        direct = aggregate(original) if not (isinstance(original,dict) and original.get('reviewed')) else None
        match = reviewed.get((event.get('url'), event['title'], event.get('localStartDay')))
        cited = aggregate(match, reviewed=True) if match else None
        if cited and not public_url(cited.get('sourceUrl')):
            cited = None
        if direct and direct['kind'] != 'capacity':
            info = direct
        elif cited and cited['kind']=='expected':
            info = cited
        else:
            info = direct or cited or comparable_program(event)
        if not info:
            room = venues.get((event.get('sourceId'), event.get('venue')))
            if room and public_url(room.get('sourceUrl')):
                info = aggregate({**room, 'kind':'venue'}, reviewed=True)
        if info:
            if info['kind'] in ('expected','historical','typical') and event.get('localStartDay') != event.get('localEndDay') and not info.get('perDate'):
                info['wholeEvent'] = True
            if info is cited:
                info['reviewed'] = True
            event['attendance'] = info
            info['label'] = attendance_text(event)
