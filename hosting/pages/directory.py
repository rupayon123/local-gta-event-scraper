"""Build a crawlable directory from the same snapshot as the interactive calendar."""
import json
import re
from collections import defaultdict
from datetime import date, datetime
from html import escape as esc
from pathlib import Path
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

from event_details import attendance_line, detail, event_ld, event_path

BASE = "https://local-gta-event-scraper.pages.dev"
BRAND = "Local GTA & Ontario Event Hunter"
CORE = ["/", "/explore", "/calendar", "/alerts", "/how-to"]
REGIONS = ["Toronto", "York", "Peel", "Durham", "Halton",
           "Guelph", "Hamilton", "Huron", "Kingston", "London", "Muskoka", "Niagara", "Ottawa", "Simcoe", "Sudbury", "Waterloo"]
TOPICS = {
    "markets": "Markets", "culture": "Cultural events", "religion": "Religious events",
    "winter-holidays": "Winter holidays", "light-shows": "Light shows", "halloween": "Halloween",
    "conventions": "Conventions", "technology": "Tech events and conferences", "finance": "Finance and money",
    "accessibility": "Accessibility", "pets": "Pet events", "seasonal": "Seasonal events",
    "teachers": "Teachers", "students": "Post-secondary students", "orientation": "Frosh and orientation",
    "first-responders": "First responders", "healthcare": "Doctors and nurses",
}
AUDIENCES = {"teachers": "teachers", "post-secondary students": "students", "first responders": "first-responders",
             "doctors": "healthcare", "nurses": "healthcare"}
PAGE_SIZE = 60


def topics(event):
    tags = set(event.get("interests") or [])
    tags.update(AUDIENCES.get(label) for label in event.get("audiences") or [])
    if event.get("winterHoliday"):
        tags.add("winter-holidays")
    return tags.intersection(TOPICS)


def external(value):
    try:
        url = urlparse(value or "")
        return value if url.scheme in ("https", "http") and url.hostname and not url.username and not url.password else ""
    except ValueError:
        return ""


def human(day):
    value = date.fromisoformat(day)
    return f"{value:%b} {value.day}, {value.year}"


def schedule(event):
    start, end = event["localStartDay"], event["localEndDay"]
    if end != start:
        return human(start) + " – " + human(end)
    if event.get("allDay"):
        return human(start)
    when = datetime.fromisoformat(event["start"].replace("Z", "+00:00"))
    if when.tzinfo:
        when = when.astimezone(ZoneInfo("America/Toronto"))
    return human(start) + " · " + when.strftime("%I:%M %p").lstrip("0")


def navbar(root):
    page = (root / "how-to.html").read_text(encoding="utf-8")
    markup = re.search(r'<header class="site-header">.*?</header>', page, re.S)[0]
    markup = markup.replace(' aria-current="page"', '').replace('href="./"', 'href="/"')
    markup = re.sub(r'href="([a-z-]+)\.html"', r'href="/\1"', markup)
    return markup.replace('src="assets/', 'src="/assets/')


def structured(data):
    serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return '<script type="application/ld+json">' + serialized.replace("<", "\\u003c").replace(">", "\\u003e") + '</script>'


def frame(header, path, title, description, content, schema=None, event=False):
    url = BASE + path
    title = esc(title + " | " + BRAND)
    description = esc(description)
    head = (f'<link rel="canonical" href="{url}">' if path else '<meta name="robots" content="noindex">')
    scripts = '<script type="module" src="/directory.js"></script>' if event else ""
    report_context = quote(path or "Page unavailable", safe="")
    return f'''<!doctype html>
<html lang="en-CA">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
{head}
<meta property="og:locale" content="en_CA">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(BRAND)}">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:image" content="{BASE}/assets/local-gta-logo.png">
<meta name="twitter:card" content="summary">
<link rel="icon" type="image/png" sizes="128x128" href="/assets/local-gta-logo.png">
<script src="/theme.js"></script>
<link rel="stylesheet" href="/styles.css">
<link rel="stylesheet" href="/directory.css">
<link rel="stylesheet" href="/theme.css">
{scripts}
{structured(schema) if schema else ""}
</head>
<body>
<a class="skip-link" href="#directory">Skip to events</a>
{header}
<main id="directory" class="shell directory" tabindex="-1">{content}</main>
<footer class="site-footer"><div class="shell">
<a class="brand footer-brand" href="/">Local GTA &amp; Ontario <strong>Event Hunter</strong></a>
<a class="text-button" href="/events">Browse events by region</a>
<a class="text-button" href="/explore#sources">Calendar sources</a>
<a class="text-button" href="/alerts">Get email alerts</a>
<a class="primary-button help-link" href="https://rupayon-mission-control.rupayon123.chatgpt.site/report?project=local-gta-events&amp;source=web&amp;context={report_context}"
   aria-haspopup="dialog" rel="noreferrer">
  <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
    <path d="M3 14v-2a9 9 0 0 1 18 0v5a4 4 0 0 1-4 4h-5"/><rect x="3" y="11" width="4" height="7" rx="2"/><rect x="17" y="11" width="4" height="7" rx="2"/>
  </svg>
  Get help / Submit a ticket
</a>
</div></footer>
<script src="/mission-control.js"></script>
</body></html>'''


def target(row):
    return event_path(row) if row.get("opportunity") else external(row["url"])


def listing(rows):
    first = rows[0]
    day = date.fromisoformat(first["localStartDay"])
    venue = first.get("venue") or ""
    city = first.get("municipality") or first["region"]
    parts = [venue, city if city.casefold() not in venue.casefold() else ""]
    place = " · ".join(dict.fromkeys(part for part in parts if part))
    icon = "→" if first.get("opportunity") else "↗"
    more = ""
    if len(rows) > 1:
        dates = "".join(f'<li><a href="{esc(target(row))}"><span>{schedule(row)} {icon}</span>'
                        f'{attendance_line(row)}</a></li>' for row in rows[1:])
        label = "date" if len(rows) == 2 else "dates"
        more = f'<details><summary>{len(rows)-1} more {label}</summary><ul>{dates}</ul></details>'
    return f'''<li><a class="entry" href="{esc(target(first))}">
<time datetime="{day.isoformat()}" aria-hidden="true">{day:%b}<strong>{day.day}</strong></time>
<span><strong>{esc(first["title"])}</strong><span>{schedule(first)} · {esc(place)}</span>{attendance_line(first)}</span>
<span aria-hidden="true">{icon}</span></a>{more}</li>'''


def group(rows):
    # Recurring activities keep all their source links under a single visible name.
    groups = defaultdict(list)
    for row in rows:
        key = (row["title"], row.get("venue"), row.get("municipality"), row.get("sourceId"), bool(row.get("opportunity")))
        groups[key].append(row)
    return list(groups.values())


def list_html(groups):
    return '<ul class="entries">' + "".join(map(listing, groups)) + '</ul>'


def page_url(slug, number):
    return "/events/" + slug + (f"-page-{number}" if number > 1 else "")


def pages(slug, number, count):
    links = []
    for i in sorted({1, number-1, number, number+1, count}):
        if 1 <= i <= count:
            current = ' aria-current="page"' if i == number else ""
            links.append(f'<a href="{page_url(slug, i)}" aria-label="Page {i}"{current}>{i}</a>')
    return '<nav class="dir-pages" aria-label="More event dates">' + "".join(links) + "</nav>" if count > 1 else ""


def build(root, feed):
    paths = list(CORE)
    (root / "events").mkdir(exist_ok=True)
    header = navbar(root)
    today = datetime.fromisoformat(feed["updatedAt"].replace("Z", "+00:00")).astimezone(ZoneInfo("America/Toronto")).date().isoformat()
    events = [row for row in feed["events"] if row["localEndDay"] >= today and external(row.get("url"))]
    events.sort(key=lambda row: (max(today, row["localStartDay"]), not row.get("opportunity"), row["start"], row["id"]))
    leads = [row for row in events if row.get("opportunity")]
    sources = {source["id"]: source for source in feed["sources"]}
    regions, interests = defaultdict(list), defaultdict(list)
    for row in events:
        regions[row["region"]].append(row)
        if row["region"] == "Waterloo" and (row.get("municipality") or "").strip().casefold() == "kitchener":
            regions["Kitchener"].append(row)
        for tag in topics(row):
            interests[tag].append(row)

    def publish(path, title, description, body, schema=None, event=False):
        if path in paths or not re.fullmatch(r"/events(?:/[a-z0-9-]+)?", path):
            raise ValueError(f"Invalid or duplicate event page {path}")
        html = frame(header, path, title, description, body, schema, event)
        (root / (path[1:] + ".html")).write_text(html, encoding="utf-8")
        paths.append(path)

    def collection(slug, heading, rows, query):
        groups = group(rows)
        count = (len(groups) + PAGE_SIZE - 1) // PAGE_SIZE
        for page in range(1, count+1):
            chunk = groups[(page-1)*PAGE_SIZE:page*PAGE_SIZE]
            first = chunk[0][0]
            suffix = f" · Page {page}" if page > 1 else ""
            label = f'{len(rows):,} listings'
            if count > 1:
                label += f' · Page {page} of {count}'
            title = heading + suffix
            description = f'{title}. {label}. Find dates, venues and organizer links for {first["title"]} and more.'
            if len(description) > 164:
                description = description[:160].rsplit(" ", 1)[0] + "…"
            body = f'''<nav class="detail-breadcrumbs" aria-label="Breadcrumb"><a href="/events">All regions and interests</a></nav>
<header class="directory-intro"><h1>{esc(heading)}</h1><p>{label}</p>
<a class="secondary-button" href="/explore{esc(query)}#explore">Filter these events</a></header>
{list_html(chunk)}{pages(slug, page, count)}'''
            publish(page_url(slug, page), title, description, body)

    cards, links = [], []
    for name in [*REGIONS[:5], *sorted([*REGIONS[5:], "Kitchener"])]:
        if not regions[name]:
            continue
        slug = name.lower()
        area = {"Simcoe": "Barrie and Innisfil", "Huron": "Goderich and Huron County", "Ottawa": "Ottawa and Nepean",
                "Muskoka": "Huntsville and Muskoka", "Niagara": "St. Catharines and Niagara", "Sudbury": "Greater Sudbury",
                "Waterloo": "Waterloo Region", "London": "London, Ontario"}.get(name, name)
        heading = area + (" Region" if name in ("Peel", "Durham", "York", "Halton") else "") + " events"
        collection(slug, heading, regions[name], "?mode=calendar&region=" + name)
        cards.append(f'<li><a href="/events/{slug}"><strong>{name}</strong><span>{len(regions[name]):,} listings</span></a></li>')
    for slug, name in TOPICS.items():
        if not interests[slug]:
            continue
        heading = "Events for " + name.lower() if slug in AUDIENCES.values() else name
        collection(slug, heading + " in Ontario", interests[slug], "?mode=calendar&focus=" + slug)
        links.append(f'<li><a href="/events/{slug}">{name}</a></li>')
    featured = ""
    if leads:
        collection("opportunities", "GTA and Ontario event opportunities", leads, "")
        preview = []
        for row in leads:
            if row["region"] not in {x["region"] for x in preview}:
                preview.append(row)
        featured = f'''<section><div class="directory-line"><h2>Upcoming opportunities</h2>
<a class="text-button" href="/events/opportunities">View all {len(leads)} opportunities →</a></div>
{list_html([[row] for row in preview[:6]])}</section>'''
    publish("/events", "GTA and Ontario events by region and interest",
            "Browse Toronto, Hamilton, London, Ottawa and other Ontario events. Find upcoming festivals, tech conferences, holiday markets and student events.",
            f'''<header class="directory-intro"><h1>GTA and Ontario events</h1>
<p>{len(events):,} listings across Greater Toronto and Ontario</p>
<a class="primary-button" href="/explore?mode=calendar">Search all events</a></header>
<ul class="directory-regions">{"".join(cards)}</ul>
<section><h2>Browse by interest</h2><ul class="directory-interests">{"".join(links)}</ul></section>{featured}''')
    for event in leads:
        source = sources.get(event.get("sourceId") or event.get("source"), {})
        related = [row for row in leads if row["id"] != event["id"] and row["title"] != event["title"]
                   and (row["region"] == event["region"] or row["opportunity"]["type"] == event["opportunity"]["type"])]
        place = event.get("municipality") or event["region"]
        description = f'{event["title"]} in {place} · {schedule(event)}. ' + (event["opportunity"].get("label") or "See participation details and organizer contacts.")
        if len(description) > 168:
            description = description[:165].rsplit(" ", 1)[0] + "…"
        title = f'{event["title"]} · {place} · {human(event["localStartDay"])}'
        publish(event_path(event), title, description, detail(event, source, related[:3]), event_ld(event, source), True)

    entries = "".join(f"<url><loc>{BASE}{path}</loc></url>\n" for path in paths)
    (root / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + entries + '</urlset>\n')
    missing = '''<header class="directory-intro"><h1>Page unavailable</h1><p>This link may be out of date.</p>
<a class="primary-button" href="/events">Browse current events</a></header>'''
    (root / "404.html").write_text(frame(header, "", "Page unavailable", "Find current GTA events.", missing), encoding="utf-8")
    print(f"{len(paths)} public sitemap URLs including {len(leads)} opportunities and {len(events)} calendar listings.")
    return paths


if __name__ == "__main__":
    public = Path(__file__).resolve().parent / "public"
    build(public, json.loads((public / "data/events.json").read_text(encoding="utf-8")))
