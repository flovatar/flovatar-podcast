# flovatar-podcast

**Flovatar - A Dust Odyssey**, the illustrated audio adventure from Flovatar. Website and podcast RSS feed, published at
**https://story.flovatar.com** (feed: **https://story.flovatar.com/feed.xml**), a static site in object storage behind
Cloudflare. Listen on [Apple Podcasts](https://podcasts.apple.com/us/podcast/flovatar-a-dust-odissey/id1688384936) or
[Spotify](https://open.spotify.com/show/76q2XUsVhmMUIP4odR81Kn).

| Path | What |
|---|---|
| `show.json` | Show metadata (title, description, author, owner, language, categories, artwork, `itunes:type`). |
| `episodes/sNNeNN-*.json` | One file per episode: GUID, title, pubDate, duration, season/episode, explicit flag, summary, show notes HTML, enclosure length/type, page slug, artwork. |
| `artwork/` | Show and episode artwork (3000×3000 for the feed, 1280×720 thumbnails). |
| `web/` | `style.css` (Flovatar palette and type, see https://brand.flovatar.com), favicons, logos. |
| `tools/build.py` | Generator → `dist/`: `feed.xml` (RSS 2.0 + iTunes + Podcasting 2.0), home, `/episodes`, one page per episode with an HTML5 player, sitemap, robots, 404, OG images. |
| `scripts/import_feed.py` | One-time importer that turned the original feed into `show.json` + `episodes/` (kept for reproducibility). |
| `scripts/fetch_media.py` | Downloads episode audio (into the gitignored `audio/`) and artwork, and checks every MP3's byte length against its enclosure length (`--verify`). |
| `scripts/publish.sh` | Uploads audio (`audio/*.mp3`, `audio/mpeg`) and `dist/` to an S3-compatible bucket with per-type Content-Type and Cache-Control, plus extension-less copies of every page. Target from env vars or a gitignored `scripts/publish.local.env`. |

**Audio is not in git.** The MP3s live in the bucket under `/audio/` (and in a private archive copy).

## Build & publish

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
python3 scripts/fetch_media.py --verify          # audio/ must hold every MP3 with the right byte length
.venv/bin/python tools/build.py                  # → dist/
python3 -m http.server -d dist 8000              # preview (the player streams the published audio)
BUCKET=… S3_ENDPOINT=… scripts/publish.sh         # or put them in scripts/publish.local.env (gitignored)
```

### Publishing a new episode

1. Put the MP3 in `audio/` with a new file name (`s01e21-<title>.mp3`); never overwrite a published file.
2. Add `episodes/s01e21-<title>.json` (copy an existing file): a **new** random `guid` (`python3 -c "import uuid;print(uuid.uuid4())"`),
   `guid_is_permalink: "false"`, RFC 822 `pub_date`, `duration` (`HH:MM:SS`), `audio.length` = exact byte size, a new
   `slug`, artwork in `artwork/`.
3. Build, check `dist/feed.xml`, publish (audio is uploaded before the feed).

### Feed rules

- Episode `<guid>`s never change (they are the original GUIDs); apps use them to recognise episodes.
- `<podcast:guid>` is the show's permanent id (UUIDv5 of the feed URL, per the Podcasting 2.0 spec). Keep it forever,
  even if the feed URL changes.
- Enclosures go through the [OP3](https://op3.dev) open podcast analytics prefix:
  `https://op3.dev/e/story.flovatar.com/audio/<file>.mp3` redirects to `https://story.flovatar.com/audio/<file>.mp3`.
  Public download stats: https://op3.dev (search for the show).
- Episode pages keep the original site's paths (`/episodes/<slug>`), so old links keep working.

## Licensing

- **Code** (`tools/`, `scripts/`, `web/*.css`): MIT, see `LICENSE`.
- **Content** (audio, artwork, show notes, logos, characters and art): © Flovatar, all rights reserved.
  The commercial fonts are licensed to Flovatar and are not distributed in this repository.
