"""Anonymous Afterparty discovery. Never request media, post URLs or private feeds."""
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

CREATOR = 'https://www.patreon.com/cw/iMagazinePL'
ORIGIN = 'https://www.patreon.com'
POST = re.compile(r'/iMagazinePL/posts/(([1-9][0-9]*)-[a-z0-9]+(?:-[a-z0-9]+)*-([0-9]{6,12}))')


def _posts(value):
    if isinstance(value, dict):
        if isinstance(value.get('post'), dict):
            yield value['post']
        value = list(value.values())
    if isinstance(value, list):
        for child in value:
            yield from _posts(child)


def _entry(post):
    match = POST.fullmatch(post['patreonUrl'])
    if not match or post['type'] != 'post' or post['postType'] != 'podcast':
        return None
    slug, number, identity = match.groups()
    if post['campaign']['id'] != '16406811' or post['id'] != identity:
        return None
    title = post['title'].strip()
    if not re.fullmatch(rf'{number}: \(Afterparty\) [^\x00-\x1f<>]{{1,400}}', title):
        return None
    stamp = datetime.fromisoformat(post['publishedAt'].replace('Z', '+00:00'))
    display = post['audio']['display']
    seconds = display['fullContentDuration']
    if (display['state'] != 'ready' or type(seconds) is not int or not 0 < seconds < 86400
            or stamp.tzinfo is None or stamp > datetime.now(timezone.utc)):
        return None
    return dict(episode=int(number), slug=slug, url=ORIGIN + match[0], title=title,
                date=stamp.astimezone(ZoneInfo('Europe/Warsaw')).date().isoformat(),
                duration=str(timedelta(seconds=seconds)))


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate JSON keys on creator page')
    return result


def cards(page):
    chunks = []
    for match in re.finditer(r'self\.__next_f\.push\((\[.*?\])\)</script>', page, re.S):
        chunk = json.loads(match[1], object_pairs_hook=_unique)
        if len(chunk) == 2 and chunk[0] == 1 and isinstance(chunk[1], str):
            chunks.append(chunk[1])
    found = {}
    for line in ''.join(chunks).split('\n'):
        if not re.match(r'^[a-f0-9]+:[\[{]', line) or '"patreonUrl"' not in line:
            continue
        for post in _posts(json.loads(line.partition(':')[2], object_pairs_hook=_unique)):
            try:
                entry = _entry(post)
            except (TypeError, KeyError, ValueError, AttributeError):
                continue
            if entry and found.setdefault(post['id'], entry) != entry:
                raise ValueError('Conflicting public cards')
    return found


def listing(p):
    req = urllib.request.Request(CREATOR, headers={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'})
    with p._open_https_no_redirect(req, timeout=30, context=p.create_ssl_context()) as response:
        raw = response.read(4_194_305)
        if response.status != 200 or len(raw) > 4_194_304 or response.headers.get_content_type() != 'text/html':
            raise ValueError('Invalid creator response')
        return cards(raw.decode())


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.posts = set()

    def handle_starttag(self, tag, attrs):
        hrefs = [value for key, value in attrs if key == 'href']
        if tag != 'a' or len(hrefs) != 1:
            return
        href = hrefs[0] or ''
        if href.startswith(ORIGIN + '/'):
            path = href[len(ORIGIN):].partition('?')[0].partition('#')[0].removesuffix('/')
            match = POST.fullmatch(path)
            if match:
                self.posts.add((match[2], match[3]))


def discover(p, xml, rows, new):
    # The archive itself is the durable queue, not a last-seen timestamp.
    all_rows = rows + new
    known = {r['episode'] for r in all_rows}
    waiting = {}
    for row in all_rows:
        n = row['episode']
        if (n.isascii() and n.isdigit() and int(n) >= 623 and n + '.5' not in known
                and p.detect_category(row['title'], n) == 'main'):
            waiting.setdefault(n, set()).add(p._canonical_episode_source_url(row['url']))
    if not waiting:
        return [], []
    targets = {n: set() for n in waiting}
    for item in ET.fromstring(xml).findall('./channel/item'):
        n = p.extract_episode_number(item.findtext('title') or '')
        if n not in waiting or len(waiting[n]) != 1:
            continue
        link = p.rss_source_url(item)
        if not link.startswith('https://retrorocketnetwork.pl/') or link not in waiting[n]:
            continue
        links = Links()
        for field in ('description', '{http://purl.org/rss/1.0/modules/content/}encoded'):
            links.feed(item.findtext(field) or '')
        targets[n].update(identity for num, identity in links.posts if num == n)
    try:
        public = listing(p) if any(targets.values()) else {}
    except Exception as exc:
        p.log.warning('Public Patreon listing unavailable: %s', type(exc).__name__)
        public = {}
    ready, missing = [], []
    for n, ids in targets.items():
        entry = public.get(next(iter(ids))) if len(ids) == 1 else None
        if entry and str(entry['episode']) == n:
            ready.append(entry)
        else:
            missing.append(n)
    return ready, missing
