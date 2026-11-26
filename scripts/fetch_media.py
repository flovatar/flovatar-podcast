#!/usr/bin/env python3
"""Download the episode audio and artwork listed in episodes/*.json + show.json.

Usage: python3 scripts/fetch_media.py [--audio-dir DIR] [--only-art] [--verify]

- Audio (NOT in git) goes to audio/ (gitignored) or --audio-dir. Each file's byte length must equal the
  enclosure length recorded in the episode file; a mismatch is reported and the script exits non-zero.
- Artwork (show + episode 3000x3000 and 1280x720 thumbnails) goes to artwork/ (committed).
- Files that already exist with the right size are skipped. --verify only checks, it downloads nothing.
"""
import glob
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'


def download(url, dest, expect=None):
    if os.path.exists(dest) and (expect is None or os.path.getsize(dest) == expect):
        return 'skip'
    tmp = dest + '.part'
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, 'wb') as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    os.replace(tmp, dest)
    return 'ok'


def main():
    args = sys.argv[1:]
    audio_dir = os.path.join(ROOT, 'audio')
    if '--audio-dir' in args:
        audio_dir = os.path.abspath(args[args.index('--audio-dir') + 1])
    only_art, verify = '--only-art' in args, '--verify' in args
    art_dir = os.path.join(ROOT, 'artwork')
    os.makedirs(audio_dir, exist_ok=True)
    os.makedirs(art_dir, exist_ok=True)

    show = json.load(open(os.path.join(ROOT, 'show.json')))
    jobs = [(show['artwork']['source_url'], os.path.join(art_dir, show['artwork']['file']), None)]
    eps = [json.load(open(p)) for p in sorted(glob.glob(os.path.join(ROOT, 'episodes', '*.json')))]
    for ep in eps:
        for k in ('image', 'thumbnail'):
            if ep.get(k):
                jobs.append((ep[k]['source_url'], os.path.join(art_dir, ep[k]['file']), None))
        if not only_art:
            a = ep['audio']
            jobs.append((a['source_url'], os.path.join(audio_dir, a['file']), a['length']))

    bad, total = [], 0
    for url, dest, expect in jobs:
        if not verify:
            try:
                st = download(url, dest, expect)
            except Exception as e:  # noqa: BLE001
                print(f'FAIL {os.path.basename(dest)}: {e}')
                bad.append(dest)
                continue
        else:
            st = 'check'
        size = os.path.getsize(dest) if os.path.exists(dest) else -1
        total += max(size, 0)
        ok = size > 0 and (expect is None or size == expect)
        print(f"{'OK ' if ok else 'BAD'} {st:5} {size:>10} {'' if expect is None else '(expect ' + str(expect) + ')'} {os.path.basename(dest)}")
        if not ok:
            bad.append(dest)
    print(f'{len(jobs) - len(bad)}/{len(jobs)} files OK, {total / 1e6:.1f} MB')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
