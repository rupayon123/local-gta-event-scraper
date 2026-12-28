"""Check bounded Canadian publisher responses against the requested Toronto window."""

from datetime import date, datetime, timedelta, timezone
import json
import re
import time
from urllib.parse import parse_qs, urlsplit

from event_sources import SourceError, _tribe_rows

HOST = "local-gta-event-scraper.pages.dev"
REGIONAL_IDS = {"kitchener-themuseum", "conservation-halton", "credit-valley-terra-cotta", "halton-region",
                "conestoga-public-events", "uog-csa", "fanshawe-student-union", "ottawa-cohere-centre",
                "barrie-community", "innisfil-community", "explore-huntsville-events"}


def regional_rows(source, start, end, load):
    calendar = source["id"]
    if calendar not in REGIONAL_IDS:
        raise SourceError("Unsupported regional calendar")

    def read(page=None):
        path = f"https://{HOST}/api/calendars/{calendar}" + (f"/{page}" if page else "")
        for attempt in range(2):
            try:
                body, resolved = load(path, allowed_hosts={HOST})
                break
            except SourceError as error:
                if attempt == 0 and re.search(r"\bHTTP 5\d\d\b", str(error)):
                    time.sleep(2)
                    continue
                raise
        response = json.loads(body)
        if (resolved != path or response.get("id") != calendar or response.get("page") != (page or 1)
                or response.get("start") != start.isoformat() or response.get("end") != end.isoformat()):
            raise SourceError("Regional calendar window or publisher mismatch")
        checked = datetime.fromisoformat(response["checkedAt"].replace("Z", "+00:00"))
        if not checked.tzinfo or not timedelta(minutes=-2) <= datetime.now(timezone.utc) - checked <= timedelta(minutes=35):
            raise SourceError("Regional calendar check is stale")
        if not response.get("data"):
            raise SourceError("Unverified regional calendar")
        return response["data"]

    if calendar in {"conservation-halton", "credit-valley-terra-cotta", "ottawa-cohere-centre",
                    "explore-huntsville-events"}:
        expected = None
        seen = set()

        def pages(url):
            nonlocal expected
            n = int(parse_qs(urlsplit(url).query)["page"][0])
            result = read(n)
            items, total = result["events"], result["total"]
            if expected is None:
                expected = total
            if (not isinstance(total, int) or total != expected or not items
                    or not n <= result["total_pages"] <= 12
                    or bool(result["next_rest_url"]) != (n < result["total_pages"])):
                raise SourceError("Inconsistent regional pages")
            seen.update((item["id"], item["start_date"]) for item in items)
            return json.dumps(result).encode(), url

        rows = list(_tribe_rows(source, start, end, load=pages))
        if expected != len(seen):
            raise SourceError("Missing or duplicate regional listings")
        return rows

    data = read()
    if calendar == "kitchener-themuseum":
        from event_sources import _ical_rows
        if not isinstance(data, dict) or not isinstance(data.get("ics"), str):
            raise SourceError("Invalid Kitchener schedule")
        return list(_ical_rows(data["ics"].encode(), source, start, end))
    if calendar == "fanshawe-student-union":
        from london_campus import london_ical
        if (not isinstance(data, dict) or not isinstance(data.get("ics"), str) or not isinstance(data.get("links"), list)
                or not all(re.fullmatch(r"https://www\.fsu\.ca/eventInfo/[A-Za-z0-9_-]+", url) for url in data["links"])):
            raise SourceError("Invalid Fanshawe campus events")
        return london_ical(source, start, end, data["ics"].encode(), set(data["links"]))
    if not isinstance(data, list):
        raise SourceError("Invalid regional event list")
    if calendar in {"barrie-community", "innisfil-community"}:
        host = urlsplit(source["url"]).netloc
        if len(data) > 900 or any(not row.get("title") or not row.get("start")
                                  or not row.get("url", "").startswith("https://" + host + "/") for row in data):
            raise SourceError("Unexpected municipal listing")
        return data
    if calendar == "halton-region":
        from kentico_source import _region_row
        return [_region_row(item) for item in data]
    if calendar == "uog-csa":
        from guelph_campus import union_sessions
        return union_sessions(data, source["url"])

    from waterloo_colleges import college_event
    events = []
    for row in data:
        day = date.fromisoformat(row["day"])
        if (not start <= day < end or not re.fullmatch(
                rf"https://blogs1\.conestogac\.on\.ca/events/{day:%Y/%m}/[\w-]+\.php", row["url"])):
            raise SourceError("Invalid Conestoga detail")
        events.extend(college_event(day, row["time"], row["title"], row["venue"], row["url"]))
    return events
