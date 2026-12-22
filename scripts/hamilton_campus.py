"""University, college and student association calendars in Hamilton."""
from datetime import date, datetime, timedelta
import re
from urllib.parse import urljoin, urlsplit

from event_sources import SourceError, clean_text

LINK = re.compile(r'''<a\b[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>''', re.S)
STUDENTS = ['post-secondary students']


def _cards(page, marker):
    return page.split(marker)[1:]


def _html(load, url):
    return load(url)[0].decode('utf-8', errors='replace')


def _range(day, clocks):
    """Use the visible local clock; never infer an overnight event from an invalid end."""
    times = re.findall(r'\b(\d{1,2}:\d\d)\s*([ap])\.?m\.?', clocks, re.I)
    if not times:
        return day, day + timedelta(days=1)

    def at(clock):
        return datetime.combine(day, datetime.strptime(''.join(clock) + 'm', '%I:%M%p').time())

    start = at(times[0])
    end = at(times[1]) if len(times) > 1 else None
    return start, end if end and end > start else None


def _employer(url):
    return dict(type='community-events', status='organizer-invites',
                label='Employer registration', actionUrl=url,
                detail='The organizer invites employers to recruit at this fair. Check fees and remaining space before booking.')


def _mohawk(url, load, window_end):
    for page_number in range(10):
        page = _html(load, url if not page_number else f'{url}?page={page_number}')
        if 'view-id-events' not in page:
            raise SourceError('Mohawk College event list unavailable')
        for article in _cards(page, '<li class="event-list">'):
            link = re.search(r'<h2>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', article, re.S)
            stamp = re.search(r'<time datetime="(\d{4}-\d\d-\d\d)[^"]*"[^>]*>(.*?)</time>\s*</div>\s*([^<]*)', article, re.S)
            if not stamp or not link:
                continue
            title, href = clean_text(link[2], 180), urljoin(url, link[1])
            if re.search(r'\b(?:Brantford|Ohsweken)\b', title, re.I):
                continue
            # Drupal appends 'Z' to its local campus time. The human-readable
            # range printed on the same card gives the correct clocks.
            day = date.fromisoformat(stamp[1])
            if day >= window_end:
                return
            start, end = _range(day, stamp[2] + ' ' + stamp[3])
            row = dict(start=start, end=end, url=href, title=title)
            if 'orientation' in link[1]:
                row['interests'] = ['orientation']
            if 'career-development' in href:
                row['contacts'] = [dict(name='Mohawk Career Centre', role='Career services',
                                        email='CareerCentre@mohawkcollege.ca', url=href)]
            if title == 'Connect to Careers' and 'connect-to' in href:
                row.update(opportunity=_employer('https://connecttocareers.ca/register/'),
                           venue='Hamilton Convention Centre, 1 Summers Lane')
            elif 'Stoney Creek' in title:
                row.update(municipality='Stoney Creek', venue='Stoney Creek Campus')
            elif 'Fennell' in title:
                row.update(venue='Fennell Campus')
            elif 'IAHS' in title:
                row.update(venue='Institute for Applied Health Sciences')
            elif title.startswith('Online '):
                row.update(online=True)
            yield row
        if 'pager__item--next' not in page:
            break


def _redeemer(page):
    for card in _cards(page, '<!-- Title -->'):
        link = LINK.search(card)
        when = re.search(r'<!-- Date -->\s*<div[^>]*>([^<]+)</div>\s*(?:<div class="fw-700[^"]*">([^<]+)</div>)?', card)
        if not link or not when:
            continue
        title = clean_text(link[2], 180)
        if re.search('on the road|off campus', title, re.I):
            continue
        days = [datetime.strptime(d, '%B %d, %Y').date()
                for d in re.findall(r'[A-Za-z]+ \d{1,2}, \d{4}', when[1])]
        if not days:
            continue
        start, end = _range(days[0], when[2] or '')
        if len(days) > 1:
            start, end = days[0], days[-1] + timedelta(days=1)
        row = dict(title=title, start=start, end=end, url=link[1])
        if 'Job Fair' in title and 'talent pool' in card.split('Posted in')[0]:
            row.update(opportunity=_employer(link[1]), audiences=STUDENTS,
                       contacts=[dict(name='Redeemer Career Centre', role='Employer inquiries',
                                      email='careers@redeemer.ca', url='https://www.redeemer.ca/academics/experiential-learning/career-centre/')])
        elif 'Campus Visit' in title:
            row.update(contacts=[dict(name='Redeemer Admissions', role='Campus visits', email='campusvisit@redeemer.ca',
                                      url='https://www.redeemer.ca/contact/administration/')])
        yield row


def _msa(page, window_start):
    # The MSA list covers all future events independently of its month grid.
    for card in _cards(page, '<article class="msa-event '):
        card = card.split('</article>')[0]
        title = re.search(r'msa-event__title">\s*<a href="([^"]+)">([^<]+)</a>', card)
        month = re.search(r'msa-event__badge-month">([A-Za-z]{3})</span>', card)
        day = re.search(r'msa-event__badge-day">(\d+)</span>', card)
        if not title or not month or not day:
            continue
        name = clean_text(title[2], 180)
        number = datetime.strptime(month[1], '%b').month
        stamp = date(window_start.year + int(number < window_start.month), number, int(day[1]))
        place = re.search(r'msa-event__meta-item--place">.*?</svg>\s*([^<]+)', card, re.S)
        # The separator is a nested span, so read up to the next field.
        clocks = re.search(r'msa-event__meta-item--time">(.*?)(?:<span class="msa-event__meta-item |</p>)', card, re.S)
        start, end = _range(stamp, clean_text(clocks[1], 120) if clocks else '')
        # The schedule card itself is posted before the activities start.
        schedule = re.search(r'through ([A-Za-z]+) (\d{1,2})\w* to (\d{1,2})\w*', card)
        if 'Schedule' in name and schedule:
            month_number = datetime.strptime(schedule[1], '%B').month
            start = date(stamp.year, month_number, int(schedule[2]))
            end = date(stamp.year, month_number, int(schedule[3])) + timedelta(days=1)
        elif '3 Days' in name and end:
            end += timedelta(days=2)
        venue = clean_text(place[1], 160) if place else ''
        row = dict(title=name, start=start, end=end, url=title[1], venue=venue)
        if 'Stoney Creek' in venue:
            row['municipality'] = 'Stoney Creek'
        if 'welcome weeks' in name.lower():
            row['interests'] = ['orientation']
        yield row


def _mcmaster_news(page):
    for card in _cards(page, '<h3 class="card-title '):
        link = LINK.search(card)
        date_info = re.search(r'<strong>([A-Za-z]{3} \d{1,2}, \d{4})(.*?)</strong>', card, re.S)
        if not link or not date_info:
            continue
        day = datetime.strptime(date_info[1], '%b %d, %Y').date()
        start, end = _range(day, clean_text(date_info[2], 80))
        row = dict(title=link[2], url=link[1], start=start, end=end)
        if 'irise-conference-2027-' in link[1]:
            row.update(venue='The Hub, McMaster University', audiences=STUDENTS,
                       description='The calendar lists January 27 but the event description says January 23. Confirm the date with the organizer before attending.')
        if 'mcmaster-museum-of-art' in link[1]:
            row['venue'] = 'McMaster Museum of Art'
        yield row


def _student_success(page):
    for card in _cards(page, "class='card-title-alt card-title'>"):
        link = LINK.search(card)
        when = re.search(r'<time>([^<]+)</time>', card)
        if not link or not when:
            continue
        days = [datetime.strptime(d, '%B %d, %Y').date()
                for d in re.findall(r'[A-Za-z]+ \d{1,2}, \d{4}', when[1])]
        if days:
            yield dict(title=link[2], url=link[1], start=days[0], end=days[-1]+timedelta(days=1))


def _library(page):
    for card in _cards(page, 'class="media s-lc-c-evt"'):
        link = LINK.search(card)
        when = re.search(r'<dt>Date:</dt>\s*<dd>\w+, ([A-Za-z]+ \d{1,2}, \d{4})', card)
        times = re.search(r'<dt>Time:</dt>\s*<dd>([^<]+)', card)
        place = re.search(r'<dt>Location:</dt>\s*<dd>(.*?)</dd>', card, re.S)
        if not link or not when:
            continue
        day = datetime.strptime(when[1], '%B %d, %Y').date()
        start, end = _range(day, times[1] if times else '')
        yield dict(title=clean_text(link[2], 180), url=link[1], start=start, end=end,
                   venue=clean_text(place[1], 160) if place else '', online='Online' in card.split('<dl')[0])


def hamilton_rows(source, window_start, window_end, load):
    url = source['url']
    host = urlsplit(url).hostname
    if host == 'www.mohawkcollege.ca':
        yield from _mohawk(url, load, window_end)
        return
    page = _html(load, url)
    if host == 'mohawkstudents.ca':
        rows = _msa(page, window_start)
    elif host == 'www.redeemer.ca':
        rows = _redeemer(page)
    elif host == 'news.mcmaster.ca':
        rows = _mcmaster_news(page)
    elif host == 'studentsuccess.mcmaster.ca':
        rows = _student_success(page)
    elif host == 'libcal.mcmaster.ca':
        rows = _library(page)
    else:
        raise SourceError('Unknown Hamilton calendar')
    seen = False
    for row in rows:
        seen = True
        yield row
    if not seen and not re.search(r'no (?:upcoming )?events', page, re.I):
        raise SourceError('Hamilton event calendar contained no dated cards')
