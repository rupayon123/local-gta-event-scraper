"""Public Toronto Metropolitan University monthly student event calendars."""
import json
import re
from datetime import datetime, timedelta

HOST = "www.torontomu.ca"
# Department contacts published on the two university calendars.
CONTACTS = {
    "tmu-winter-orientation": ("Student Life and Learning Support", "slls@torontomu.ca"),
    "tmu-engineering": ("First-Year Engineering Office", "firstyeareng@torontomu.ca"),
}
CALENDAR = re.compile(r'new calendar\("[^"]+",\s*"(/content/ryerson/[a-zA-Z0-9/_:-]+/rescalendar[^"]*)"')


def tmu_rows(source, window_start, window_end, load):
    page, _ = load(source["url"], allowed_hosts={HOST})
    path = CALENDAR.search(page.decode("utf8"))
    if not path:
        raise ValueError("TMU calendar missing")
    contacts = []
    if source.get("id") in CONTACTS:
        department, email = CONTACTS[source["id"]]
        contacts.append({"name": department, "role": "Student enquiries",
                         "email": email, "url": source["url"]})
    month = window_start.replace(day=1)
    seen = set()
    while month < window_end:
        url = f"https://{HOST}{path[1]}.data.{month.month}.{month.year}.json"
        body, _ = load(url, allowed_hosts={HOST})
        for entry in json.loads(body)["items"]:
            slug = entry["url"]
            if not slug.startswith("/content/ryerson/") or slug in seen:
                continue
            seen.add(slug)
            if re.search(r"\b(deadline|closed|last day|first day of classes|enrolment period|grade release|waitlist)\b", entry["name"], re.I):
                continue
            venue = entry.get("location", "")
            if re.search(r"\b(online|zoom|virtual|brampton|ottawa)\b", venue, re.I):
                continue
            start, end = (datetime.strptime(entry[key], "%a %b %d %Y %H:%M:%S GMT%z") for key in ("start", "end"))
            if "(All Day)" in entry.get("period", ""):
                start = start.date()
                end = start + timedelta(days=int(entry["duration"]))
            yield {"title": entry["name"], "start": start, "end": end,
                   "venue": venue, "contacts": contacts,
                   "description": entry.get("description") or entry.get("txt", ""),
                   "url": f"https://{HOST}/{slug.removeprefix('/content/ryerson/').strip('/')}/"}
        month = (month + timedelta(days=32)).replace(day=1)
