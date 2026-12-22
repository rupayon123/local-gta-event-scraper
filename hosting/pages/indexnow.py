"""Announce only changed public pages after verifying the new deployment."""
import argparse
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree

HOST = 'local-gta-event-scraper.pages.dev'
SITE = 'https://' + HOST
API = 'https://api.indexnow.org/indexnow'
MANIFEST = 'data/search-index.json'
BASELINE = 'data/search-verified.json'
KEY = 'indexnow.txt'  # Public proof of site ownership, independent of every account token.
PATH = re.compile(r'/(?:alerts|calendar|explore|how-to|events(?:/[a-z0-9-]+)?)?')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, body=None):
    """Never follow redirects or send cookies. Slow down on temporary network outages."""
    headers = {'Cache-Control': 'no-cache', 'User-Agent': 'Local GTA Event Scraper/1.0'}
    if body is not None:
        headers['Content-Type'] = 'application/json; charset=utf-8'
    req = Request(url, data=body, headers=headers)
    for delay in (0, 2, 7):
        time.sleep(delay)
        try:
            with build_opener(NoRedirect).open(req, timeout=6) as response:
                return response.status, response.read(4_000_000)
        except HTTPError as error:
            error.close()
            if error.code < 500:  # No rapid retry after a rate limit or rejection.
                return error.code, b''
        except (OSError, HTTPException):
            pass
    raise OSError('Search service unavailable')


def read_live(name):
    status, data = request(SITE + '/' + name + '?check=' + secrets.token_hex(5))
    # The initial deployment replaces the old Pages homepage fallback.
    if status == 404 or (status == 200 and data.lstrip().lower().startswith(b'<!doctype html')):
        return b''
    if status != 200:
        raise OSError('Site unavailable')
    return data


def fingerprints(root):
    pages = {}
    for loc in ElementTree.parse(root / 'sitemap.xml').findall('{*}url/{*}loc'):
        url = loc.text or ''
        path = url.removeprefix(SITE)
        if url != SITE + path or not PATH.fullmatch(path) or path in pages:
            raise ValueError('Invalid sitemap URL')
        file = 'index.html' if path == '/' else path[1:] + '.html'
        pages[path] = hashlib.sha256((root / file).read_bytes()).hexdigest()
    if '/' not in pages or '/events' not in pages:
        raise ValueError('Incomplete sitemap')
    return pages


def prepare(root, pending):
    pages = fingerprints(root)
    prior = json.loads(read_live(BASELINE) or b'{}')
    if not isinstance(prior, dict) or not all(PATH.fullmatch(p) for p in prior):
        raise ValueError('Invalid previous manifest')
    key = read_live(KEY) or secrets.token_hex(16).encode()
    if not re.fullmatch(rb'[a-f0-9]{32}', key):
        raise ValueError('Invalid site key')
    changed = sorted(p for p in pages.keys() | prior.keys() if pages.get(p) != prior.get(p))
    (root / KEY).write_bytes(key)
    (root / MANIFEST).write_text(json.dumps(pages, sort_keys=True, separators=(',', ':')))
    # Delivery waits for a successful calendar check. An incomplete snapshot must
    # not count as a submitted update on the next hosted recovery pass.
    events = root / 'data/events.json'
    complete = not events.exists() or all(
        source['status'] in ('ok', 'listed') for source in json.loads(events.read_bytes())['sources'])
    (root / BASELINE).write_text(json.dumps(pages if complete else prior, sort_keys=True, separators=(',', ':')))
    if not complete:
        print('IndexNow deferred until all calendar sources are current.')
        return
    # Keep removed paths and the notification queue out of the public deployment.
    pending.write_text(json.dumps(changed))
    print(f'IndexNow prepared {len(pages)} public pages, {len(changed)} changes.')


def notify(root, pending):
    if not pending.is_file():
        return
    paths = json.loads(pending.read_text())
    if not paths:
        print('IndexNow skipped. No changed pages.')
        return
    if not all(PATH.fullmatch(p) for p in paths):
        raise ValueError('Invalid notification path')
    key = (root / KEY).read_bytes()
    if not re.fullmatch(rb'[a-f0-9]{32}', key):
        raise ValueError('Invalid site key')
    # The calendar may be unchanged on a code-only deployment. Check the search snapshot too.
    for delay in (0, 4, 12):
        time.sleep(delay)
        if read_live(MANIFEST) == (root / MANIFEST).read_bytes() and read_live(KEY) == key:
            break
    else:
        raise OSError('Search deployment not yet visible')
    for start in range(0, len(paths), 10000):
        urls = [SITE + p for p in paths[start:start + 10000]]
        status, _ = request(API, json.dumps({'host': HOST, 'key': key.decode(),
                                             'keyLocation': SITE + '/' + KEY, 'urlList': urls}).encode())
        print(f'IndexNow HTTP {status} for {len(urls)} URLs.')
        if status not in (200, 202):
            return


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('stage', choices=('prepare', 'notify'))
    stage = cli.parse_args().stage
    if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('GITHUB_REF') != 'refs/heads/main':
        print('IndexNow disabled outside hosted publication.')
        return
    pending = Path(os.environ['RUNNER_TEMP']) / 'indexnow-changes.json'
    try:
        (prepare if stage == 'prepare' else notify)(Path(__file__).parent / 'public', pending)
    except (OSError, ValueError, ElementTree.ParseError):
        print('::warning::IndexNow skipped. Search notification checks were unavailable.')


if __name__ == '__main__':
    main()
