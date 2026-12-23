"""Public organizer listings and event-level social attendance totals."""

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bentway_source import _section, _text, bentway_rows
from event_sources import TORONTO, SourceError, _jsonld_parse, _load, _with_query, web_url

APPVIEW = "public.api.bsky.app"
AUTHOR_FEED = f"https://{APPVIEW}/xrpc/app.bsky.feed.getAuthorFeed"
ACTOR = re.compile(r"[A-Za-z0-9._:%-]{3,253}")
DID = re.compile(r"did:[a-z]+:[A-Za-z0-9._:%-]{1,240}")
POST_KEY = re.compile(r"[A-Za-z0-9._:~-]{1,80}")
HOST = re.compile(r"(?:[a-z0-9-]+\.)+[a-z0-9-]+")
POSTS = 50
MAX_DETAILS = 15


def _utc_start(value):
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if isinstance(value, datetime) and value.tzinfo is not None:
            return value.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def attach_luma_rsvps(rows, page_url, body=None):
    """Use one public calendar for the whole feed. Unavailable counts leave the events intact."""
    if not isinstance(page_url, str) or not re.fullmatch(r"https://luma\.com/[a-zA-Z0-9._-]+/?", page_url):
        return
    try:
        if body is None:
            body, _ = _load(page_url, allowed_hosts={"luma.com"})
        script = re.search(rb'<script\b[^>]{0,512}\bid="__NEXT_DATA__"[^>]{0,512}>', body)
        if not script:
            return
        end = body.find(b"</script>", script.end())
        if end < 0:
            return
        data = json.loads(body[script.end():end])["props"]["pageProps"]["initialData"]["data"]
        entries = data["events"] if "events" in data else data["upcoming"]["entries"]
    except (SourceError, OSError, ValueError, KeyError, TypeError, RecursionError):
        return
    if not isinstance(entries, list):
        return
    totals = {}
    for entry in entries[:250]:
        event = entry.get("event") if isinstance(entry, dict) else None
        if (not isinstance(event, dict) or event.get("visibility") != "public"
                or event.get("show_guest_list") is not True or event.get("hide_rsvp") is not False):
            continue
        slug = event.get("url")
        start = _utc_start(event.get("start_at"))
        # The aggregate guest count is the event's Going figure. Neither ticket
        # inventory nor the preview avatars or "+N" overflow badge are totals.
        count = entry.get("guest_count")
        if (isinstance(slug, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", slug) and start
                and type(count) is int and 0 < count < 10_000_000):
            totals.setdefault(("https://luma.com/" + slug, start), set()).add(count)
    for row in rows:
        counts = totals.get((row.get("url"), _utc_start(row.get("start"))))
        if counts and len(counts) == 1 and row.get("attendance", {}).get("kind") in {None, "capacity"}:
            row["attendance"] = {"kind": "rsvp", "count": next(iter(counts)), "sourceUrl": row["url"]}


def _approved_link(value, hosts):
    if not isinstance(value, str) or len(value) > 2_048:
        return None
    link = web_url(value)
    if not link:
        return None
    parts = urlsplit(link)
    if parts.scheme != "https" or parts.hostname not in hosts or parts.port not in {None, 443}:
        return None
    query = urlencode([
        (key, entry) for key, entry in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
    ])
    return urlunsplit(parts._replace(fragment="", query=query))


def _post_link(post, record, actor, first_day, last_day):
    author = post.get("author")
    if not isinstance(author, dict) or record.get("reply") is not None:
        return None
    did = author.get("did")
    handle = author.get("handle")
    if not isinstance(did, str) or not DID.fullmatch(did):
        return None
    if actor.startswith("did:"):
        if actor != did:
            return None
    elif not isinstance(handle, str) or handle.lower() != actor.lower():
        return None
    try:
        timestamp = datetime.fromisoformat(record["createdAt"].replace("Z", "+00:00"))
        if timestamp.tzinfo is None or not first_day <= timestamp.astimezone(TORONTO).date() <= last_day:
            return None
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
        return None
    prefix = f"at://{did}/app.bsky.feed.post/"
    uri = post.get("uri")
    if not isinstance(uri, str) or not uri.startswith(prefix):
        return None
    key = uri[len(prefix):]
    if not POST_KEY.fullmatch(key) or key in {".", ".."}:
        return None
    return f"https://bsky.app/profile/{did}/post/{key}"


def _external_links(post, record):
    for embed in (record.get("embed"), post.get("embed")):
        if not isinstance(embed, dict):
            continue
        if embed.get("$type") in ("app.bsky.embed.recordWithMedia", "app.bsky.embed.recordWithMedia#view"):
            embed = embed.get("media")
        if isinstance(embed, dict) and embed.get("$type") in (
            "app.bsky.embed.external", "app.bsky.embed.external#view"
        ):
            external = embed.get("external")
            if isinstance(external, dict):
                yield external.get("uri")
    facets = record.get("facets")
    if isinstance(facets, list):
        for facet in facets[:25]:
            if not isinstance(facet, dict) or not isinstance(facet.get("features"), list):
                continue
            for feature in facet["features"][:4]:
                if isinstance(feature, dict) and feature.get("$type") == "app.bsky.richtext.facet#link":
                    yield feature.get("uri")

    # Some clients omit link facets. Never follow a shortened display label.
    text = record.get("text")
    if isinstance(text, str):
        for match in re.finditer(r"""(?<![\w/])https://[^\s<>"']+""", text[:3000]):
            value = match.group().rstrip(",;:!?)]}")
            if "…" not in value and "..." not in value:
                yield value.rstrip(".")


def _discover_links(feed, actor, hosts, first_day, last_day):
    candidates = {}
    for entry in feed[:POSTS]:
        if not isinstance(entry, dict) or entry.get("reason") or entry.get("reply"):
            continue
        post = entry.get("post")
        if not isinstance(post, dict):
            continue
        record = post.get("record")
        if not isinstance(record, dict) or record.get("$type") != "app.bsky.feed.post":
            continue
        provenance = _post_link(post, record, actor, first_day, last_day)
        if not provenance:
            continue
        for candidate in _external_links(post, record):
            link = _approved_link(candidate, hosts)
            if link:
                parts = urlsplit(link)
                if re.search(r"\.(?:pdf|jpe?g|png|gif|webp|mp4|zip)$", parts.path, re.I):
                    continue
                candidates.setdefault(link, provenance)
    # Spend the small page budget on event links before newer news or fundraising.
    def priority(link):
        path = urlsplit(link).path.lower()
        if re.search(r"/(?:events?|shows?|productions|concerts?|tickets|festivals?|e)/|[-/]market/?$", path):
            return 0
        return 1 if path.strip("/") else 2

    for link in sorted(candidates, key=priority):
        yield link, candidates[link]


def _publisher_rows(page, resolved):
    """Read dated, in-person listings only from known publisher templates."""
    parts = urlsplit(resolved)
    host = parts.hostname.removeprefix("www.")
    if host not in {"oakville.ca", "torontodarkartsmarket.com", "studio180theatre.com", "thebentway.ca"}:
        return
    document = page.decode("utf-8", errors="replace")
    if host == "oakville.ca" and parts.path.rstrip("/").endswith("/holiday-light-displays"):
        # The page has several attractions. Only this one has a documented date range.
        show = re.search(
            r'<h2[^>]*>\s*(Holiday Lights by the Lake)\s*</h2>.{0,1800}?'
            r'<p>Join us at (Coronation Park) from (\w+ \d{1,2}, \d{4}) to (\w+ \d{1,2}, \d{4})\.([^<]*)</p>',
            document, re.S)
        if show:
            start, last = (datetime.strptime(show[i], "%B %d, %Y").date() for i in (3, 4))
            if 0 <= (last - start).days <= 150:
                yield {"title": show[1], "venue": show[2], "municipality": "Oakville",
                       "start": start, "end": last + timedelta(days=1), "url": resolved,
                       "price": "free" if "Admission is free" in show[5] else "unknown",
                       "tags": ["Holiday lights", "Winter", "Family"], "seasonal": True}
        return

    header = re.search(r"<h1\b[^>]*>(.*?)</h1>", document, re.S)
    if not header:
        return
    title = _text(header[1])
    if host == "torontodarkartsmarket.com" and parts.path.rstrip("/").endswith("-market"):
        # The publisher keeps the date, time, venue and street address in one paragraph.
        for paragraph in re.findall(r"<p>(.{1,500}?)</p>", document, re.S):
            lines = [_text(line) for line in re.split(r"<br\s*/?>", paragraph)]
            if len(lines) != 4 or not lines[3].endswith(", Toronto, ON"):
                continue
            day = re.fullmatch(r"(\w+) (\w+ \d{1,2})(?:st|nd|rd|th)?, (\d{4})", lines[0])
            hours = re.fullmatch(r"(\d{1,2}[ap]m)\s*[–-]\s*(\d{1,2}[ap]m)", lines[1], re.I)
            if day and hours:
                start, end = (datetime.strptime(f"{day[2]}, {day[3]} {hour}", "%B %d, %Y %I%p")
                              .replace(tzinfo=TORONTO) for hour in hours.groups())
                if start < end and start.strftime("%A") == day[1]:
                    yield {"title": title, "venue": ", ".join(lines[2:]), "municipality": "Toronto",
                           "start": start, "end": end, "url": resolved, "tags": ["Market", "Vendors"],
                           "price": "free" if "Admission is free." in document else "unknown",
                           "accessibility": ["Fully accessible venue"] if "is fully accessible" in document else []}
                    return
    elif host == "studio180theatre.com" and parts.path.startswith("/productions/"):
        # Talkbacks have explicit dates. A season range alone cannot establish showtimes.
        venue = re.search(r'<div class="location">(.*?)</div>', document, re.S)
        session = re.search(r"<h6>(Cast and Creative Team Talkbacks)</h6>"
                            r'((?:\s*<p class="date">[^<]{1,40}</p>)+)', document)
        if session and venue and "Toronto, ON" in _text(venue[1]):
            for day in re.findall(r'>(\w+ \d{1,2}, \d{4})<', session[2]):
                yield {"title": f"{title} — {session[1]}", "venue": _text(venue[1]),
                       "municipality": "Toronto", "start": datetime.strptime(day, "%B %d, %Y").date(),
                       "url": resolved, "tags": ["Theatre", "Talkback"]}
    elif host == "thebentway.ca" and parts.path.startswith("/event/"):
        yield from bentway_rows(page, resolved)
        schedule = _text(_section(document, "date"))
        venue = _text(_section(document, "location"))
        if not venue.endswith(", Toronto, ON, Canada"):
            return
        # Unlike weekly rentals, the skating season covers every day. Require
        # both published hours blocks before showing one continuous date range.
        if parts.path.rstrip("/") == "/event/winter-skating":
            season = re.fullmatch(r"Date (\w+ \d{1,2}, \d{4}) to (\w+ \d{1,2}, \d{4})", schedule)
            hours = _text(document).partition("Skate Trail Hours")[2][:650]
            if season and all(item in hours for item in ("Daily ", "Monday to Friday", "Saturday, Sunday, Holidays")):
                start, last = (datetime.strptime(day, "%b %d, %Y").date() for day in season.groups())
                if 0 <= (last - start).days <= 150:
                    yield {"title": title, "venue": venue.removeprefix("Location "), "municipality": "Toronto",
                           "start": start, "end": last + timedelta(days=1), "url": resolved,
                           "tags": ["Winter", "Recreation"], "seasonal": True,
                           "price": "free" if "Free to skate." in document else "unknown"}
            return
        weekly = re.fullmatch(
            r"Date (\w+)s, (\w+ \d{1,2}) [–-] (\w+ \d{1,2}), (\d{4})\. "
            r"(\d{1,2}:\d{2} [ap]m) [–-] (\d{1,2}:\d{2} [ap]m)", schedule, re.I)
        if weekly:
            start, last, end = (datetime.strptime(f"{weekly[i]}, {weekly[4]} {weekly[j]}", "%B %d, %Y %I:%M %p")
                                .replace(tzinfo=TORONTO) for i, j in ((2, 5), (3, 5), (2, 6)))
            if (start.strftime("%A") == last.strftime("%A") == weekly[1] and start < end
                    and 0 <= (last - start).days <= 150):
                while start <= last:
                    yield {"title": title, "venue": venue.removeprefix("Location "), "municipality": "Toronto",
                           "start": start, "end": end, "url": resolved, "tags": ["Recreation"],
                           "price": "free" if "free rental" in title.casefold() else "unknown"}
                    start += timedelta(weeks=1)
                    end += timedelta(weeks=1)


def bluesky_rows(source, today):
    actor = source.get("actor")
    if not isinstance(actor, str) or not ACTOR.fullmatch(actor):
        raise SourceError("Bluesky source requires a configured organizer actor")
    configured_hosts = source.get("allowedHosts")
    if not isinstance(configured_hosts, list):
        raise SourceError("Bluesky source requires an organizer host allowlist")
    hosts = frozenset(
        host.lower() for host in configured_hosts if isinstance(host, str) and HOST.fullmatch(host.lower())
    )
    if not hosts:
        raise SourceError("Bluesky source requires an organizer host allowlist")
    recent_days = min(max(int(source.get("recentDays", 45)), 1), 120)
    detail_limit = min(max(int(source.get("maxDetails", 8)), 1), MAX_DETAILS)
    first_day = today - timedelta(days=recent_days - 1)
    url = _with_query(AUTHOR_FEED, {"actor": actor, "filter": "posts_no_replies", "limit": POSTS})
    body, _ = _load(url, allowed_hosts={APPVIEW})
    payload = json.loads(body)
    if not isinstance(payload, dict) or not isinstance(payload.get("feed"), list):
        raise SourceError("Bluesky returned an unexpected organizer feed")

    links = list(_discover_links(payload["feed"], actor, hosts, first_day, today))[:detail_limit]
    successful = 0
    for link, post_link in links:
        try:
            page, resolved = _load(link, allowed_hosts=hosts)
            rows, _ = _jsonld_parse(page, resolved)
            if not rows:
                rows = list(_publisher_rows(page, resolved))
        except (SourceError, ValueError, OverflowError):
            continue
        successful += 1
        for row in rows:
            if not row.get("municipality"):
                continue
            # Ticket links in page metadata can name third parties. Keep the organizer's
            # verified page as the fallback and don't dereference a second link.
            row["url"] = _approved_link(row.get("url"), hosts) or resolved
            row["discoveryPlatform"] = "Bluesky"
            row["discoveryUrl"] = post_link
            yield row
    if links and not successful:
        raise SourceError("Bluesky event pages could not be reached")
