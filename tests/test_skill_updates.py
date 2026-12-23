"""Release, installation and recovery use local fixtures, never a live service."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hosting/pages"))
import package_skill
from package_skill import updater as u


class SkillUpdates(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "local-gta-events"
        self.output = Path(folder.name) / "output"
        self.installed = Path(folder.name) / "installed"
        for name in u.FILES:
            file = self.source / name
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_text("initial " + name)
        (self.source / "personal-notes.txt").write_text("not for publication")
        self.old = package_skill.package(self.source, self.output)
        self.original = u.unpack(self.zip_bytes(), self.old)
        for name, content in self.original.items():
            file = self.installed / name
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_bytes(content)
        (self.installed / "targets.txt").write_text("my targets")
        root = patch.object(u, "ROOT", self.installed)
        root.start()
        self.addCleanup(root.stop)

    def zip_bytes(self):
        return (self.output / "local-gta-events.zip").read_bytes()

    def next_release(self):
        (self.source / "SKILL.md").write_text("fresh guidance")
        (self.source / "scripts/outreach.py").write_text("new version")
        remote = package_skill.package(self.source, self.output)
        return remote, u.unpack(self.zip_bytes(), remote)

    def test_build_is_deterministic_and_releases_only_known_paths(self):
        self.assertEqual(self.old, package_skill.package(self.source, self.output))
        self.assertEqual(set(self.original), set(u.FILES) | {u.METADATA})
        self.assertEqual(u.installed()["version"], self.old["version"])
        self.assertNotEqual(self.next_release()[0]["version"], self.old["version"])

    def test_check_is_read_only_and_apply_preserves_unknown_files(self):
        remote, files = self.next_release()
        data = {".json": u.encode(remote), ".zip": self.zip_bytes()}
        stdout = StringIO()
        with patch.object(u, "fetch", side_effect=lambda suffix, *args: data[suffix]) as fetch:
            with redirect_stdout(stdout), patch("sys.argv", ["update_skill.py", "--check"]):
                self.assertEqual(u.main(), 0)
            self.assertIn(remote["version"], stdout.getvalue())
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(u.installed()["version"], self.old["version"])
            with redirect_stdout(stdout), patch("sys.argv", ["update_skill.py", "--apply"]):
                self.assertEqual(u.main(), 0)
        for name, contents in files.items():
            self.assertEqual((self.installed / name).read_bytes(), contents)
        self.assertEqual((self.installed / "targets.txt").read_text(), "my targets")

    def test_local_customizations_are_not_overwritten(self):
        remote, files = self.next_release()
        custom = self.installed / "SKILL.md"
        custom.write_text("custom")
        with self.assertRaisesRegex(ValueError, "Local changes"):
            u.install(files, u.installed())
        self.assertEqual(custom.read_text(), "custom")
        self.assertNotEqual(u.installed()["version"], remote["version"])

    def test_bad_package_path_or_digest_is_rejected(self):
        with self.assertRaises(ValueError):
            u.unpack(self.zip_bytes() + b"!", self.old)
        buf = BytesIO()
        with ZipFile(buf, "w") as bundle:
            for name, content in self.original.items():
                bundle.writestr(u.NAME + "/" + ("../marker" if name == "SKILL.md" else name), content)
        unsafe = buf.getvalue()
        with self.assertRaises(ValueError):
            u.unpack(unsafe, dict(self.old, archiveSha256=sha256(unsafe).hexdigest()))
        with self.assertRaises(ValueError):
            u.parse(u.encode(dict(self.old, files={"extra.py": "x" * 64})), hosted=True)

    def test_mid_install_error_rolls_back(self):
        _, files = self.next_release()
        original_replace = os.replace
        failed = False

        def replace(source, target):
            nonlocal failed
            if target == self.installed / "scripts/outreach.py" and not failed:
                failed = True
                raise OSError("simulated write error")
            original_replace(source, target)

        with patch("os.replace", side_effect=replace), self.assertRaisesRegex(OSError, "simulated"):
            u.install(files, u.installed())
        for name, content in self.original.items():
            self.assertEqual((self.installed / name).read_bytes(), content)

    def test_advisory_is_nonblocking_and_tolerates_offline(self):
        started, unblock, stopped = Event(), Event(), Event()

        def offline(*args):
            started.set()
            unblock.wait(2)
            stopped.set()
            raise OSError("offline")

        with patch.object(u, "fetch", side_effect=offline):
            check = u.start_update_check()
            self.assertTrue(started.wait(1))
            self.assertIsNone(check())
            self.assertFalse(stopped.is_set())
            unblock.set()
            self.assertTrue(stopped.wait(1))
        self.assertIsNone(check())

    def test_advisory_only_offers_a_changed_version(self):
        remote, _ = self.next_release()

        class ImmediateThread:
            def __init__(self, target, **options):
                self.start = target

        for version, expected in [(self.old, None), (remote, remote["version"])]:
            with patch.object(u, "Thread", ImmediateThread), patch.object(u, "fetch", return_value=u.encode(version)):
                notice = u.start_update_check()()
            self.assertEqual((notice or {}).get("available"), expected)
            self.assertEqual(u.installed()["version"], self.old["version"])
