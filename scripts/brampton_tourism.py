"""Extract public cards in the Experience Brampton tourism directory."""
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit

from event_sources import TORONTO, SourceError, web_url


class _Cards(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.row = None
        self.target = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        classes = (attr.get("class") or "").split()
        if "post-card--sc_event" in classes:
            self.row = {}
            self.target = None
        if self.row is None:
            return
        if tag == "a" and "card-link" in classes:
            url = web_url(attr.get("href"), "https://experiencebrampton.ca/")
            if url and urlsplit(url).hostname == "experiencebrampton.ca" and "/events/" in urlsplit(url).path:
                self.row["url"] = url
        element_id = attr.get("id") or ""
        if element_id.endswith("-eyebrow"):
            self.target = ("category", tag)
        elif element_id.endswith("-title"):
            self.target = ("title", tag)
        elif tag == "time" and attr.get("datetime"):
            try:
                # The listing labels wall times with +00:00, but its matching event
                # detail pages display these exact hours in local Brampton time.
                start = datetime.fromisoformat(attr["datetime"])
                self.row["start"] = (start.replace(tzinfo=TORONTO) if start.utcoffset() is None
                                     or not start.utcoffset() else start.astimezone(TORONTO))
            except ValueError:
                pass
        elif tag == "span" and "start" in self.row and "sm:inline-flex" in classes:
            self.target = ("venue", tag)

    def handle_data(self, data):
        if self.target and self.row is not None:
            key = self.target[0]
            self.row[key] = self.row.get(key, "") + data

    def handle_endtag(self, tag):
        if self.target and self.target[1] == tag:
            self.target = None
        if tag == "li" and self.row is not None:
            if all(self.row.get(key) for key in ("url", "start", "title")):
                self.rows.append(self.row)
            self.row = None
            self.target = None


def brampton_rows(source, load):
    body, _ = load(source["url"])
    parser = _Cards()
    parser.feed(body.decode("utf-8", errors="replace"))
    parser.close()
    if not parser.rows:
        raise SourceError("No event cards in the Experience Brampton directory")
    return parser.rows
