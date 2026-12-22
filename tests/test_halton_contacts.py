from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from kentico_source import _region_row
from published_contacts import combine_contacts
from refresh import public_contacts


EVENT = "https://www.halton.ca/the-region/events/2027/workshop"


class HaltonContactTests(unittest.TestCase):
    def test_use_published_contact_and_preserve_event_page(self):
        for email, office in (
            ("smallbusiness@halton.ca", "Halton Region Small Business Centre"),
            ("clerks@halton.ca", "Halton Regional Clerk"),
            ("AccessHalton@halton.ca", "Access Halton"),
            ("events@halton.ca", "Halton Region"),
        ):
            with self.subTest(email=email):
                row = _region_row({"contactEmail": f" {email} ", "pageURL": EVENT})
                self.assertEqual(row["contacts"], [
                    {"name": office, "email": email, "role": "Event contact", "url": EVENT}
                ])

    def test_do_not_infer_contacts_from_other_fields_or_malformed_values(self):
        for value in (None, [], "a@halton.ca.invalid", "a@halton.ca\nccc@halton.ca", "a@other.ca"):
            with self.subTest(value=value):
                row = _region_row({"summary": "Write to info@halton.ca", "contactEmail": value})
                self.assertFalse(row["contacts"])

    def test_directory_keeps_backup_phone_and_does_not_duplicate_the_same_inbox(self):
        office = {"name": "Access Halton", "email": "accesshalton@halton.ca", "phone": "905-825-6000"}
        directory = {"sources": {"halton-region": [office]}}
        for address, expected in (("smallbusiness@halton.ca", 2), ("AccessHalton@halton.ca", 1)):
            with self.subTest(address=address):
                row = _region_row({"contactEmail": address, "pageURL": EVENT})
                row.update(id="sample", sourceId="halton-region")
                combine_contacts(row, directory, public_contacts)
                self.assertEqual(len(row["contacts"]), expected)
                self.assertEqual(row["contacts"][0]["email"].lower(), address.lower())
                self.assertEqual(row["contacts"][-1]["phone"], office["phone"])
