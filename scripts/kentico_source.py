"""Read public event calendars from Halton municipal Kentico sites."""

import json
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def kentico_rows(source, window_start, window_end, load):
    """Yield event facts from the same date range endpoint as the calendar page."""
    endpoint = urlsplit(source["url"])
    params = dict(parse_qsl(endpoint.query, keep_blank_values=True))
    calendar_path = source.get("calendarPath")
    if calendar_path:
        params.update(path=calendar_path, startDate=window_start.isoformat(), endDate=window_end.isoformat())
    else:
        params.update(start=window_start.isoformat(), end=window_end.isoformat())
    url = urlunsplit(endpoint._replace(query=urlencode(params)))
    body, _ = load(url)
    records = json.loads(body)
    if not isinstance(records, list):
        raise ValueError("Kentico calendar response should be an array")

    for item in records:
        if not isinstance(item, dict):
            continue
        if calendar_path:
            yield _region_row(item)
        else:
            yield _tourism_row(item)


def _event_dates(start, end, all_day):
    if all_day is True:
        start = start[:10] if isinstance(start, str) else start
        end = end[:10] if isinstance(end, str) else end
    return start, end


def _region_contacts(item):
    """Use only the published contact field on the regional event."""
    email = item.get("contactEmail")
    if not isinstance(email, str):
        return []
    email = email.strip()
    if not re.fullmatch(r"[\w.+-]+@halton\.ca", email, re.I | re.ASCII):
        return []
    name = {
        "accesshalton@halton.ca": "Access Halton",
        "clerks@halton.ca": "Halton Regional Clerk",
        "smallbusiness@halton.ca": "Halton Region Small Business Centre",
    }.get(email.casefold(), "Halton Region")
    return [{"name": name, "role": "Event contact", "email": email, "url": item.get("pageURL")}]


def _region_row(item):
    start, end = _event_dates(item.get("startDate"), item.get("endDate"), item.get("eventAllDay"))
    return {
        "externalId": item.get("nodeID"),
        "title": item.get("title"),
        "start": start,
        "end": end,
        "venue": item.get("address"),
        "municipality": item.get("city"),
        "url": item.get("pageURL"),
        "online": item.get("isOnline"),
        "description": item.get("summary"),
        "price": _listed_price(item.get("price")),
        "status": item.get("status"),
        "contacts": _region_contacts(item),
    }


def _tourism_row(item):
    start, end = _event_dates(item.get("start"), item.get("end"), item.get("allDay"))
    details = item.get("extendedProps")
    if not isinstance(details, dict):
        details = {}
    return {
        "externalId": item.get("id"),
        "title": item.get("title"),
        "start": start,
        "end": end,
        "venue": details.get("location"),
        "url": details.get("link"),
        "online": details.get("onlineOnly"),
        "category": details.get("category"),
        "description": details.get("summary"),
        "price": _listed_price(details.get("price")),
        "status": item.get("status"),
    }


def _listed_price(value):
    if not isinstance(value, str):
        return "unknown"
    price = value.strip().lower()
    if price in {"free", "no charge", "no cost"}:
        return "free"
    amount = re.match(r"(?:cad\s*)?\$([0-9]+(?:\.[0-9]{1,2})?)(?![\d.])", price)
    if amount and float(amount[1]) > 0:
        return "paid"
    return "unknown"
