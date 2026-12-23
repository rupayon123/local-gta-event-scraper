#!/usr/bin/env python3
"""Write a local calendar reminder to request a fresh event brief."""
import argparse
from datetime import date, datetime, timezone
import os
from pathlib import Path
import re
import tempfile
from uuid import NAMESPACE_URL, uuid5

SITE = "https://local-gta-event-scraper.pages.dev/explore"
DEFAULT_PROMPT = (
    "Use local-gta-events to shortlist upcoming events for my business in the next four weeks. "
    "Include attendance evidence, organizer contacts, deadlines and next steps. "
    "Draft first outreach for my review. Leave everything unsent."
)


def calendar_text(value):
    return (value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n"))


def fold(line):
    """Fold iCalendar lines at 75 octets without splitting UTF-8 characters."""
    parts = [bytearray()]
    for char in line:
        encoded = char.encode("utf-8")
        if len(parts[-1]) + len(encoded) > 75:
            parts.append(bytearray(b" "))
        parts[-1].extend(encoded)
    return b"\r\n".join(parts)


def calendar(args):
    # Floating dates follow the calendar's local clock across daylight saving changes.
    start = args.start.isoformat().replace("-", "") + "T" + args.time.replace(":", "") + "00"
    rule = f"FREQ={args.frequency.upper()};INTERVAL={args.interval}"
    if args.frequency == "monthly" and args.start.day > 28:
        # Keep a monthly review even when a month has fewer days than the first.
        days = ",".join(map(str, range(28, args.start.day + 1)))
        rule += f";BYMONTHDAY={days};BYSETPOS=-1"
    if args.until:
        rule += ";UNTIL=" + args.until.isoformat().replace("-", "") + "T235959"
    uid = uuid5(NAMESPACE_URL, "\n".join([SITE, start, rule, args.prompt]))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    description = "Ask your agent for a fresh brief.\n\n" + args.prompt + "\n\nBrowse events\n" + SITE
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Local GTA & Ontario Event Hunter//Outreach reminders//EN",
        "BEGIN:VEVENT", f"UID:{uid}@local-gta-event-scraper.pages.dev", "DTSTAMP:" + stamp,
        "DTSTART:" + start, "DURATION:PT15M", "RRULE:" + rule, "TRANSP:TRANSPARENT",
        "SUMMARY:Review upcoming events for outreach", "DESCRIPTION:" + calendar_text(description),
        "URL:" + SITE, "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:PT0S",
        "DESCRIPTION:Ask your agent for a fresh event brief", "END:VALARM", "END:VEVENT", "END:VCALENDAR",
    ]
    return b"\r\n".join(fold(line) for line in lines) + b"\r\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--time", required=True, metavar="HH:MM", help="local 24-hour time")
    parser.add_argument("--frequency", required=True, choices=("daily", "weekly", "monthly"),
                        help="monthly reminders use the last available day in shorter months")
    parser.add_argument("--interval", type=int, default=1, help="use 2 with weekly for every other week")
    parser.add_argument("--until", type=date.fromisoformat, metavar="YYYY-MM-DD", help="inclusive end date")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="text visible to everyone with calendar access")
    parser.add_argument("--output", type=Path, required=True, help="local .ics file")
    parser.add_argument("--force", action="store_true", help="replace an existing .ics file")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", args.time):
        parser.error("--time must be in HH:MM format from 00:00 through 23:59")
    if not 1 <= args.interval <= 2147483647:
        parser.error("--interval must be a positive iCalendar integer")
    if args.until and args.until < args.start:
        parser.error("--until must be on or after --start")
    if not args.prompt.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", args.prompt):
        parser.error("--prompt must contain readable text")
    if args.output.suffix.lower() != ".ics":
        parser.error("--output must be an .ics file")
    try:
        payload = calendar(args)
        if args.force:
            with tempfile.TemporaryDirectory(dir=args.output.parent) as staging:
                temporary = Path(staging) / "reminder.ics"
                temporary.write_bytes(payload)
                os.replace(temporary, args.output)
        else:
            with args.output.open("xb") as handle:
                handle.write(payload)
    except FileExistsError:
        parser.error("file exists, use a new output name or --force to replace it")
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))
    print(f"Created {args.output}. Review and import it into your calendar to receive reminders. "
          "The reminder prompts you to run the skill. It does not run a search or send messages.")


if __name__ == "__main__":
    main()
