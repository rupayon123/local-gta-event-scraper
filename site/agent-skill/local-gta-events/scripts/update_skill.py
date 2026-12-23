#!/usr/bin/env python3
"""Check the official skill release. Only --apply changes installed files."""

import argparse
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
from threading import Thread
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
from zlib import error as CompressionError

ROOT = Path(__file__).resolve().parents[1]
NAME = "local-gta-events"
BASE = "https://local-gta-event-scraper.pages.dev/downloads/" + NAME
FILES = ("SKILL.md", "scripts/search_events.py", "scripts/radius.py",
         "scripts/reminder.py", "scripts/outreach.py", "scripts/update_skill.py")
METADATA = "RELEASE.json"
MAX_JSON = 16 * 1024
MAX_PACKAGE = 2 * 1024 * 1024
MAX_FILE = 512 * 1024
ERRORS = (OSError, HTTPException, ValueError, RecursionError, BadZipFile, CompressionError)


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def release(files):
    hashes = {path: sha256(files[path]).hexdigest() for path in FILES}
    return {"version": sha256(encode(hashes)).hexdigest()[:16], "files": hashes}


def parse(data, hosted=False):
    value = json.loads(data)
    if not isinstance(value, dict) or not isinstance(value.get("files"), dict):
        raise ValueError("Invalid release manifest.")
    hashes = value["files"]
    if (set(hashes) != set(FILES)
            or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                       for v in hashes.values())
            or value.get("version") != sha256(encode(hashes)).hexdigest()[:16]):
        raise ValueError("Unsupported release. Review the latest ZIP manually.")
    if hosted and not re.fullmatch("[0-9a-f]{64}", str(value.get("archiveSha256", ""))):
        raise ValueError("Missing package checksum.")
    return value


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(suffix, limit, timeout):
    url = BASE + suffix
    request = Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "Local-GTA-Events-Update/1"})
    with build_opener(NoRedirects()).open(request, timeout=timeout) as response:
        if response.url != url or response.status != 200:
            raise ValueError("Unexpected response from the release site.")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Download exceeds the size limit.")
    return data


def installed():
    marker = ROOT / METADATA
    if not marker.is_file() or marker.is_symlink() or marker.stat().st_size > MAX_JSON:
        raise ValueError("Missing release metadata. Install a fresh ZIP from the site.")
    return parse(marker.read_bytes())


def compare(timeout=5):
    local = installed()
    remote = parse(fetch(".json", MAX_JSON, timeout), hosted=True)
    return local, remote


def start_update_check():
    """Overlap a read-only version check with the feed download. Never wait at exit."""
    results = []

    def check():
        try:
            local, remote = compare(timeout=2)
            if local["version"] != remote["version"]:
                results.append({"installed": local["version"], "available": remote["version"],
                                "command": "python3 scripts/update_skill.py --apply"})
        except ERRORS:
            pass

    if (ROOT / METADATA).is_file():
        try:
            Thread(target=check, daemon=True).start()
        except RuntimeError:
            pass
    return lambda: results[0] if results else None


def unpack(data, remote):
    # Never let a path from an archive determine where a file is written.
    if len(data) > MAX_PACKAGE or sha256(data).hexdigest() != remote["archiveSha256"]:
        raise ValueError("ZIP does not match its manifest. Try again after publication.")
    paths = (*FILES, METADATA)
    files = {}
    with ZipFile(BytesIO(data)) as archive:
        if len(archive.infolist()) != len(paths):
            raise ValueError("Unexpected archive entries.")
        for entry in archive.infolist():
            path = entry.filename.removeprefix(NAME + "/")
            if (path not in paths or entry.orig_filename != NAME + "/" + path or path in files
                    or entry.flag_bits & 1 or not stat.S_ISREG(entry.external_attr >> 16)
                    or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or entry.file_size > (MAX_JSON if path == METADATA else MAX_FILE)):
                raise ValueError("Unsafe or unsupported ZIP entry.")
            files[path] = archive.read(entry)
    info = release(files)
    if files[METADATA] != encode(info) or info["files"] != remote["files"]:
        raise ValueError("Installed files would differ from the release manifest.")
    return files


def verify_local(local):
    if (ROOT / "scripts").is_symlink() or installed() != local:
        raise ValueError("Installation changed. Review it before updating.")
    for name in FILES:
        path = ROOT / name
        if (path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE
                or sha256(path.read_bytes()).hexdigest() != local["files"][name]):
            raise ValueError(f"Local changes in {name}. Back them up before reinstalling.")


def install(files, local):
    # Keep personal profiles, reminders and unrelated files in place. Replace
    # metadata last, so an interrupted install cannot claim the new version.
    lock = ROOT / ".update-lock"
    lock.mkdir()
    staged = None
    keep_backup = False
    try:
        verify_local(local)
        staged = Path(tempfile.mkdtemp(prefix=".release-", dir=ROOT))
        paths = (*FILES, METADATA)
        for name in paths:
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(files[name])
            target.chmod((ROOT / name).stat().st_mode & 0o777)
            shutil.copy2(ROOT / name, staged / (name + ".old"))
        verify_local(local)
        moved = []
        try:
            for name in paths:
                os.replace(staged / name, ROOT / name)
                moved.append(name)
        except BaseException:
            for name in reversed(moved):
                try:
                    os.replace(staged / (name + ".old"), ROOT / name)
                except OSError:
                    keep_backup = True
            if keep_backup:
                raise OSError(f"Restore incomplete. Backups remain in {staged}")
            raise
    finally:
        if staged and not keep_backup:
            shutil.rmtree(staged, ignore_errors=True)
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check the published version (default)")
    mode.add_argument("--apply", action="store_true", help="replace unmodified skill files with the verified download")
    args = parser.parse_args()
    try:
        local, remote = compare()
        if local["version"] == remote["version"]:
            print("Skill is current.", local["version"])
        elif args.apply:
            files = unpack(fetch(".zip", MAX_PACKAGE, 15), remote)
            install(files, local)
            print("Updated to", remote["version"] + ". Start a new agent session.")
        else:
            print("Update available.", local["version"], "→", remote["version"])
            print("To install, run python3 scripts/update_skill.py --apply")
        return 0
    except ERRORS as exc:
        print("Skill update failed.", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
