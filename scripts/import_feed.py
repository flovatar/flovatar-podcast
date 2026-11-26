#!/usr/bin/env python3
"""One-time import: turn the podcast's original RSS feed into show.json + episodes/*.json.

Usage: python3 scripts/import_feed.py <feed.xml or URL> [--force]

Every field the generator needs is copied verbatim from the source feed (GUIDs byte-identical, isPermaLink as in the
source, pubDate strings, durations, enclosure length/type, show notes HTML). The original media URLs are kept under
"source_url" so scripts/fetch_media.py can download the files; the generated feed never points at them.
Existing episode files are left alone unless --force is given (they may have been edited by hand since).
"""
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NS = {
    'itunes': 'http://www.itunes.com/dtds/podcast-1.0.dtd',
    'content': 'http://purl.org/rss/1.0/modules/content/',
    'media': 'http://search.yahoo.com/mrss/',
    'podcast': 'https://podcastindex.org/namespace/1.0',
}
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'


def text(el, path):
    x = el.find(path, NS)
    return x.text if x is not None else None


def slugify(s):
    s = re.sub(r"['’]", '', s.lower())
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')


def clean_url(u):
    """Drop the host's tracking query (?aid=rss_feed...) from media URLs."""
    return u.split('?')[0] if u else u


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src, force = sys.argv[1], '--force' in sys.argv
    if src.startswith('http'):
        data = urllib.request.urlopen(urllib.request.Request(src, headers={'User-Agent': UA}), timeout=60).read()
    else:
        data = open(src, 'rb').read()
    ch = ET.fromstring(data).find('channel')

    cats = []
    for c in ch.findall('itunes:category', NS):
        sub = [s.get('text') for s in c.findall('itunes:category', NS)]
        cats.append({'text': c.get('text'), 'sub': sub[0] if sub else None})
    show = {
        'title': text(ch, 'title'),
        'description': text(ch, 'description'),
        'summary': text(ch, 'itunes:summary'),
        'copyright': text(ch, 'copyright'),
        'language': text(ch, 'language'),
        'link': text(ch, 'link'),
        'author': text(ch, 'itunes:author'),
        'owner': {'name': text(ch, 'itunes:owner/itunes:name'), 'email': text(ch, 'itunes:owner/itunes:email')},
        'explicit': text(ch, 'itunes:explicit'),
        'type': text(ch, 'itunes:type'),
        'keywords': text(ch, 'itunes:keywords'),
        'categories': cats,
        'podcast_guid': text(ch, 'podcast:guid'),        # None → generator computes it from the feed URL
        'podcast_locked': text(ch, 'podcast:locked'),    # None → no <podcast:locked> (as in the source feed)
        'artwork': {'file': 'show-1400.jpg', 'source_url': clean_url(ch.find('itunes:image', NS).get('href'))},
    }
    os.makedirs(os.path.join(ROOT, 'episodes'), exist_ok=True)
    sp = os.path.join(ROOT, 'show.json')
    if force or not os.path.exists(sp):
        json.dump(show, open(sp, 'w'), indent=2, ensure_ascii=False)
        open(sp, 'a').write('\n')

    n = 0
    for order, it in enumerate(ch.findall('item')):
        g = it.find('guid')
        season, number = text(it, 'itunes:season'), text(it, 'itunes:episode')
        link = text(it, 'link') or ''
        slug = link.rstrip('/').split('/')[-1]
        base = f"s{int(season):02d}e{int(number):02d}-{slugify(text(it, 'title'))}"
        enc = it.find('enclosure')
        thumb = it.find('media:thumbnail', NS)
        img = it.find('itunes:image', NS)
        ep = {
            'guid': g.text,
            'guid_is_permalink': g.get('isPermaLink'),
            'title': text(it, 'title'),
            'itunes_title': text(it, 'itunes:title'),
            'slug': slug,                      # page path: /episodes/<slug> (same as the original site)
            'pub_date': text(it, 'pubDate'),   # RFC 822 string, copied verbatim
            'author': text(it, 'author'),
            'itunes_author': text(it, 'itunes:author'),
            'season': int(season) if season else None,
            'episode': int(number) if number else None,
            'episode_type': text(it, 'itunes:episodeType'),
            'explicit': text(it, 'itunes:explicit'),
            'duration': text(it, 'itunes:duration'),
            'keywords': text(it, 'itunes:keywords'),
            'subtitle': text(it, 'itunes:subtitle'),
            'summary': text(it, 'itunes:summary'),
            'description_html': text(it, 'description'),
            'content_html': text(it, 'content:encoded'),
            'audio': {'file': base + '.mp3', 'length': int(enc.get('length')), 'type': enc.get('type'),
                      'source_url': clean_url(enc.get('url'))},
            'image': {'file': base + '-3000.jpg', 'source_url': clean_url(img.get('href'))} if img is not None else None,
            'thumbnail': {'file': base + '-1280x720.jpg', 'width': int(thumb.get('width')), 'height': int(thumb.get('height')),
                          'source_url': clean_url(thumb.get('url'))} if thumb is not None else None,
            'source_order': order,
        }
        p = os.path.join(ROOT, 'episodes', base + '.json')
        if force or not os.path.exists(p):
            json.dump(ep, open(p, 'w'), indent=2, ensure_ascii=False)
            open(p, 'a').write('\n')
            n += 1
    print(f'show.json + {n} episode files written')


if __name__ == '__main__':
    main()
