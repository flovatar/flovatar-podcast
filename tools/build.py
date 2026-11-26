#!/usr/bin/env python3
"""Build the podcast site + feed (story.flovatar.com) into dist/: a static site for any object-storage bucket.

  show.json + episodes/*.json  ──►  dist/feed.xml (RSS 2.0 + iTunes + Podcasting 2.0 namespaces)
                               ──►  dist/index.html, dist/episodes/index.html, dist/episodes/<slug>/index.html
  artwork/*.jpg                ──►  dist/artwork/ (feed artwork, unchanged) + dist/artwork/web/*.webp (site sizes)
  web/                         ──►  dist/ + dist/static/<name>.<hash>.css (cache: 1 year, immutable)
  dist-private/fonts/*.woff2 (licensed, gitignored) ──► dist/fonts/ + dist/static/<name>.<hash>.woff2

Episode audio is NOT part of dist/: it lives in the bucket under audio/ (scripts/publish.sh uploads it from audio/).
Enclosure URLs go through the OP3 open analytics prefix (https://op3.dev): https://op3.dev/e/<host>/audio/<file>.
Episode pages keep the original site's paths (/episodes/<slug>); GUIDs, order and metadata come verbatim from the
episode files. Usage: .venv/bin/python tools/build.py [--out DIR] [--local-audio]
  --local-audio  point the web player at /audio/<file> (for a local preview with the audio dir linked in)
"""
import glob
import hashlib
import html
import json
import os
import re
import shutil
import sys
import uuid
from email.utils import parsedate_to_datetime

from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = 'story.flovatar.com'
BASE = f'https://{HOST}'
FEED_URL = f'{BASE}/feed.xml'
OP3 = 'https://op3.dev/e/'
APPLE = 'https://podcasts.apple.com/us/podcast/flovatar-a-dust-odissey/id1688384936'
SPOTIFY = 'https://open.spotify.com/show/76q2XUsVhmMUIP4odR81Kn'
FONTS = os.path.join(ROOT, 'dist-private', 'fonts')
WEB = os.path.join(ROOT, 'web')
ART = os.path.join(ROOT, 'artwork')
PODCAST_NS = uuid.UUID('ead4c236-bf58-58c6-a2c6-a6b28d128cb6')  # Podcasting 2.0 podcast:guid namespace


def esc(s):
    return html.escape(s or '', quote=True)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def hashed(data, name):
    stem, ext = os.path.splitext(name)
    return f'{stem}.{hashlib.sha256(data).hexdigest()[:10]}{ext}'


def cdata(s):
    return '<![CDATA[' + (s or '').replace(']]>', ']]]]><![CDATA[>') + ']]>'


def podcast_guid(show):
    """Keep an existing podcast:guid; else UUIDv5 of the feed URL without scheme and trailing slashes (spec)."""
    if show.get('podcast_guid'):
        return show['podcast_guid']
    return str(uuid.uuid5(PODCAST_NS, re.sub(r'^[a-z]+://', '', FEED_URL).rstrip('/')))


def explicit(v):
    """Apple's current values are true/false (the source used yes/no)."""
    return 'true' if str(v).lower() in ('yes', 'true', 'explicit') else 'false'


def clip(s, n=255):
    """itunes:subtitle is limited to 255 characters: cut at a word boundary."""
    s = (s or '').strip()
    if len(s) <= n:
        return s
    return s[:n - 1].rsplit(' ', 1)[0].rstrip(' ,.;:') + '…'


def enclosure_url(ep):
    return f'{OP3}{HOST}/audio/{ep["audio"]["file"]}'


def short_duration(d):
    h, m, s = (['0'] * 3 + d.split(':'))[-3:]
    h, m, s = int(h), int(m), int(s)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m}:{s:02d}'


def iso_duration(d):
    h, m, s = (['0'] * 3 + d.split(':'))[-3:]
    return f'PT{int(h)}H{int(m)}M{int(s)}S'


def paras(text):
    """Blank lines separate paragraphs; single line breaks inside the source text are soft wraps."""
    return ''.join(f'<p>{esc(" ".join(p.split()))}</p>' for p in re.split(r'\n\s*\n', (text or '').strip()) if p.strip())


def web_image(src, out_dir, name, width):
    """Resized WebP for the site (feed artwork stays the original JPEG)."""
    p = os.path.join(out_dir, name)
    os.makedirs(out_dir, exist_ok=True)
    im = Image.open(src).convert('RGB')
    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(p, 'WEBP', quality=84, method=6)
    return im.width, im.height


def og_image(src, out, square=True):
    W, H = 1200, 630
    im = Image.open(src).convert('RGB')
    if not square:  # 16:9 thumbnail → cover-crop
        s = max(W / im.width, H / im.height)
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
        l, t = (im.width - W) // 2, (im.height - H) // 2
        canvas = im.crop((l, t, l + W, t + H))
    else:  # square art on a blurred, darkened copy of itself
        bg = im.resize((W, W), Image.LANCZOS).crop((0, (W - H) // 2, W, (W - H) // 2 + H)).filter(ImageFilter.GaussianBlur(40))
        canvas = Image.blend(bg, Image.new('RGB', (W, H), (24, 8, 48)), 0.45)
        fg = im.resize((560, 560), Image.LANCZOS)
        canvas.paste(fg, ((W - 560) // 2, (H - 560) // 2))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    canvas.save(out, 'JPEG', quality=85, optimize=True, progressive=True)


ICONS = {
    'apple': '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2a8 8 0 0 0-3 15.4v-2.2a6 6 0 1 1 6 0v2.2A8 8 0 0 0 12 2Zm0 4a4 4 0 0 0-1.6 7.7V11.5a2 2 0 1 1 3.2 0v2.2A4 4 0 0 0 12 6Zm0 6.5c-.8 0-1.5.7-1.5 1.5l.5 6.5c.1.6.5 1 1 1s.9-.4 1-1l.5-6.5c0-.8-.7-1.5-1.5-1.5Z"/></svg>',
    'spotify': '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.6 14.4a.6.6 0 0 1-.9.2c-2.4-1.5-5.4-1.8-9-1a.6.6 0 1 1-.3-1.2c3.9-.9 7.2-.5 9.9 1.1.3.2.4.6.3.9Zm1.2-2.7a.8.8 0 0 1-1.1.3c-2.7-1.7-6.9-2.2-10.1-1.2a.8.8 0 1 1-.5-1.5c3.7-1.1 8.3-.6 11.4 1.3.4.3.5.8.3 1.1Zm.1-2.8C14.7 9 9.4 8.8 6.3 9.7a1 1 0 1 1-.5-1.8c3.5-1.1 9.4-.9 13.1 1.3a1 1 0 0 1-1 1.7Z"/></svg>',
    'rss': '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M5 3a16 16 0 0 1 16 16h-3A13 13 0 0 0 5 6V3Zm0 6a10 10 0 0 1 10 10h-3a7 7 0 0 0-7-7V9Zm2 7a2 2 0 1 1 0 4 2 2 0 0 1 0-4Z"/></svg>',
}

HEAD = '''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{canonical}">
<link rel="alternate" type="application/rss+xml" title="{show_title}" href="{feed}">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="{show_title}">
<meta property="og:title" content="{og_title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{og_image}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
{extra_meta}<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:site" content="@flovatar">
<meta name="twitter:title" content="{og_title}">
<meta name="twitter:description" content="{desc}">
<meta name="twitter:image" content="{og_image}">
<meta name="apple-itunes-app" content="app-id=1688384936">
<meta name="theme-color" content="#180830">
<link rel="icon" href="/favicon.png" type="image/png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="preload" href="{font_head}" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{font_body}" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{css}">
<script type="application/ld+json">{ld}</script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="top">
  <a class="brand" href="/index.html" aria-label="{show_title}: home"><img src="/assets/flovatar-logo-horizontal-white.svg" alt="Flovatar" width="150" height="48"><span class="tag">A Dust Odyssey</span></a>
  <nav aria-label="Links">
    <a class="btn btn-outline hide-s" href="/episodes/index.html">Episodes</a>
    <a class="btn btn-outline hide-s" href="https://blog.flovatar.com">Blog</a>
    <a class="btn btn-yellow" href="https://flovatar.com">Flovatar.com</a>
  </nav>
</header>
'''
FOOT = '''<footer class="foot">
  <p>© Flovatar · <a href="https://flovatar.com">flovatar.com</a> · <a href="https://blog.flovatar.com">Blog</a> · <a href="https://x.com/flovatar">X</a> · <a href="https://instagram.com/flovatar_nft">Instagram</a> · <a href="{feed}">RSS</a> · Download stats via <a href="https://op3.dev">OP3</a></p>
</footer>
</body>
</html>
'''


def page(ctx, **kw):
    v = dict(ctx)
    v.update(kw)
    v.setdefault('extra_meta', '')
    v.setdefault('og_type', 'website')
    v['og_title'] = v.get('og_title') or v['title']
    for k in ('title', 'desc', 'og_title'):
        v[k] = esc(v[k])
    return HEAD.format(**v) + v['main'] + FOOT.format(**v)


def subscribe_html():
    return ('<ul class="subscribe">'
            f'<li><a class="btn btn-yellow" href="{APPLE}">{ICONS["apple"]}Apple Podcasts</a></li>'
            f'<li><a class="btn btn-yellow" href="{SPOTIFY}">{ICONS["spotify"]}Spotify</a></li>'
            f'<li><a class="btn btn-outline" href="/feed.xml" type="application/rss+xml">{ICONS["rss"]}RSS</a></li></ul>')


def build_feed(show, eps, pguid):
    s = show
    cats = []
    for c in s['categories']:
        if c.get('sub'):
            cats.append(f'    <itunes:category text="{esc(c["text"])}">\n      <itunes:category text="{esc(c["sub"])}"/>\n    </itunes:category>')
        else:
            cats.append(f'    <itunes:category text="{esc(c["text"])}"/>')
    newest = eps[0]
    locked = (f'\n    <podcast:locked owner="{esc(s["owner"]["email"])}">{esc(s["podcast_locked"])}</podcast:locked>'
              if s.get('podcast_locked') else '')
    items = []
    for e in eps:
        img = f'{BASE}/artwork/{e["image"]["file"]}' if e.get('image') else f'{BASE}/artwork/{s["artwork"]["file"]}'
        thumb = (f'\n      <media:thumbnail url="{BASE}/artwork/{e["thumbnail"]["file"]}" width="{e["thumbnail"]["width"]}" '
                 f'height="{e["thumbnail"]["height"]}"/>') if e.get('thumbnail') else ''
        perma = f' isPermaLink="{e["guid_is_permalink"]}"' if e.get('guid_is_permalink') is not None else ''
        items.append(f'''    <item>
      <guid{perma}>{esc(e["guid"])}</guid>
      <title>{esc(e["title"])}</title>
      <description>{cdata(e["description_html"])}</description>
      <pubDate>{esc(e["pub_date"])}</pubDate>
      <author>{esc(e["author"])}</author>
      <link>{BASE}/episodes/{e["slug"]}</link>{thumb}
      <content:encoded>{cdata(e["content_html"])}</content:encoded>
      <enclosure url="{esc(enclosure_url(e))}" length="{e["audio"]["length"]}" type="{esc(e["audio"]["type"])}"/>
      <itunes:title>{esc(e["itunes_title"] or e["title"])}</itunes:title>
      <itunes:author>{esc(e["itunes_author"])}</itunes:author>
      <itunes:image href="{img}"/>
      <itunes:duration>{esc(e["duration"])}</itunes:duration>
      <itunes:summary>{esc(e["summary"])}</itunes:summary>
      <itunes:subtitle>{esc(clip(e["subtitle"]))}</itunes:subtitle>
      <itunes:keywords>{esc(e["keywords"])}</itunes:keywords>
      <itunes:explicit>{explicit(e["explicit"])}</itunes:explicit>
      <itunes:episodeType>{esc(e["episode_type"])}</itunes:episodeType>
      <itunes:season>{e["season"]}</itunes:season>
      <itunes:episode>{e["episode"]}</itunes:episode>
    </item>''')
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:media="http://search.yahoo.com/mrss/" xmlns:podcast="https://podcastindex.org/namespace/1.0">
  <channel>
    <atom:link href="{FEED_URL}" rel="self" type="application/rss+xml"/>
    <title>{esc(s["title"])}</title>
    <description>{esc(s["description"])}</description>
    <copyright>{esc(s["copyright"])}</copyright>
    <language>{esc(s["language"])}</language>
    <pubDate>{esc(newest["pub_date"])}</pubDate>
    <lastBuildDate>{esc(newest["pub_date"])}</lastBuildDate>
    <link>{BASE}</link>
    <image>
      <url>{BASE}/artwork/{s["artwork"]["file"]}</url>
      <title>{esc(s["title"])}</title>
      <link>{BASE}</link>
    </image>
    <generator>flovatar-podcast</generator>
    <podcast:guid>{pguid}</podcast:guid>{locked}
    <itunes:new-feed-url>{FEED_URL}</itunes:new-feed-url>
    <itunes:type>{esc(s["type"])}</itunes:type>
    <itunes:summary>{esc(s["summary"])}</itunes:summary>
    <itunes:author>{esc(s["author"])}</itunes:author>
    <itunes:explicit>{explicit(s["explicit"])}</itunes:explicit>
    <itunes:image href="{BASE}/artwork/{s["artwork"]["file"]}"/>
    <itunes:keywords>{esc(s["keywords"])}</itunes:keywords>
    <itunes:owner>
      <itunes:name>{esc(s["owner"]["name"])}</itunes:name>
      <itunes:email>{esc(s["owner"]["email"])}</itunes:email>
    </itunes:owner>
{chr(10).join(cats)}
{chr(10).join(items)}
  </channel>
</rss>
'''


def main():
    out = os.path.join(ROOT, 'dist')
    if '--out' in sys.argv:
        out = os.path.abspath(sys.argv[sys.argv.index('--out') + 1])
    local_audio = '--local-audio' in sys.argv
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, 'static'))

    show = json.load(open(os.path.join(ROOT, 'show.json'), encoding='utf-8'))
    eps = [json.load(open(p, encoding='utf-8')) for p in glob.glob(os.path.join(ROOT, 'episodes', '*.json'))]
    # feed order: newest first, ties keep the source order
    eps.sort(key=lambda e: (-parsedate_to_datetime(e['pub_date']).timestamp(), e.get('source_order', 0)))
    pguid = podcast_guid(show)

    # ---------- static files, fonts, css
    for name in os.listdir(WEB):
        if name == 'style.css':
            continue
        s = os.path.join(WEB, name)
        (shutil.copytree if os.path.isdir(s) else shutil.copy)(s, os.path.join(out, name))
    font_map = {}
    if os.path.isdir(FONTS):
        os.makedirs(os.path.join(out, 'fonts'), exist_ok=True)
        for f in sorted(os.listdir(FONTS)):
            if f.endswith('.woff2'):
                b = open(os.path.join(FONTS, f), 'rb').read()
                shutil.copy(os.path.join(FONTS, f), os.path.join(out, 'fonts', f))
                font_map[f] = hashed(b, f)
                open(os.path.join(out, 'static', font_map[f]), 'wb').write(b)
    else:
        print('WARNING: dist-private/fonts missing: the site will use fallback fonts')
    css = open(os.path.join(WEB, 'style.css'), encoding='utf-8').read()
    for f, hn in font_map.items():
        css = css.replace(f'url(/fonts/{f})', f'url(/static/{hn})')
    css_name = hashed(css.encode(), 'style.css')
    write(os.path.join(out, 'static', css_name), css)

    # ---------- artwork: originals for the feed + webp for the site + og images
    shutil.copytree(ART, os.path.join(out, 'artwork'))
    webdir = os.path.join(out, 'artwork', 'web')
    show_art = os.path.join(ART, show['artwork']['file'])
    web_image(show_art, webdir, 'show-640.webp', 640)
    og_image(show_art, os.path.join(out, 'og', 'show.jpg'))
    for e in eps:
        stem = e['audio']['file'][:-4]
        src = os.path.join(ART, e['image']['file']) if e.get('image') else show_art
        web_image(src, webdir, f'{stem}-640.webp', 640)
        web_image(src, webdir, f'{stem}-264.webp', 264)
        if e.get('thumbnail'):
            og_image(os.path.join(ART, e['thumbnail']['file']), os.path.join(out, 'og', stem + '.jpg'), square=False)
        else:
            og_image(src, os.path.join(out, 'og', stem + '.jpg'))

    ctx = {'css': f'/static/{css_name}', 'feed': FEED_URL, 'show_title': esc(show['title']),
           'font_head': f'/static/{font_map.get("korolev-condensed-bold.woff2", "")}',
           'font_body': f'/static/{font_map.get("roboto-condensed-latin.woff2", "")}'}
    desc_short = show['description'].split('\n')[0]

    # ---------- episode list (serial show: oldest first, like the original site)
    serial = list(reversed(eps)) if show.get('type') == 'serial' else eps

    def ep_list():
        rows = []
        for e in serial:
            stem = e['audio']['file'][:-4]
            d = parsedate_to_datetime(e['pub_date'])
            rows.append(f'''<li class="ep"><a href="/episodes/{e["slug"]}">
  <img src="/artwork/web/{stem}-264.webp" alt="" width="132" height="132" loading="lazy" decoding="async">
  <div><p class="meta"><span class="num">S{e["season"]} · E{e["episode"]}</span> · <time datetime="{d.date().isoformat()}">{d.strftime("%b %-d, %Y")}</time> · {short_duration(e["duration"])}</p>
  <h3>{esc(e["title"])}</h3><p>{esc((e["summary"] or "").strip())}</p></div></a></li>''')
        return '<ul class="eps">\n' + '\n'.join(rows) + '\n</ul>'

    ld_series = {'@context': 'https://schema.org', '@type': 'PodcastSeries', 'name': show['title'], 'url': BASE + '/',
                 'description': show['description'], 'image': f'{BASE}/artwork/{show["artwork"]["file"]}',
                 'webFeed': FEED_URL, 'author': {'@type': 'Organization', 'name': 'Flovatar', 'url': 'https://flovatar.com'}}
    hero = f'''<section class="show">
  <div class="art"><img src="/artwork/web/show-640.webp" alt="{esc(show["title"])} cover art" width="640" height="640"></div>
  <div><p class="eyebrow">An illustrated audio adventure</p><h1>A Dust Odyssey</h1>
  <div class="desc">{paras(show["description"])}</div>
  {subscribe_html()}</div>
</section>'''
    write(os.path.join(out, 'index.html'), page(
        ctx, title=show['title'], desc=desc_short, canonical=BASE + '/', og_image=f'{BASE}/og/show.jpg',
        ld=json.dumps(ld_series, ensure_ascii=False).replace('</', '<\\/'),
        main=f'<main id="main">\n{hero}\n<h2 class="section-title">Episodes</h2>\n{ep_list()}\n</main>\n'))
    write(os.path.join(out, 'episodes', 'index.html'), page(
        ctx, title=f'Episodes | {show["title"]}', desc=desc_short, canonical=f'{BASE}/episodes', og_image=f'{BASE}/og/show.jpg',
        ld=json.dumps(ld_series, ensure_ascii=False).replace('</', '<\\/'),
        main=f'<main id="main">\n<h1 class="section-title" style="font-size:clamp(40px,6vw,72px)">All episodes</h1>\n{ep_list()}\n</main>\n'))

    # ---------- episode pages
    for i, e in enumerate(serial):
        stem = e['audio']['file'][:-4]
        d = parsedate_to_datetime(e['pub_date'])
        canonical = f'{BASE}/episodes/{e["slug"]}'
        audio_src = f'/audio/{e["audio"]["file"]}' if local_audio else enclosure_url(e)
        prev_e = serial[i - 1] if i > 0 else None
        next_e = serial[i + 1] if i + 1 < len(serial) else None
        pager = '<nav class="pager" aria-label="More episodes">'
        if prev_e:
            pager += f'<a class="prev" href="/episodes/{prev_e["slug"]}"><small>← Previous · E{prev_e["episode"]}</small>{esc(prev_e["title"])}</a>'
        if next_e:
            pager += f'<a class="next" href="/episodes/{next_e["slug"]}"><small>Next · E{next_e["episode"]} →</small>{esc(next_e["title"])}</a>'
        pager += '</nav>'
        ld = {'@context': 'https://schema.org', '@type': 'PodcastEpisode', 'name': e['title'], 'url': canonical,
              'datePublished': d.date().isoformat(), 'description': (e['summary'] or '').strip(),
              'episodeNumber': e['episode'], 'timeRequired': iso_duration(e['duration']),
              'image': f'{BASE}/artwork/{e["image"]["file"]}' if e.get('image') else f'{BASE}/artwork/{show["artwork"]["file"]}',
              'associatedMedia': {'@type': 'MediaObject', 'contentUrl': enclosure_url(e), 'encodingFormat': e['audio']['type']},
              'partOfSeries': {'@type': 'PodcastSeries', 'name': show['title'], 'url': BASE + '/'},
              'partOfSeason': {'@type': 'PodcastSeason', 'seasonNumber': e['season']}}
        main = f'''<main id="main">
<article class="episode">
  <div class="head">
    <img src="/artwork/web/{stem}-640.webp" alt="{esc(e["title"])} artwork" width="640" height="640">
    <div><p class="eyebrow"><a href="/episodes/index.html" style="color:inherit;text-decoration:none">Season {e["season"]} · Episode {e["episode"]}</a></p>
    <h1>{esc(e["title"])}</h1>
    <p class="meta"><time datetime="{d.date().isoformat()}">{d.strftime("%B %-d, %Y")}</time> · {short_duration(e["duration"])}</p></div>
  </div>
  <div class="player">
    <audio controls preload="none" src="{esc(audio_src)}" title="{esc(e["title"])}">Your browser can't play this audio: <a href="{esc(audio_src)}">download the MP3</a>.</audio>
    <div class="row"><span>Listen on <a href="{APPLE}">Apple Podcasts</a> · <a href="{SPOTIFY}">Spotify</a> · <a href="/feed.xml">RSS</a></span><a href="{esc(audio_src)}" download>Download MP3</a></div>
  </div>
  <div class="notes">
    <h2>About this episode</h2>
    {paras(e["summary"])}
    <h2>Show notes</h2>
    {e["content_html"]}
  </div>
</article>
{pager}
</main>
'''
        write(os.path.join(out, 'episodes', e['slug'], 'index.html'), page(
            ctx, title=f'{e["title"]} | {show["title"]}', og_title=e['title'], desc=(e['summary'] or desc_short).strip(),
            canonical=canonical, og_image=f'{BASE}/og/{stem}.jpg', og_type='article',
            extra_meta=(f'<meta property="og:audio" content="{esc(enclosure_url(e))}">\n'
                        f'<meta property="og:audio:type" content="{esc(e["audio"]["type"])}">\n'),
            ld=json.dumps(ld, ensure_ascii=False).replace('</', '<\\/'), main=main))

    # ---------- 404
    write(os.path.join(out, '404.html'), page(
        ctx, title=f'Not found | {show["title"]}', desc=desc_short, canonical=BASE + '/', og_image=f'{BASE}/og/show.jpg', ld='{}',
        main='''<main id="main" class="show" style="display:block;text-align:center"><img src="/assets/flovatar-mark-pink.svg" alt="" width="120" height="120">
<h1>Lost in the Megaverse</h1><p style="font-size:19px">This page took a wrong turn on the Meta Highway.</p>
<p><a class="btn btn-yellow" href="/index.html">Back to the podcast</a></p></main>
''').replace(f'<link rel="canonical" href="{BASE}/">\n', '<meta name="robots" content="noindex">\n'))

    # ---------- feed, sitemap, robots
    write(os.path.join(out, 'feed.xml'), build_feed(show, eps, pguid))
    newest = parsedate_to_datetime(eps[0]['pub_date']).date().isoformat()
    urls = [f'  <url><loc>{BASE}/</loc><lastmod>{newest}</lastmod></url>', f'  <url><loc>{BASE}/episodes</loc><lastmod>{newest}</lastmod></url>']
    urls += [f'  <url><loc>{BASE}/episodes/{e["slug"]}</loc><lastmod>{parsedate_to_datetime(e["pub_date"]).date().isoformat()}</lastmod></url>' for e in serial]
    write(os.path.join(out, 'sitemap.xml'), '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + '\n'.join(urls) + '\n</urlset>\n')
    write(os.path.join(out, 'robots.txt'), f'# {HOST}: Flovatar - A Dust Odyssey (podcast)\nUser-agent: *\nAllow: /\n\nSitemap: {BASE}/sitemap.xml\n')
    n = sum(len(f) for _, _, f in os.walk(out))
    print(f'built {out}: {len(eps)} episodes, podcast:guid {pguid}, {n} files, fonts={len(font_map)}'
          + (' [local audio preview]' if local_audio else ''))


if __name__ == '__main__':
    main()
