"""Read TCCSA's shared public calendar once, then select each centre by its category."""
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs, urlsplit

from event_sources import SourceError


_lock = Lock()
_recent = None


def _shared_rows(endpoint, start, end, tribe_rows):
    global _recent
    # A single queue protects the publisher from four simultaneous expensive
    # queries. Cache a complete, paginated snapshot only for this collection burst.
    key = (endpoint, start, end, tribe_rows)
    with _lock:
        if _recent is not None and _recent[0] == key and monotonic() < _recent[1]:
            if _recent[3]:
                raise SourceError(_recent[3])
            return _recent[2]
        try:
            rows = tuple(tribe_rows({"url": endpoint}, start, end))
            if rows and not any(row.get("_categoryIds") for row in rows):
                raise SourceError("TCCSA calendar did not include centre categories")
        except SourceError as error:
            # Let queued readers share a publisher outage. A later retry will
            # fetch from the publisher again, never reuse an incomplete page.
            _recent = (key, monotonic() + 3, (), str(error))
            raise
        _recent = (key, monotonic() + 120, rows, None)
        return rows


def tccsa_rows(source, window_start, window_end, tribe_rows):
    parts = urlsplit(source["url"])
    filters = parse_qs(parts.query)
    if parts.hostname != "tccsa.on.ca" or set(filters) != {"categories"}:
        raise SourceError("Expected a TCCSA centre calendar")
    categories = {key for group in filters["categories"] for key in group.split(",")}
    if not all(key.isdecimal() for key in categories):
        raise SourceError("Invalid TCCSA centre categories")
    endpoint = parts._replace(query="", fragment="").geturl()
    for row in _shared_rows(endpoint, window_start, window_end, tribe_rows):
        if not categories.isdisjoint(row.get("_categoryIds", ())):
            yield row
