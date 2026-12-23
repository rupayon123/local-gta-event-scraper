import contextlib
from datetime import date, datetime, timedelta
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest

from icalendar import Calendar
import recurring_ical_events


script = Path(__file__).resolve().parents[1] / "site/agent-skill/local-gta-events/scripts/reminder.py"
spec = importlib.util.spec_from_file_location("reminder", script)
reminder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reminder)


class SkillReminderTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "brief.ics"

    def run_script(self, *options, frequency="weekly", start="2027-01-04"):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            reminder.main(["--frequency", frequency, "--start", start, "--time", "09:30",
                           "--output", str(self.output), *options])
        return Calendar.from_ical(self.output.read_bytes())

    def test_biweekly_alarm_and_inclusive_end(self):
        calendar = self.run_script("--interval", "2", "--until", "2027-02-01")
        event, = calendar.walk("VEVENT")
        self.assertEqual(event.decoded("DTSTART"), datetime(2027, 1, 4, 9, 30))
        alarm, = event.walk("VALARM")
        self.assertEqual(alarm.decoded("TRIGGER"), timedelta())
        self.assertEqual(alarm["ACTION"], "DISPLAY")
        self.assertIn(reminder.DEFAULT_PROMPT, str(event["DESCRIPTION"]))
        self.assertIn(reminder.SITE, str(event["DESCRIPTION"]))
        self.assertNotIn("ATTENDEE", event)
        instances = recurring_ical_events.of(calendar).between(date(2027, 1, 1), date(2027, 3, 1))
        self.assertEqual([e.decoded("DTSTART") for e in instances],
                         [datetime(2027, 1, 4, 9, 30), datetime(2027, 1, 18, 9, 30), datetime(2027, 2, 1, 9, 30)])

    def test_monthly_short_months(self):
        calendar = self.run_script(frequency="monthly", start="2028-01-31")
        instances = recurring_ical_events.of(calendar).between(date(2028, 1, 1), date(2028, 5, 1))
        self.assertEqual([e.decoded("DTSTART").day for e in instances], [31, 29, 31, 30])

    def test_prompt_folding_escaping_no_invites(self):
        prompt = ("Café 🌱, local; " * 12) + "\\test\r\nATTENDEE:mailto:test@example.org"
        event, = self.run_script("--prompt", prompt, frequency="daily").walk("VEVENT")
        self.assertNotIn("ATTENDEE", event)
        self.assertIn(prompt.replace("\r\n", "\n"), str(event["DESCRIPTION"]))
        payload = self.output.read_bytes()
        self.assertTrue(payload.endswith(b"\r\n"))
        for line in payload.split(b"\r\n"):
            self.assertLessEqual(len(line), 75)
            self.assertNotIn("\n", line.decode())
        self.assertIn(b"RRULE:FREQ=DAILY;INTERVAL=1", payload)

    def test_no_clobber_and_repeatable_uid(self):
        uid = self.run_script().walk("VEVENT")[0]["UID"]
        initial = self.output.read_bytes()
        with self.assertRaises(SystemExit):
            self.run_script("--interval", "2")
        self.assertEqual(self.output.read_bytes(), initial)
        self.assertEqual(uid, self.run_script("--force").walk("VEVENT")[0]["UID"])
        self.assertNotEqual(uid, self.run_script("--force", "--interval", "2").walk("VEVENT")[0]["UID"])

    def test_invalid_schedule_writes_nothing(self):
        for args in [("--interval", "0"), ("--time", "24:00"), ("--until", "2026-01-15"),
                     ("--start", "2027-02-31"), ("--prompt", " "), ("--prompt", "hello\x00")]:
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.run_script(*args)
            self.assertFalse(self.output.exists())
