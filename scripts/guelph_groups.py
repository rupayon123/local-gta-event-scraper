"""University of Guelph's public GryphLife calendar for the CSA and its Clubs Office."""
import re

from icalendar import Calendar

from event_sources import MAX_ROWS, SourceError, _cancelled, _date_value, _local_instant, clean_text


# Group IDs from https://uoguelph.campusgroups.com/home/events/ (Group filter).
CSA_FEED = "https://uoguelph.campusgroups.com/ics?group_ids=35444,35453&school=uoguelph"
ORGANIZERS = {"Central Student Association", "CSA Clubs Office"}


def csa_backup_rows(window_start, window_end, load):
    body, _ = load(CSA_FEED)
    try:
        calendar = Calendar.from_ical(body)
    except (ValueError, TypeError, UnicodeError) as exc:
        raise SourceError("Invalid GryphLife calendar") from exc
    entries = calendar.walk("VEVENT")
    if len(entries) > MAX_ROWS:
        raise SourceError("GryphLife calendar exceeded the entry limit")
    rows = []
    for entry in entries:
        organizer = getattr(entry.get("ORGANIZER"), "params", {}).get("CN")
        if organizer not in ORGANIZERS or _cancelled(entry.get("STATUS")):
            continue
        url = str(entry.get("URL", ""))
        if not re.fullmatch(r"https://uoguelph\.campusgroups\.com/rsvp\?id=\d+", url):
            continue
        title = clean_text(entry.get("SUMMARY"), 160)
        # CampusGroups appends the group's street address to the venue. Keep the
        # same venue as the CSA listing to preserve saved IDs across publishers.
        venue = clean_text(entry.get("LOCATION"), 320).split(", 50 Stone Road East,")[0]
        if not title or re.search(r"\b(?:virtual|online|zoom)\b", title + " " + venue, re.I):
            continue
        if not re.search(r"\b(?:Guelph|University Cent(?:re|er)|Gryphon|the Bullring|UC Courtyard)\b", venue, re.I):
            continue
        start = _date_value(entry.decoded("DTSTART", None))
        end = _date_value(entry.decoded("DTEND", None))
        if start is None or _local_instant(start) >= _local_instant(window_end):
            continue
        if end is None or _local_instant(end) <= max(_local_instant(window_start), _local_instant(start)):
            continue
        row = dict(title=title, url=url, start=start, end=end, venue=venue)
        if organizer == "CSA Clubs Office":
            row["contacts"] = [dict(name="CSA Clubs", role="Club inquiries", email="csaclubs@uoguelph.ca",
                                    url="https://csaonline.ca/services/csa-clubs/")]
        rows.append(row)
    # This backup covers published group listings only. An empty or unrecognized
    # feed cannot prove the full association calendar is empty.
    if not rows:
        raise SourceError("No verifiable CSA dates on GryphLife")
    return rows
