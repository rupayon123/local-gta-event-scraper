"""Discover event links in public Bluesky posts from configured organizers."""

import json
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from event_sources import TORONTO, SourceError, _jsonld_parse, _load, _with_query, web_url

APPVIEW = "public.api.bsky.app"
AUTHOR_FEED = f"https://{APPVIEW}/xrpc/app.bsky.feed.getAuthorFeed"
ACTOR = re.compile(r"[A-Za-z0-9._:%-]{3,253}")
DID = re.compile(r"did:[a-z]+:[A-Za-z0-9._:%-]{1,240}")
POST_KEY = re.compile(r"[A-Za-z0-9._:~-]{1,80}")
HOST = re.compile(r"(?:[a-z0-9-]+\.)+[a-z0-9-]+")
POSTS = 50
MAX_DETAILS = 15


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
    except (AttributeError, KeyError, ValueError):
        return None
    if timestamp.tzinfo is None or not first_day <= timestamp.astimezone(TORONTO).date() <= last_day:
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
    embed = record.get("embed")
    if isinstance(embed, dict):
        if embed.get("$type") == "app.bsky.embed.recordWithMedia":
            embed = embed.get("media")
        if isinstance(embed, dict) and embed.get("$type") == "app.bsky.embed.external":
            external = embed.get("external")
            if isinstance(external, dict):
                yield external.get("uri")
    embed = post.get("embed")
    if isinstance(embed, dict) and embed.get("$type") == "app.bsky.embed.external#view":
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


def _discover_links(feed, actor, hosts, first_day, last_day):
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
                yield link, provenance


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

    seen = set()
    successful = 0
    for link, post_link in _discover_links(payload["feed"], actor, hosts, first_day, today):
        if link in seen:
            continue
        if len(seen) >= detail_limit:
            break
        seen.add(link)
        try:
            page, resolved = _load(link, allowed_hosts=hosts)
            rows, _ = _jsonld_parse(page, resolved)
            if not rows and urlsplit(resolved).hostname in {"thebentway.ca", "www.thebentway.ca"}:
                from bentway_source import bentway_rows

                rows = list(bentway_rows(page, resolved))
        except SourceError:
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
    if seen and not successful:
        raise SourceError("Bluesky event pages could not be reached")
