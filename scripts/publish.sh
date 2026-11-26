#!/usr/bin/env bash
# Publish dist/ and the episode audio to an S3-compatible bucket (the site behind https://story.flovatar.com).
# Usage: scripts/publish.sh [--dry-run] [--no-audio]   (run `.venv/bin/python tools/build.py` and
#        `python3 scripts/fetch_media.py --verify` first)
# Config: environment variables, or a gitignored scripts/publish.local.env that sets them:
#   BUCKET        target bucket name (required)
#   S3_ENDPOINT   S3 API endpoint URL (required for non-AWS storage such as Cloudflare R2)
#   AWS_PROFILE   aws CLI profile with write access to the bucket (optional)
#   AUDIO_DIR     local folder with the episode MP3s (default: audio/)
#   ARCHIVE       optional s3://bucket/prefix/ for a private archive copy of audio + artwork
# Each file type is uploaded with an explicit Content-Type and Cache-Control. Buckets have no directory index, so
# every page <path>/index.html is also uploaded at the extension-less key <path> (the original episode URLs have no
# trailing slash). Audio lives under audio/ and is never deleted by the final pass.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f scripts/publish.local.env ]] && source scripts/publish.local.env
: "${BUCKET:?set BUCKET (or create scripts/publish.local.env)}"
AUDIO_DIR="${AUDIO_DIR:-audio}"
DRY=(); NOAUDIO=0
for a in "$@"; do
  [[ "$a" == "--dry-run" ]] && DRY=(--dryrun)
  [[ "$a" == "--no-audio" ]] && NOAUDIO=1
done
[[ -f dist/index.html && -f dist/feed.xml ]] || { echo "dist/ missing: run .venv/bin/python tools/build.py" >&2; exit 1; }
ls dist/fonts/*.woff2 >/dev/null 2>&1 || echo "WARNING: dist/fonts empty (dist-private/fonts missing?)" >&2

AWS=(aws)
[[ -n "${AWS_PROFILE:-}" ]] && AWS+=(--profile "$AWS_PROFILE")
[[ -n "${S3_ENDPOINT:-}" ]] && AWS+=(--endpoint-url "$S3_ENDPOINT")
S3=("${AWS[@]}" s3)
SHORT="public, max-age=300"
DAY="public, max-age=86400"
IMMUTABLE="public, max-age=31536000, immutable"
HTML="text/html; charset=utf-8"

sync_type() {
  local cc="$1" ct="$2"; shift 2
  local inc=()
  for p in "$@"; do inc+=(--include "$p"); done
  "${S3[@]}" sync dist/ "s3://$BUCKET/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --exclude "*" "${inc[@]}" \
    --content-type "$ct" --cache-control "$cc"
}

# audio first (the feed must never point at a missing file): verify every MP3 against its enclosure length
if [[ $NOAUDIO -eq 0 ]]; then
  python3 scripts/fetch_media.py --verify --audio-dir "$AUDIO_DIR" >/dev/null || { echo "audio check failed: run python3 scripts/fetch_media.py" >&2; exit 1; }
  # MP3 file names never change content → 1 year (re-cut audio gets a new file name)
  "${S3[@]}" sync "$AUDIO_DIR/" "s3://$BUCKET/audio/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --exclude "*" --include "*.mp3" \
    --content-type "audio/mpeg" --cache-control "$IMMUTABLE"
  if [[ -n "${ARCHIVE:-}" ]]; then
    "${S3[@]}" sync "$AUDIO_DIR/" "${ARCHIVE%/}/audio/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --exclude "*" --include "*.mp3" --content-type "audio/mpeg"
    "${S3[@]}" sync artwork/ "${ARCHIVE%/}/artwork/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --exclude "*" --include "*.jpg" --content-type "image/jpeg"
    "${S3[@]}" cp show.json "${ARCHIVE%/}/show.json" ${DRY[@]+"${DRY[@]}"} --only-show-errors --content-type "application/json"
    "${S3[@]}" sync episodes/ "${ARCHIVE%/}/episodes/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --content-type "application/json"
  fi
fi

# content-hashed CSS/fonts under static/ → 1 year immutable
"${S3[@]}" sync dist/static/ "s3://$BUCKET/static/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --exclude "*" --include "*.css" \
  --content-type "text/css; charset=utf-8" --cache-control "$IMMUTABLE"
"${S3[@]}" sync dist/static/ "s3://$BUCKET/static/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --exclude "*" --include "*.woff2" \
  --content-type "font/woff2" --cache-control "$IMMUTABLE"

# media (stable names) → 1 day
sync_type "$DAY" "image/svg+xml" "*.svg"
sync_type "$DAY" "image/png" "*.png"
sync_type "$DAY" "image/jpeg" "*.jpg" "*.jpeg"
sync_type "$DAY" "image/webp" "*.webp"
sync_type "$DAY" "font/woff2" "fonts/*.woff2"

# documents → 5 minutes (feed.xml last of the documents, after the pages it links to)
sync_type "$SHORT" "$HTML" "*.html"
sync_type "$SHORT" "text/plain; charset=utf-8" "*.txt"
sync_type "$SHORT" "application/xml; charset=utf-8" "sitemap.xml"
sync_type "$SHORT" "application/rss+xml; charset=utf-8" "feed.xml"

# extension-less aliases for every page directory (<path> = <path>/index.html)
EXCL=()
while IFS= read -r p; do
  EXCL+=(--exclude "$p")
  if [[ ${#DRY[@]} -gt 0 ]]; then echo "(dryrun) alias dist/$p/index.html → s3://$BUCKET/$p"; continue; fi
  "${S3[@]}" cp "dist/$p/index.html" "s3://$BUCKET/$p" --only-show-errors --content-type "$HTML" --cache-control "$SHORT"
done < <(cd dist && find . -mindepth 2 -name index.html ! -path './static/*' | sed 's|^\./||; s|/index\.html$||' | sort)
echo "aliases: $(( ${#EXCL[@]} / 2 ))"

# final pass: delete objects that no longer exist locally (audio/ and _share/ are never touched)
"${S3[@]}" sync dist/ "s3://$BUCKET/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --delete --exclude "static/*" --exclude "audio/*" \
  --exclude "_share/*" ${EXCL[@]+"${EXCL[@]}"}
"${S3[@]}" sync dist/static/ "s3://$BUCKET/static/" ${DRY[@]+"${DRY[@]}"} --only-show-errors --delete
echo "published dist/ → s3://$BUCKET/"
