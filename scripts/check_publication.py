"""Verify every configured feed and the exact, externally served daily snapshot."""

import argparse
import hashlib
import json
import time
from datetime import datetime
from urllib.request import Request, urlopen

from refresh import ROOT, TORONTO, checked_today

PUBLIC = "https://local-gta-event-scraper.pages.dev/data/events.json"


def check_coverage(sources, registry, today):
    configured = [row['id'] for row in registry if row.get('kind') != 'curated']
    calendars = [row for row in sources if row['status'] != 'listed']
    if not configured or len(set(configured)) != len(configured) or sorted(row['id'] for row in calendars) != sorted(configured):
        raise ValueError("Published calendars differ from the source registry")
    return [row['id'] for row in calendars if not checked_today(row, today)]


def published_matches(data):
    expected = hashlib.sha256(data).digest()
    url = PUBLIC + '?snapshot=' + expected.hex()[:20]
    request = Request(url, headers={
        'User-Agent': 'Local GTA Event Scraper/1.0 (publication verification)',
        'Accept': 'application/json', 'Cache-Control': 'no-cache',
    })
    for delay in [0, 5, 10, 20, 40]:
        time.sleep(delay)
        try:
            with urlopen(request, timeout=25) as response:
                if response.url == url and hashlib.sha256(response.read(len(data) + 1)).digest() == expected:
                    return True
                print("The edge has not returned the expected snapshot yet.")
        except OSError as error:
            print("Publication check failed:", getattr(error, 'code', type(error).__name__))
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public', action='store_true', help='Also verify live bytes after publishing')
    parser.add_argument('--require-all', action='store_true', help='Fail if any calendar still needs recovery')
    args = parser.parse_args()
    data = (ROOT / 'site/data/events.json').read_bytes()
    snapshot = json.loads(data)
    registry = json.loads((ROOT / 'config/sources.json').read_bytes())
    today = datetime.now(TORONTO).date()
    missed = check_coverage(snapshot['sources'], registry, today)
    print(f"{len(registry)-len(missed)}/{len(registry)} registered calendars verified for {today} in Toronto.")
    if args.public:
        if not published_matches(data):
            raise SystemExit("The public site has not served the generated snapshot.")
        print("Public event data matches the hosted collector output byte for byte.")
    if missed and args.require_all:
        raise SystemExit("Still missing today's successful check: " + ', '.join(missed))


if __name__ == '__main__':
    main()
