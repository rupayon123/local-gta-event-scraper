"""Publish the downloadable Agent Skill and a deterministic release manifest."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

PAGES = Path(__file__).resolve().parent
SKILL = PAGES.parents[1] / "site/agent-skill/local-gta-events"
sys.path.insert(0, str(SKILL / "scripts"))
import update_skill as updater


def package(source, output):
    files = {name: (source / name).read_bytes() for name in updater.FILES}
    manifest = updater.release(files)
    files[updater.METADATA] = updater.encode(manifest)
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            entry = ZipInfo(updater.NAME + "/" + name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
    data = buffer.getvalue()
    manifest["archiveSha256"] = sha256(data).hexdigest()
    # Reject bad release artifacts before the publication step can start.
    updater.unpack(data, updater.parse(updater.encode(manifest), hosted=True))
    output.mkdir(parents=True, exist_ok=True)
    (output / (updater.NAME + ".zip")).write_bytes(data)
    (output / (updater.NAME + ".json")).write_bytes(updater.encode(manifest))
    return manifest


if __name__ == "__main__":
    print("Agent skill version", package(SKILL, PAGES / "public/downloads")["version"])
