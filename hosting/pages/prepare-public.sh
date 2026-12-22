#!/usr/bin/env bash
set -euo pipefail

pages_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
site_dir="$pages_dir/../../site"
public_dir="$pages_dir/public"

mkdir -p "$public_dir"
rsync -a --delete --exclude='.DS_Store' --exclude='__pycache__' --exclude='wind-rises-drafting.png' --exclude='toronto.webp' --exclude='festival-manga.jpg' "$site_dir/" "$public_dir/"
cp "$pages_dir/proxy.js" "$public_dir/_worker.js"
cp "$pages_dir/routes.json" "$public_dir/_routes.json"

mkdir -p "$public_dir/downloads"
(
  cd "$site_dir/agent-skill"
  zip -q -X "$public_dir/downloads/local-gta-events.zip" \
    local-gta-events/SKILL.md \
    local-gta-events/scripts/search_events.py
)

python3 "$pages_dir/prepare-samples.py"
python3 "$pages_dir/directory.py"
python3 "$pages_dir/large-feeds.py"
