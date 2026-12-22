"""Check public listing links with per-host pacing, rotating coverage and an outage-safe cache."""

import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from hashlib import sha256
import html
import re
import time
from urllib.error import HTTPError
from pathlib import Path
from urllib.parse import urldefrag, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

from event_sources import _PublicRedirects, _approved_request, USER_AGENT
from refresh import read_file, write_file, write_digest_snapshots, ROOT, TORONTO

# Only explicit, independently verified event/organizer replacements go here.
REPAIRS = {
    'https://heritagetrust.on.ca/ewg/calendar/cinderella': 'https://www.heritagetrust.on.ca/ewg/calendar/cinderella',
    'https://www.discoveryxconference.ca/home?widget=true': 'https://www.discoveryxconference.ca/discoveryx2027/Home',
    'https://www.uxbridge.ca/en/explore-and-play/resources/S2026-Community-Guide---Accessible-Version-002.pdf':
        'https://www.uxbridge.ca/public/download/files/333801',
    'https://torontorailwaymuseum.com/event/holiday-chocolate-tasting-7/':
        'https://tastytourstoronto.com/holiday-chocolate-tastings-food-tours/',
}


def target(url):
    return urldefrag(url or '')[0]


def key(url):
    return sha256(url.encode()).hexdigest()[:32]


def get_page(url, limit=32768):
    opener = build_opener(ProxyHandler({}), _PublicRedirects())
    request = Request(_approved_request(url), headers={
        'User-Agent': USER_AGENT, 'Accept': 'text/html,*/*;q=0.8', 'Accept-Encoding': 'identity',
    })
    try:
        with opener.open(request, timeout=7) as response:
            return response.status, response.read(limit).decode('utf-8', 'ignore')
    except HTTPError as error:
        error.close()
        return error.code, ''


def probe(url):
    code, body = get_page(url)
    if code in (404, 410):
        return 'missing'
    if code in (401, 403, 429, 503):
        return 'blocked'
    if code not in (200, 206):
        return 'unknown'
    # An event which discusses error 404 is not a broken link.
    for raw in re.findall(r'<(?:title|h1)\b[^>]*>(.*?)</(?:title|h1)>', body, re.I | re.S):
        heading = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', raw))).strip()
        if re.match(r'^(?:404(?:\s*[-:|–]\s*|\b)|(?:this )?(?:event|page) (?:was |is )?not found\b|this event no longer exists\b)', heading, re.I):
            return 'missing'
    return 'ok'


def policy(url):
    parts = urlsplit(url)
    location = parts.scheme + '://' + parts.netloc + '/robots.txt'
    code, body = get_page(location, 256 * 1024)
    if code in (404, 410):
        body = ''
    elif code != 200:
        return None
    rules = RobotFileParser(location)
    rules.parse(body.splitlines())
    return rules


def queue_for(events, history, today, limit):
    rank = {}
    def put(url, priority):
        url = target(url)
        if not url:
            return
        url = REPAIRS.get(url, url)
        if url.startswith('https://'):
            rank[url] = min(rank.get(url, 9), priority)
    for e in events:
        offer = e.get('opportunity') or {}
        put(e.get('url'), 0 if offer else 2 if e.get('discoveryPlatform') or e.get('sourceId','').startswith('togather') else 3)
        put(offer.get('actionUrl'), 0)
        put(e.get('discoveryUrl'), 2)
        put(e.get('sourceUrl'), 4)
        for contact in e.get('contacts', []):
            put(contact.get('url'), 1 if offer else 4)
    due = []
    for url, priority in rank.items():
        stamp, state = history.get(key(url), ['', ''])
        if stamp == today:
            continue
        due.append((0 if priority == 0 else 1, stamp, priority, key(url), url))
    groups = defaultdict(list)
    selected = 0
    for _, _, priority, _, url in sorted(due):
        domain = urlsplit(url).hostname
        if len(groups[domain]) >= 95 and priority != 0:
            continue
        groups[domain].append(url)
        selected += 1
        if selected >= limit:
            break
    return groups, set(rank)


def audit(urls, deadline):
    """One sequential worker per hostname. Respect robots and back off on a denial."""
    if time.monotonic() >= deadline:
        return {}
    pending, retry, result = deque(urls), set(), {}
    try:
        rules = policy(urls[0])
    except Exception:
        return result
    if rules is None:
        return result
    pause = max(1, rules.crawl_delay(USER_AGENT) or 0)
    rate = rules.request_rate(USER_AGENT)
    if rate and rate.requests:
        pause = max(pause, rate.seconds / rate.requests)
    consecutive_errors = 0
    while pending and time.monotonic() + pause < deadline:
        url = pending.popleft()
        if not rules.can_fetch(USER_AGENT, url):
            result[url] = 'unknown'
            continue
        time.sleep(pause)
        try:
            state = probe(url)
        except Exception:
            state = 'unknown'
        if state == 'blocked':
            result[url] = 'unknown'
            break
        if state == 'missing' and url not in retry:
            pending.append(url)
            retry.add(url)
            continue
        result[url] = state
        consecutive_errors = consecutive_errors + 1 if state == 'unknown' else 0
        if consecutive_errors >= 2:
            break
    return result


def apply_results(snapshot, history):
    previous = snapshot.get('linkUpdates') or {}
    changes = dict(REPAIRS)
    for url, value in previous.items():
        if not value and history.get(key(url), ['', ''])[1] == 'missing':
            changes[url] = ''

    def checked(url):
        base, fragment = urldefrag(url or '')
        new = REPAIRS.get(base, base)
        if history.get(key(new), ['', ''])[1] == 'missing':
            changes[base] = ''
            return ''
        return new + ('#' + fragment if fragment else '')

    kept, omitted = [], []
    for event in snapshot['events']:
        url = checked(event.get('url'))
        discovery = checked(event.get('discoveryUrl'))
        if not url and not discovery:
            omitted.append(event['id'])
            continue
        event['url'] = url or discovery
        if not discovery:
            event.pop('discoveryUrl', None)
            event.pop('discoveryPlatform', None)
        if event.get('sourceUrl'):
            event['sourceUrl'] = checked(event['sourceUrl']) or event['url']
        offer = event.get('opportunity')
        if offer and offer.get('actionUrl'):
            action = checked(offer['actionUrl'])
            if not action:
                offer.update(status='review', actions=['inquire'], label='Ask the organizer',
                             detail='The previous application link is unavailable. Confirm the current process with the organizer.')
            offer['actionUrl'] = action or event['url']
        contacts = []
        for contact in event.get('contacts', []):
            contact['url'] = checked(contact.get('url'))
            if contact['url'] or contact.get('email') or contact.get('phone'):
                contacts.append(contact)
        if 'contacts' in event:
            event['contacts'] = contacts
        kept.append(event)
    if not kept and omitted:
        raise ValueError('No listing links available. Preserve the last publication.')
    for source in snapshot.get('sources', []):
        for field in ('page','url'):
            if source.get(field):
                source[field] = checked(source[field])
    snapshot['linkUpdates'] = changes
    snapshot['events'] = kept
    counts = Counter(row['region'] for row in kept)
    for region in snapshot.get('coverage', {}).get('regions', {}):
        snapshot['coverage']['regions'][region] = counts[region]
    return len(omitted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=ROOT/'site/data')
    parser.add_argument('--cache', type=Path, default=ROOT/'checks/links.json')
    parser.add_argument('--budget', type=int, default=2400)
    parser.add_argument('--seconds', type=int, default=240)
    args = parser.parse_args()
    snapshot = read_file(args.folder/'events.json', {})
    history = read_file(args.cache, {})
    now = datetime.fromisoformat(snapshot['updatedAt'])
    today = now.astimezone(TORONTO).date().isoformat()
    groups, candidates = queue_for(snapshot['events'], history, today, max(1, args.budget))
    stats = Counter()
    if args.budget > 0:
        deadline = time.monotonic() + args.seconds
        with ThreadPoolExecutor(max_workers=16) as pool:
            pending = {pool.submit(audit, group, deadline):group for group in groups.values()}
            for task in as_completed(pending):
                result = task.result()
                if time.monotonic() < deadline:
                    # A host that denies automation cannot consume every rotation.
                    for url in pending[task]:
                        result.setdefault(url, 'unknown')
                for url, state in result.items():
                    stats[state] += 1
                    old = history.get(key(url), ['', 'unknown'])[1]
                    history[key(url)] = [today, old if state == 'unknown' and old == 'missing' else state]
    omitted = apply_results(snapshot, history)
    ids = {key(url) for url in candidates}
    history = {token: value for token, value in history.items() if token in ids or value[1]=='missing'}
    write_file(args.cache, history)
    write_digest_snapshots(args.folder/'digest-events.json', snapshot['events'], now)
    write_file(args.folder/'events.json', snapshot)
    print(f"Link check: {dict(stats)}. {omitted} listings withheld for confirmed missing links.")


if __name__ == '__main__':
    main()
