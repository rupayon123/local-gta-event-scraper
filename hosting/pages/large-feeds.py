"""Keep the public JSON URLs when a snapshot exceeds Pages' per-asset limit."""
import hashlib
import json
from pathlib import Path


def prepare(root, limit=25 * 1024 * 1024):
    feeds = {}
    parts = root / "data" / "parts"
    for feed in sorted((root / "data").glob("*.json")):
        if feed.stat().st_size <= limit:
            continue
        parts.mkdir(exist_ok=True)
        entries = feeds["/" + feed.relative_to(root).as_posix()] = []
        # At most five simultaneous asset reads for a 100 MiB repository file.
        with feed.open("rb") as stream:
            while chunk := stream.read(min(limit, 20 * 1024 * 1024)):
                part = parts / (hashlib.sha256(chunk).hexdigest() + ".bin")
                part.write_bytes(chunk)
                entries.append(["/" + part.relative_to(root).as_posix(), len(chunk)])
        feed.unlink()
    if not feeds:
        return
    routes = root / "_routes.json"
    rules = json.loads(routes.read_text())
    rules["include"].extend(feeds)
    worker = root / "_worker.js"
    code = worker.read_text()
    marker = "const largeFeeds = {};"
    if code.count(marker) != 1:
        raise ValueError("Missing large feed manifest in the Pages worker")
    worker.write_text(code.replace(marker, f"const largeFeeds = {json.dumps(feeds)};"))
    routes.write_text(json.dumps(rules))


if __name__ == "__main__":
    prepare(Path(__file__).resolve().parent / "public")
