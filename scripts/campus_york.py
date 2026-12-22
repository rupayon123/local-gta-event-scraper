"""Public York campus and student-life posts, with dates from publisher event pages."""
from datetime import date, datetime, timedelta
import json
import re

from event_sources import SourceError, _jsonld_parse, clean_text

_PRIORITY = re.compile(r"\b(?:frosh|welcome|orientation|frost week|[a-z]*fest(?:ival)?|clubs?|fair|expo|open (?:house|doors)|showcase|hackathon|convocation|carnival|homecoming|gala)\b", re.I)
_STUDENT = re.compile(r"\b(?:first year|student|campus|symposium|summit|society|concert|social|networking|teaching kitchen|lunch break|conference|tabling|market)\b", re.I)
_REMOTE = re.compile(r"\b(?:webinar|virtual|online|zoom|admission|application|prep session|supplementary|support group|therapy)\b", re.I)
_CLOCK = re.compile(r'<abbr class="mec-events-abbr">\s*(\d+:\d\d [ap]m)\s*[-–]\s*(\d+:\d\d [ap]m)\s*</abbr>', re.I)


def york_rows(source, load):
    hosts = {"events.yorku.ca"}
    body, _ = load(source["url"], allowed_hosts=hosts)
    posts = json.loads(body)
    if not isinstance(posts, list):
        raise SourceError("Unrecognized York event index")
    links = {}
    for post in posts:
        title = clean_text(post["title"]["rendered"], 240)
        link = post.get("link", "")
        if not link.startswith("https://events.yorku.ca/events/") or _REMOTE.search(title):
            continue
        if _PRIORITY.search(title) or _STUDENT.search(title):
            links[link] = 0 if _PRIORITY.search(title) else 1
    parsed = False
    for url in sorted(links, key=links.get)[:20]:
        try:
            page, location = load(url, allowed_hosts=hosts)
        except SourceError:
            continue
        rows, _ = _jsonld_parse(page, location)
        parsed |= bool(rows)
        for row in rows:
            text = ' '.join(str(row.get(k) or '') for k in ('venue', 'title', 'description'))
            if row.get('online') or _REMOTE.search(str(row.get('venue'))) or not row.get('start'):
                continue
            if re.search(r"\bMarkham\b", text, re.I):
                row["municipality"] = "Markham"
            elif re.search(r"\b(?:Keele|Glendon|Toronto|Accolade|Vari Hall|York Lanes|Ross Building|Lassonde)\b", text, re.I):
                row["municipality"] = "Toronto"
            else:
                continue
            match = _CLOCK.search(page.decode("utf-8", "replace"))
            if match and type(row['start']) is date and type(row['end']) is date:
                start, end = [datetime.strptime(v, "%I:%M %p").time() for v in match.groups()]
                begin = datetime.combine(row['start'], start)
                finish = datetime.combine(row['end'] - timedelta(days=1), end)
                if finish > begin:
                    row.update(start=begin, end=finish)
            row.update(url=location, venue=row.get('venue') or f"York University, {row['municipality']}")
            yield row
    if links and not parsed:
        raise SourceError("York event details are unavailable")
