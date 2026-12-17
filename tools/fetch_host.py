#!/usr/bin/env python3
"""Fetch the newest QQ Music build and extract the hook points this module needs.

When the store provides APK metadata, read just the DEX files with byte ranges.
If the store is unavailable, the official QQ Music download page identifies the current
Android build and provides a 64-bit APK that can be downloaded and hashed locally.

The extracted record is written to the cache as <versionName>.json for review or publication.

Usage:
    python3 tools/fetch_host.py            # detect, skip if known, else extract
    python3 tools/fetch_host.py --force    # re-extract even when the record exists
    python3 tools/fetch_host.py --only version   # print the detected version and exit
"""
import argparse
import concurrent.futures
import hashlib
import html
import json
import os
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import zipfile
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cdn_challenge

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOSTDB = ROOT / 'hostdb'
CACHE = pathlib.Path(os.environ.get('UMUSIC_CACHE', '/tmp/umusic-qqmusic'))

PACKAGE = 'com.tencent.qqmusic'
STORE_URL = 'https://sj.qq.com/appdetail/%s' % PACKAGE
MUSIC_DOWNLOAD_PAGE = 'https://y.qq.com/download/download.html'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

# (role, literal that only that method uses, package prefix used to disambiguate)
#
# Every literal below was confirmed against a real build; a method that mentions it is the
# one the module has to reach. Roles are the names the runtime already looks up.
MARKERS = [
    ('player.rotate_request', 'requestAdvertising, network not available', 'com.tencent.qqmusic.business.playercommon.normalplayer.optimized.ad'),
    ('sound.rights_async', '[openEffect] SVip', 'com.tencent.qqmusic.activity.soundfx.supersound.rights'),
    ('splash.gate', 'SplashEnableHelper', 'com.tencent.qqmusic.business.ad.splash'),
    ('search.hot_ad', 'KEY_CLOSE_SEARCH_HOT_WORD_PAGE_ADVERT_ID', 'com.tencent.qqmusic.fragment.search'),
    ('search.yuanbao', 'initAiAssistant', 'com.tencent.qqmusic.fragment.search'),
    ('player.yuanbao_gate', 'KEY_AI_AGENT_SHOW_IN_PLAYER_PAGE_V2', 'com.tencent.qqmusic.business.playernew.view.playersong.multimodeentrance'),
    ('search.ai_logo', 'showAiAssistantPag needAnim ', 'com.tencent.qqmusic.fragment.search'),
    ('comment.ad_manager', 'onAdLoaded: no ad', 'com.tencent.qqmusic.business.ad.comment'),
    ('player.share_guide', 'showShareGuide: isHit = ', 'com.tencent.qqmusic.business.playernew.view'),
    ('player.live_guide', '[showLiveBubbleV2] color = ', 'com.tencent.qqmusic.business.playernew.view.live'),
    ('player.live_guide_legacy', 'showLiveBubble but isHitAbt and showPop', 'com.tencent.qqmusic.business.playernew.view.live'),
    ('player.music_pet', '[updateMusicPetUi]showMusicPet     WebBoost.webviewInitData().value =null', 'com.tencent.qqmusic.business.playernew.view.playersong'),
    ('vip.remind', 'openVipRemindDialog', 'com.tencent.qqmusic.dialog.vipremind'),
]

EXTRACTION_REVISION = 1
MORE = 'com/tencent/qqmusic/fragment/morefeatures/'
SETTING_VIEW = MORE + 'settings/view/SettingView'
SETTING = MORE + 'settings/base/Setting'
FIELD_MARKERS = {
    'search.yuanbao': ('search.yuanbao_view', 'Landroid/view/View;'),
    'search.ai_logo': ('search.ai_logo_view', 'Lcom/tencent/qqmusic/pag/QQMusicPAGImageView;'),
    'player.music_pet': ('player.music_pet_view', 'Landroid/widget/FrameLayout;'),
}
RIGHTS = 'com/tencent/qqmusic/activity/soundfx/supersound/rights/SoundEffectRightsManager'
SEARCH = 'com/tencent/qqmusic/fragment/search/'
HINT = 'Lcom/tencent/qqmusic/business/online/response/gson/SearchResultHintItemGson;'
RX_TYPES = {'Lrx/Observable;', 'Lrx/d;'}

# A marker is a candidate only when the actual DEX signature matches the feature.
MARKER_SIGNATURES = {
    'search.yuanbao': ({'V'}, ()),
    'player.yuanbao_gate': ({'Z'}, ('I',)),
    'search.ai_logo': ({'V'}, ('Z',)),
    'comment.ad_manager': ({'V'}, ('Ljava/util/List;',)),
    'player.share_guide': ({'V'}, ('I',)),
    'player.live_guide': ({'V'}, ('I', 'Ljava/lang/String;', 'I')),
    'player.live_guide_legacy': ({'V'}, None),
    'player.music_pet': ({'V'}, ()),
    'player.rotate_request': (RX_TYPES, None),
    'sound.rights_async': (RX_TYPES, ('I', 'I')),
}


def java_type(descriptor):
    return {'Z':'boolean', 'I':'int'}.get(descriptor, descriptor.removeprefix('L').removesuffix(';').replace('/', '.'))


def method_target(owner, name, params):
    return f"{owner.replace('/', '.')}#{name}({','.join(map(java_type, params))})"


PLAYER_PACKAGE = 'com/tencent/qqmusic/business/playernew/view/playersong/'
PLAYER_QUEUE_MARKERS = ('add event  =', 'GuidePopManager')
CAST_PLAYLIST = 'com/tencent/qqmusicplayerprocess/audio/playlist/'
CAST_SONG = 'Lcom/tencent/qqmusicplayerprocess/songinfo/SongInfo;'
CAST_SERVICE = 'com/tencent/qqmusicplayerprocess/qqmusicdlna/IQPlayService'
CAST_UPNP = 'com/tencent/qqmusicplayerprocess/qqmusicdlna/LibUpnp'
CAST_DEVICE = 'Lcom/tencent/qqmusicplayerprocess/qqmusicdlna/LibUpnpDevice;'
CAST_RESUME_MARKERS = {'[resumeLogicForQplay] bRet = ': 'cast.resume',
                       'play() >>> SEND PLAY COMMAND!': 'cast.play',
                       'pause() >>> SEND PAUSE COMMAND!': 'cast.pause'}
CAST_MARKERS = {
    'intentReceiverOnReceiveWithAudioManagerForQplay---1': 'cast.event',
    'DLNA TEST play state change,old:': 'cast.state',
    'TRANSPORTSTATE_FROM_DMR': 'cast.progress',
}
WORKERS = 16


def log(msg):
    print(msg, flush=True)


_COOKIES = {}


class ApkReadError(OSError):
    """The CDN did not provide a readable APK."""


def _curl(url, headers):
    cmd = ['curl', '-sS', '--max-time', '120', '--retry', '2', '--retry-delay', '2', '-L']
    for header in headers:
        cmd += ['-H', header]
    cmd += ['--write-out', '\n%{http_code}\n%header{content-range}', url]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise OSError('curl failed: %s' % result.stderr.decode()[:120])
    body, status, content_range = result.stdout.rsplit(b'\n', 2)
    return body, int(status), content_range.strip()


def _cookies(url, fresh=False):
    """Reuse the challenge result for this CDN URL."""
    if url in _COOKIES and not fresh:
        return _COOKIES[url]
    body, status, _ = _curl(url, ['User-Agent: %s' % UA, 'Accept: */*', 'Range: bytes=0-0'])
    if not cdn_challenge.looks_like_challenge(body):
        if status == 206:
            _COOKIES[url] = []
        return None
    pairs = cdn_challenge.solve(body)
    _COOKIES[url] = pairs
    return pairs


def byte_range(url, start, end, referer):
    """Reads an inclusive byte range, solving the CDN challenge when it appears.

    The CDN answers bare requests with a short script that computes two cookies. Solving it
    takes one Node run and the cookies then last for the rest of the download, so a range read
    normally costs a single request.
    """
    headers_range = 'Range: bytes=%d-%d' % (start, end)
    base = ['Referer: %s' % referer, 'User-Agent: %s' % UA, 'Accept: */*',
            'Accept-Encoding: identity', 'Cache-Control: no-cache', headers_range]
    expected_range = f'bytes {start}-{end}/'.encode()
    expected_size = end - start + 1
    separator = '&' if '?' in url else '?'
    # Some CDN responses are cached by URL alone. Give each requested range its own URL.
    range_url = f'{url}{separator}hostdb_range={start}-{end}'
    refresh_cookies = False
    for attempt in range(3):
        pairs = _cookies(url, fresh=refresh_cookies)
        headers = list(base)
        if pairs:
            headers.append('Cookie: %s' % cdn_challenge.cookie_header(pairs))
        request_url = range_url if attempt == 0 else f'{range_url}&hostdb_retry={attempt}'
        body, status, content_range = _curl(request_url, headers)
        if (status == 206 and content_range.startswith(expected_range)
                and len(body) == expected_size):
            return body
        refresh_cookies = cdn_challenge.looks_like_challenge(body)
        reason = ('CDN challenge' if refresh_cookies else
                  f'HTTP {status}, Content-Range {content_range!r}, {len(body)} bytes')
        error = f'range {start}-{end}: {reason}'
        if status == 567 and not refresh_cookies:
            raise ApkReadError(error)
        if attempt < 2:
            wait = 3 * (2 ** attempt)
            log(f'{error}; retrying in {wait}s')
            time.sleep(wait)
    raise ApkReadError(error)


# --------------------------------------------------------------------------- store


def detect():
    """Finds the newest Android build and a source for its APK metadata."""
    headers = ['User-Agent: %s' % UA, 'Accept: text/html', 'Accept-Language: zh-CN,zh;q=0.9']
    urls = (STORE_URL, f'https://a.app.qq.com/o/simple.jsp?pkgname={PACKAGE}',
            f'https://android.myapp.com/myapp/detail.htm?apkName={PACKAGE}',
            f'https://sj.qq.com/myapp/detail.htm?apkName={PACKAGE}')
    for url in urls:
        try:
            info = detect_from_store(url, headers)
        except (OSError, ValueError) as error:
            log(f'store version metadata unavailable at {url}: {error}')
        else:
            log(f'store version metadata found at {url}')
            return info
    try:
        version, music_url = detect_from_music_site(headers)
        log(f'QQ Music download page reports Android {version}')
        try:
            info = recorded_build(version)
        except FileNotFoundError:
            if not music_url:
                raise ValueError(f'no official 64-bit APK link for QQ Music {version}')
            return {'version_name': version, 'music_url': music_url}
        if 'music_url' in info and music_url:
            info['music_url'] = music_url
        return info
    except (OSError, ValueError) as error:
        raise SystemExit(f'no official source provided usable QQ Music metadata: {error}') from error


def detect_from_music_site(headers):
    body, status, _ = _curl(MUSIC_DOWNLOAD_PAGE, headers)
    if status != 200:
        raise ValueError(f'QQ Music download page returned HTTP {status}')
    text = body.decode('utf-8', 'replace')
    match = re.search(r'<h3[^>]*>\s*Android Phone\s*<span[^>]*>\s*最新版\s*[:：]\s*'
                      r'([0-9]+(?:\.[0-9]+)+)\s*</span>', text)
    if not match:
        raise ValueError('missing Android version on the QQ Music download page')
    for href in re.findall(r'<a\b[^>]*\bhref="([^"]+)"\s+data-type="4"', text):
        url = html.unescape(href)
        parts = urllib.parse.urlsplit(url)
        file = urllib.parse.parse_qs(parts.query).get('file', [''])[0]
        if (parts.scheme == 'https' and parts.netloc == 'c.y.qq.com'
                and parts.path == '/cgi-bin/file_redirect.fcg' and file.endswith('_64.apk')):
            return match.group(1), url
    return match.group(1), None


def download_music_apk(info, path):
    version = info['version_name']
    log(f'Downloading the official 64-bit APK for QQ Music {version}')
    subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location',
                    '--proto', '=https', '--proto-redir', '=https', '--max-time', '600',
                    '--max-filesize', str(512 * 1024 * 1024), '--retry', '1',
                    '--user-agent', UA, '--referer', MUSIC_DOWNLOAD_PAGE,
                    '--output', str(path), info['music_url']], check=True)
    size = path.stat().st_size
    digest = hashlib.md5(usedforsecurity=False)
    with path.open('rb') as apk:
        for chunk in iter(lambda: apk.read(1024 * 1024), b''):
            digest.update(chunk)
    md5 = digest.hexdigest().upper()
    if 'md5' in info and (md5 != info['md5'] or size != info['size']):
        raise ApkReadError(f'official APK no longer matches the recorded size and MD5 for {version}')
    with zipfile.ZipFile(path) as apk:
        strings, _ = _string_pool(apk.read('AndroidManifest.xml'))
        # In these APKs, direct reads of the root manifest attributes are unreliable.
        if PACKAGE not in strings or version not in strings:
            raise ApkReadError(f'official APK does not identify QQ Music {version}')
    info.update(md5=md5, size=size)


def detect_from_store(url, headers):
    html, status, _ = _curl(url, headers)
    if status != 200:
        raise ValueError(f'HTTP {status}')
    text = html.decode('utf-8', 'replace')
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', text, re.S)
    if not match:
        raise ValueError('missing __NEXT_DATA__')

    found = []
    data = json.loads(match.group(1))

    def walk(node):
        if isinstance(node, dict):
            # download_url may be blank on some responses, so the package name is the key
            if node.get('pkg_name') == PACKAGE and node.get('version_name'):
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    for entry in found:
        version = entry['version_name']
        md5 = str(entry.get('md_5') or '').upper()
        size = str(entry.get('apk_size') or '')
        if (not re.fullmatch(r'[0-9]+(?:\.[0-9]+)+', str(version))
                or not re.fullmatch(r'[A-F0-9]{32}', md5)
                or not re.fullmatch(r'[1-9][0-9]*', size)):
            continue
        url = entry.get('download_url') or download_url(md5)
        url = url.replace('http://imtt2.dd.qq.com', 'https://imtt2.dd.qq.com')
        return {'version_name': version, 'url': url, 'md5': md5, 'size': int(size)}
    raise ValueError('missing QQ Music version, APK size or MD5')


def download_url(md5):
    if not re.fullmatch(r'[0-9A-Fa-f]{32}', md5):
        raise ValueError('expected a 32-digit APK MD5')
    return 'https://imtt2.dd.qq.com/sjy.00009/sjy.00004/16891/apk/%s.apk' % md5.upper()


def recorded_build(version):
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)+', version):
        raise ValueError('expected a dotted QQ Music version')
    record = json.loads((HOSTDB / f'{version}.json').read_text())
    apk = record.get('apk', {})
    size = apk.get('size', 0)
    if record.get('versionName') != version or not isinstance(size, int) or size <= 0:
        raise ValueError(f'{version}: missing or invalid APK metadata')
    md5 = apk.get('md5', '').upper()
    info = {'version_name': version, 'url': download_url(md5), 'md5': md5, 'size': size}
    if record.get('musicDownloadUrl'):
        info['music_url'] = record['musicDownloadUrl']
    return info


# --------------------------------------------------------------------------- zip


def central_directory(url, size, referer):
    """Reads the zip central directory without touching the rest of the file.

    The CDN occasionally answers a range request with nothing useful, so the tail is retried
    a few times before giving up; the directory itself is large enough that one bad read
    should not end the run.
    """
    tail = b''
    for attempt in range(4):
        try:
            tail = byte_range(url, max(0, size - 65536), size - 1, referer)
        except OSError as error:
            raise ApkReadError(f'cannot read ZIP tail: {error}') from error
        if tail.rfind(b'PK\x05\x06') >= 0:
            break
        log('retry central directory tail (%d)' % (attempt + 1))
    eocd = tail.rfind(b'PK\x05\x06')
    if eocd < 0:
        raise ApkReadError('end of central directory not found')
    cd_size = struct.unpack_from('<I', tail, eocd + 12)[0]
    cd_off = struct.unpack_from('<I', tail, eocd + 16)[0]
    body = byte_range(url, cd_off, cd_off + cd_size - 1, referer)
    return body


def dex_entries(cd, every=False):
    """(name, local_header_offset, compressed_size, uncompressed_size) for every dex."""
    out = []
    p = 0
    while p + 46 <= len(cd) and cd[p:p + 4] == b'PK\x01\x02':
        method = struct.unpack_from('<H', cd, p + 10)[0]
        csize = struct.unpack_from('<I', cd, p + 20)[0]
        usize = struct.unpack_from('<I', cd, p + 24)[0]
        nlen, elen, clen = struct.unpack_from('<HHH', cd, p + 28)
        lho = struct.unpack_from('<I', cd, p + 42)[0]
        name = cd[p + 46:p + 46 + nlen].decode('utf-8', 'replace')
        if every or (name.startswith('classes') and name.endswith('.dex')):
            out.append((name, lho, csize, usize, method))
        p += 46 + nlen + elen + clen
    return out


CHUNK = 2 * 1024 * 1024        # one range request; the CDN caps a connection near 130 KB/s
CHUNKS_PER_FILE = 6            # parallel connections per dex


def ranged(url, start, end, referer):
    """Reads start..end, splitting into chunks when the span is worth parallelising.

    A single connection tops out around 130 KB/s while each additional connection adds its
    own share, so a large read is split and fetched concurrently. Small reads stay on one
    request to avoid extra round trips.
    """
    length = end - start + 1
    if length <= CHUNK:
        return byte_range(url, start, end, referer)

    bounds = []
    pos = start
    step = max(CHUNK, length // CHUNKS_PER_FILE)
    while pos <= end:
        stop = min(pos + step - 1, end)
        bounds.append((pos, stop))
        pos = stop + 1

    parts = [None] * len(bounds)

    def worker(index):
        lo, hi = bounds[index]
        parts[index] = byte_range(url, lo, hi, referer)

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(bounds)) as pool:
        list(pool.map(worker, range(len(bounds))))
    return b''.join(parts)


def read_dex(url, entry, referer, cache_dir):
    """Pulls one dex, reusing a cached copy when the same build was fetched before.

    A full run moves ~87 MB over a rate-limited link, so the cache matters while iterating
    on the analysis itself.
    """
    name, lho, csize, usize, method = entry
    cache = cache_dir / name
    if cache.is_file() and cache.stat().st_size == usize:
        return name, cache.read_bytes()
    head = ranged(url, lho, lho + 64, referer)
    if head[:4] != b'PK\x03\x04':
        raise ValueError('%s: bad local header' % name)
    nlen, elen = struct.unpack_from('<HH', head, 26)
    start = lho + 30 + nlen + elen
    raw = ranged(url, start, start + csize - 1, referer)
    if len(raw) != csize:
        raise ValueError('%s: short read %d/%d' % (name, len(raw), csize))
    if method not in (0, 8):
        raise ValueError('%s: unexpected compression %d' % (name, method))
    data = raw if method == 0 else zlib.decompress(raw, -15)
    if not data.startswith(b'dex\n'):
        raise ValueError('%s: not a dex (got %r)' % (name, data[:8]))
    if len(data) != usize:
        raise ValueError('%s: size mismatch %d/%d' % (name, len(data), usize))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(data)
    return name, data


# --------------------------------------------------------------------------- dex scan


def uleb(data, p):
    result = 0
    shift = 0
    while True:
        byte = data[p]
        p += 1
        result |= (byte & 0x7f) << shift
        shift += 7
        if byte < 0x80:
            return result, p


class Dex:
    def __init__(self, data):
        self.d = data
        # dex header: every table appears as (size, offset) pairs, so the offset is the
        # second word. Reading size where offset belongs silently walks the wrong table.
        self.str_size = struct.unpack_from('<I', data, 56)[0]
        self.str_off = struct.unpack_from('<I', data, 60)[0]
        self.type_off = struct.unpack_from('<I', data, 68)[0]
        self.proto_off = struct.unpack_from('<I', data, 76)[0]
        self.field_off = struct.unpack_from('<I', data, 84)[0]
        self.method_size, self.method_off = struct.unpack_from('<II', data, 88)
        self.class_defs_size = struct.unpack_from('<I', data, 96)[0]
        self.class_defs_off = struct.unpack_from('<I', data, 100)[0]

    def string(self, index):
        off = struct.unpack_from('<I', self.d, self.str_off + index * 4)[0]
        size, p = uleb(self.d, off)
        return self.d[p:p + size].decode('utf-8', 'replace')

    def wanted_strings(self, literals):
        """Maps literal -> string index for the literals this dex actually holds."""
        wanted = {}
        for index in range(self.str_size):
            value = self.string(index)
            if value in literals:
                wanted[value] = index
        return wanted

    def descriptor(self, type_index):
        index = struct.unpack_from('<I', self.d, self.type_off + type_index * 4)[0]
        return self.string(index)

    def field_parts(self, index):
        owner, field_type, name = struct.unpack_from('<HHI', self.d, self.field_off + index * 8)
        return self.descriptor(owner)[1:-1], self.descriptor(field_type), self.string(name)

    def discover_feature(self, owner, name, index, code_off, access):
        roles = []
        if owner == SEARCH + 'OnlineSearchFragment':
            if not access & 8 and self.signature(index) == ('Landroid/text/SpannableString;', (HINT,)):
                roles.append(('search.hint_text', method_target(owner, name, (HINT,))))
        elif owner == RIGHTS:
            ret, params = self.signature(index)
            if params == ('I', 'I') and ret.startswith('L' + RIGHTS.rsplit('/', 1)[0] + '/'):
                if any(self.owner_of(ins[1]) == ('io/reactivex/Single', 'blockingGet')
                       for ins in self.instructions(code_off) if (ins[0] & 255) in (0x6e, 0x74)):
                    roles.append(('sound.rights_sync', method_target(owner, name, params)))
        elif owner.startswith(MORE) and name == 'onBindViewHolder':
            ret, params = self.signature(index)
            if (ret, params) == ('V', ('Landroidx/recyclerview/widget/RecyclerView$ViewHolder;', 'I')):
                # The drawer adapter takes MoreFeaturesFragment in its constructor.
                # A generic settings adapter also calls setSetting, so require both.
                instructions = list(self.instructions(code_off))
                if any(self.owner_of(ins[1]) == (SETTING_VIEW, 'setSetting')
                       for ins in instructions if (ins[0] & 255) in (0x6e, 0x74)):
                    fields = {self.field_parts(ins[1]) for ins in instructions if (ins[0] & 255) == 0x54}
                    rows = [(cls, field) for cls, typ, field in fields
                            if cls.startswith(owner + '$') and typ == 'L' + SETTING_VIEW + ';']
                    if len(rows) == 1:
                        cls, field = rows[0]
                        roles.extend((('more.red_dot_bind', method_target(owner, name, params)),
                                      ('more.red_dot_row', cls.replace('/', '.') + '#' + field)))
        elif owner == SETTING_VIEW:
            # After reading the model's plain-dot flag, the binder reads the ImageView
            # it toggles. Require that same field to be read for getVisibility as well.
            if self.signature(index) == ('V', ()):
                reads_flag = False
                image = None
                candidates = set()
                queried = set()
                for ins in self.instructions(code_off):
                    op = ins[0] & 255
                    if op == 0x54:
                        cls, typ, field = self.field_parts(ins[1])
                        image = field if cls == owner and typ == 'Landroid/widget/ImageView;' else None
                    elif op in (0x6e, 0x74):
                        called_owner, called = self.owner_of(ins[1])
                        if (called_owner, called) == (SETTING, 'isShowRedDot'):
                            reads_flag = True
                        if image and called == 'getVisibility':
                            queried.add(image)
                        if image and reads_flag and called == 'setVisibility' and not candidates:
                            candidates.add(image)
                        image = None
                for field in candidates & queried:
                    roles.append(('more.red_dot_view', owner.replace('/', '.') + '#' + field))
        return roles

    def method_id(self, index):
        if not 0 <= index < self.method_size:
            raise ValueError('method index out of range: %d' % index)
        return struct.unpack_from('<HHI', self.d, self.method_off + index * 8)

    def owner_of(self, index):
        owner, _, name = self.method_id(index)
        return self.descriptor(owner)[1:-1], self.string(name)

    def signature(self, index):
        _, proto, _ = self.method_id(index)
        ret, params_off = struct.unpack_from('<II', self.d, self.proto_off + proto * 12 + 4)
        count = struct.unpack_from('<I', self.d, params_off)[0] if params_off else 0
        params = struct.unpack_from('<%dH' % count, self.d, params_off + 4) if count else ()
        return self.descriptor(ret), tuple(self.descriptor(t) for t in params)

    def instructions(self, code_off):
        count = struct.unpack_from('<I', self.d, code_off + 12)[0]
        code = struct.unpack_from('<%dH' % count, self.d, code_off + 16)
        offset = 0
        while offset < count:
            unit = code[offset]
            opcode = unit & 0xff
            if unit in (0x100, 0x200, 0x300):
                size = code[offset + 1]
                if unit == 0x100:
                    width = 4 + 2 * size
                elif unit == 0x200:
                    width = 2 + 4 * size
                else:
                    size = code[offset + 2] | code[offset + 3] << 16
                    width = 4 + (code[offset + 1] * size + 1) // 2
            elif opcode == 0x18:
                width = 5
            elif opcode in (0xfa, 0xfb):
                width = 4
            elif opcode in (0x03, 0x06, 0x09, 0x14, 0x17, 0x1b, 0x24, 0x25, 0x26, 0x2a, 0x2b, 0x2c, 0xfc, 0xfd) or 0x6e <= opcode <= 0x72 or 0x74 <= opcode <= 0x78:
                width = 3
            elif opcode in (0x02, 0x05, 0x08, 0x13, 0x15, 0x16, 0x19, 0x1a, 0x1c, 0x1f, 0x20, 0x22, 0x23, 0x29, 0xfe, 0xff) or 0x2d <= opcode <= 0x3d or 0x44 <= opcode <= 0x6d or 0x90 <= opcode <= 0xaf or 0xd0 <= opcode <= 0xe2:
                width = 2
            else:
                width = 1
            yield code[offset:offset + width]
            offset += width

    def player_queue(self, index, code_off, owner, name, tag_index):
        ret, params = self.signature(index)
        if ret != 'V' or len(params) != 1 or not params[0].startswith('L' + PLAYER_PACKAGE):
            return None
        event = params[0][1:-1]
        names, show_flags = set(), set()
        seen_tag = False
        for instruction in self.instructions(code_off):
            opcode = instruction[0] & 0xff
            if opcode == 0x1a and instruction[1] == tag_index:
                seen_tag = True
            elif opcode == 0x1b and (instruction[1] | instruction[2] << 16) == tag_index:
                seen_tag = True
            elif opcode in (0x6e, 0x74):  # invoke-virtual, including the range form
                reference = instruction[1]
                called_owner, called_name = self.owner_of(reference)
                if called_owner != event:
                    continue
                called_ret, called_params = self.signature(reference)
                if called_params:
                    continue
                if called_ret == 'Ljava/lang/String;' and not seen_tag:
                    names.add(called_name)
                elif called_ret == 'Z' and seen_tag:
                    show_flags.add(called_name)
        if not seen_tag or len(names) != 1 or len(show_flags) != 1:
            return None
        dotted_owner = owner.replace('/', '.')
        dotted_event = event.replace('/', '.')
        return (
            f'{dotted_owner}#{name}({dotted_event})',
            f'{dotted_event}#{names.pop()}()',
            f'{dotted_event}#{show_flags.pop()}()',
        )

    def cast_target(self, index, code_off, owner, name, role):
        """Match the playlist implementations and their actual calls, excluding event senders."""
        ret, params = self.signature(index)
        expected = {
            'cast.event': ('Z', ('Landroid/content/Intent;',)),
            'cast.state': ('V', ('I',)),
            'cast.progress': ('J', ()),
        }
        if (ret, params) != expected[role]:
            return None
        prefix = owner.replace('/', '.')
        target = f'{prefix}#{name}(' + {'cast.event': 'android.content.Intent', 'cast.state': 'int'}.get(role, '') + ')'
        if role == 'cast.state':
            return (target,)
        calls = set()
        for instruction in self.instructions(code_off):
            if instruction[0] & 0xff not in (0x6e, 0x6f, 0x70, 0x71, 0x72, 0x74, 0x75, 0x76, 0x77, 0x78):
                continue
            ref = instruction[1]
            called_owner, called_name = self.owner_of(ref)
            calls.add((called_owner, called_name, *self.signature(ref)))
        if role == 'cast.progress':
            if (CAST_SERVICE, 'isCurRendererNotPCMMode', 'Z', ()) not in calls:
                return None
            return (target,)
        current = {n for o, n, r, p in calls if o == owner and r == CAST_SONG and not p}
        song_ids = {n for o, n, r, p in calls if o == CAST_SONG[1:-1] and r == 'J' and not p}
        # SongInfo also exposes length. The QPlay track command takes the real song ID.
        if len(song_ids) > 1:
            song_ids = self.cast_queue_song_ids(code_off)
        if len(current) != 1 or len(song_ids) != 1:
            return None
        return (target, f'{prefix}#{current.pop()}()',
                f"{CAST_SONG[1:-1].replace('/', '.')}#{song_ids.pop()}()")

    def cast_queue_song_ids(self, code_off):
        """Find the SongInfo long passed directly to the QPlay track-number command."""
        song_ids = set()
        previous = []
        for instruction in self.instructions(code_off):
            opcode = instruction[0] & 0xff
            if opcode in (0x72, 0x78) and len(previous) == 2:
                if self.owner_of(instruction[1]) == (CAST_SERVICE, 'sendMsgSetTrackNum'):
                    call, move = previous
                    if call[0] & 0xff in (0x6e, 0x74) and move[0] & 0xff == 0x0b:
                        owner, name = self.owner_of(call[1])
                        if owner == CAST_SONG[1:-1] and self.signature(call[1]) == ('J', ()):
                            song_ids.add(name)
            previous = [*previous[-1:], instruction]
        return song_ids

    def cast_resume_target(self, index, code_off, owner, name, role, access):
        ret, params = self.signature(index)
        if role == 'cast.resume':
            if access & 8 or not owner.startswith(CAST_PLAYLIST) or (ret, params) != ('V', ()):
                return None
            calls = {(self.owner_of(i[1]), self.signature(i[1])) for i in self.instructions(code_off)
                     if i[0] & 0xff in (0x72, 0x78)}
            callback = (f'L{CAST_SERVICE.rsplit("/", 1)[0]}/IQPlayActionCallback;',)
            if ((CAST_SERVICE, 'play'), ('Z', callback)) not in calls:
                return None
            return (f'{owner.replace("/", ".")}#{name}()',)
        if not access & 8 or owner != CAST_UPNP or (ret, params) != ('Z', (CAST_DEVICE,)):
            return None
        return (f'{owner.replace("/", ".")}#{name}({CAST_DEVICE[1:-1].replace("/", ".")})',)

    def scan(self, wanted, feature_hits=None):
        """Every (literal, owner, method) whose code mentions one of the wanted literals."""
        if not wanted and feature_hits is None:
            return []
        by_index = {index: literal for literal, index in wanted.items() if literal != PLAYER_QUEUE_MARKERS[1]}
        hits = []
        for class_index in range(self.class_defs_size):
            off = self.class_defs_off + class_index * 32
            data_off = struct.unpack_from('<I', self.d, off + 24)[0]
            if data_off == 0:
                continue
            p = data_off
            static_fields, p = uleb(self.d, p)
            instance_fields, p = uleb(self.d, p)
            direct_methods, p = uleb(self.d, p)
            virtual_methods, p = uleb(self.d, p)
            for _ in range(static_fields + instance_fields):
                _, p = uleb(self.d, p)
                _, p = uleb(self.d, p)
            class_owner = self.descriptor(struct.unpack_from('<I', self.d, off)[0])[1:-1] if feature_hits is not None else ''
            discover = (class_owner.startswith(MORE) or class_owner == RIGHTS
                        or class_owner == SEARCH + 'OnlineSearchFragment')
            drawer = False
            for count in (direct_methods, virtual_methods):
                method_index = 0
                for _ in range(count):
                    diff, p = uleb(self.d, p)
                    access, p = uleb(self.d, p)
                    code_off, p = uleb(self.d, p)
                    method_index += diff
                    if code_off == 0:
                        continue
                    if discover:
                        owner, name = self.owner_of(method_index)
                        if owner.startswith(MORE) and name == '<init>':
                            drawer |= ('L' + MORE + 'MoreFeaturesFragment;') in self.signature(method_index)[1]
                        if name != 'onBindViewHolder' or drawer:
                            for role, target in self.discover_feature(owner, name, method_index, code_off, access):
                                feature_hits.setdefault(role, set()).add(target)
                    for literal in self.mentions(code_off, by_index):
                        owner, name = self.owner_of(method_index)
                        # A class initialiser only declares the constant; it does not act
                        # on it, so it is never the hook target.
                        if name in ('<clinit>', '<init>'):
                            continue
                        queue = None
                        if literal == PLAYER_QUEUE_MARKERS[0] and not access & 0x8 and owner.startswith(PLAYER_PACKAGE):
                            tag_index = wanted.get(PLAYER_QUEUE_MARKERS[1])
                            if tag_index is not None:
                                queue = self.player_queue(method_index, code_off, owner, name, tag_index)
                        if literal in CAST_MARKERS:
                            if access & 0x8 or not owner.startswith(CAST_PLAYLIST):
                                continue
                            queue = self.cast_target(method_index, code_off, owner, name, CAST_MARKERS[literal])
                            if queue is None:
                                continue
                        if literal in CAST_RESUME_MARKERS:
                            queue = self.cast_resume_target(method_index, code_off, owner, name, CAST_RESUME_MARKERS[literal], access)
                            if queue is None:
                                continue
                        if queue is None and feature_hits is not None:
                            for role, marker, prefix in MARKERS:
                                if literal != marker or role not in MARKER_SIGNATURES or not owner.startswith(prefix.replace('.', '/') + '/'):
                                    continue
                                ret, params = self.signature(method_index)
                                returns, expected = MARKER_SIGNATURES[role]
                                if ret in returns and (params == expected or (expected is None and len(params) == 1 and params[0].startswith('L'))):
                                    feature_hits.setdefault(role, set()).add(method_target(owner, name, params))
                                    if role in FIELD_MARKERS:
                                        field_role, field_type = FIELD_MARKERS[role]
                                        fields = {self.field_parts(ins[1]) for ins in self.instructions(code_off)
                                                  if (ins[0] & 255) == 0x54}
                                        for cls, typ, field in fields:
                                            if cls == owner and typ == field_type:
                                                feature_hits.setdefault(field_role, set()).add(cls.replace('/', '.') + '#' + field)
                        hits.append((literal, owner, name, queue))
        return hits

    def mentions(self, code_off, by_index):
        if not by_index:
            return
        found = set()
        for ins in self.instructions(code_off):
            op = ins[0] & 255
            if op in (0x1a, 0x1b):
                ref = ins[1] if op == 0x1a else ins[1] | ins[2] << 16
                literal = by_index.get(ref)
                if literal is not None and literal not in found:
                    found.add(literal)
                    yield literal


def read_manifest(url, size, referer):
    """Reads AndroidManifest.xml out of the APK and returns its versionCode.

    The manifest is binary XML, but the attribute name and the value are plain strings in the
    pool. Looking for the versionCode attribute and taking the 32-bit word that follows it is
    enough for one number and avoids reimplementing the whole format.
    """
    cd = central_directory(url, size, referer)
    for name, lho, csize, usize, method in zip_entries(cd):
        if name != 'AndroidManifest.xml':
            continue
        head = ranged(url, lho, lho + 64, referer)
        if head[:4] != b'PK\x03\x04':
            return None
        nlen, elen = struct.unpack_from('<HH', head, 26)
        start = lho + 30 + nlen + elen
        raw = ranged(url, start, start + csize - 1, referer)
        data = zlib.decompress(raw, -15) if method == 8 else raw
        return manifest_version_code(data)
    return None


def zip_entries(cd):
    return dex_entries(cd, every=True)


def manifest_version_code(data):
    """Reads android:versionCode from a binary XML manifest.

    Binary XML interleaves a string pool with a stream of chunks. Resolving the attribute
    name through the pool and then reading the typed value is exact, whereas pattern matching
    over the raw bytes picks up unrelated integers.
    """
    try:
        pool, index = _string_pool(data)
        # Walk chunks looking for the start-element that carries the attribute.
        p = index
        while p + 8 <= len(data):
            chunk_type, header_size, chunk_size = struct.unpack_from('<HHI', data, p)
            if chunk_size < 8 or p + chunk_size > len(data):
                break
            if chunk_type == 0x0102:                     # START_ELEMENT
                found = _element_version_code(data, p, header_size, pool)
                if found:
                    return found
            p += chunk_size
    except Exception:
        return None
    return None


def _string_pool(data):
    chunk_type, header_size, chunk_size = struct.unpack_from('<HHI', data, 8)
    if chunk_type != 0x0001:
        raise ValueError('no string pool')
    count, _styles, flags, strings_start = struct.unpack_from('<IIII', data, 16)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from('<%dI' % count, data, 28)
    base = 8 + strings_start
    pool = []
    for off in offsets:
        pos = base + off
        if utf8:
            pos += 2 if data[pos] & 0x80 else 1          # utf16 length
            length = data[pos]
            if length & 0x80:
                length = ((length & 0x7f) << 8) | data[pos + 1]
                pos += 1
            pos += 1
            pool.append(data[pos:pos + length].decode('utf-8', 'replace'))
        else:
            length = struct.unpack_from('<H', data, pos)[0]
            pos += 2
            if length & 0x8000:
                length = ((length & 0x7fff) << 16) | struct.unpack_from('<H', data, pos)[0]
                pos += 2
            pool.append(data[pos:pos + length * 2].decode('utf-16-le', 'replace'))
    return pool, 8 + chunk_size


def _element_version_code(data, start, header_size, pool):
    ext = start + header_size
    _ns, name_idx, attr_start, attr_size, attr_count = struct.unpack_from('<IIHHH', data, ext)
    if pool[name_idx] != 'manifest':
        return None          # only the root element carries android:versionCode
    # Attribute record: ns(u4) name(u4) rawValue(u4) typedValue{size(u2) res0(u1) type(u1) data(u4)}
    base = ext + attr_start
    for i in range(attr_count):
        off = base + i * attr_size
        _ans, aname, _araw = struct.unpack_from('<III', data, off)
        _size, _res0, _type, adata = struct.unpack_from('<HBBI', data, off + 12)
        if aname < len(pool) and pool[aname] == 'versionCode':
            return adata
    return None


# --------------------------------------------------------------------------- main


def records_for(apk_url, apk_size, referer, literals, feature_hits, cache_dir):
    """Downloads every dex in parallel and collects the marker hits."""
    cd = central_directory(apk_url, apk_size, referer)
    entries = dex_entries(cd)
    return scan_dex_files(entries, lambda entry: read_dex(apk_url, entry, referer, cache_dir),
                          literals, feature_hits)


def scan_local_apk(path, literals):
    feature_hits = {}
    with zipfile.ZipFile(path) as apk:
        entries = [(name,) for name in apk.namelist() if re.fullmatch(r'classes[0-9]*\.dex', name)]

        def read_entry(entry):
            name, = entry
            return name, apk.read(name)

        hits = scan_dex_files(entries, read_entry, literals, feature_hits)
    return hits, feature_hits


def scan_dex_files(entries, read_entry, literals, feature_hits):
    log('dex entries: %d' % len(entries))
    results = {}
    failures = []
    wanted_literals = set(literals)

    def worker(entry):
        try:
            name, data = read_entry(entry)
            if not data.startswith(b'dex\n'):
                raise ValueError('invalid DEX header')
            return name, data, None
        except Exception as err:                # Report every unreadable entry.
            return entry[0], None, err

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for name, data, err in pool.map(worker, entries):
            if err:
                failures.append('%s: %s' % (name, err))
                continue
            dex = Dex(data)
            wanted = dex.wanted_strings(wanted_literals)
            for literal, owner, method, queue in dex.scan(wanted, feature_hits):
                results.setdefault(literal, []).append((owner, method, queue))

    for message in failures:
        log('warning: %s' % message)
    if not entries or failures:
        raise ApkReadError(f'incomplete DEX scan: {len(failures)} failures in {len(entries)} entries')
    return results


def extract_from_cdn(info, literals):
    primary = info['url']
    alternate = download_url(info['md5']).replace('://imtt2.dd.qq.com/', '://imtt.dd.qq.com/')
    urls = (primary,) if primary == alternate else (primary, alternate)
    for index, url in enumerate(urls):
        host = url.split('/')[2]
        log(f'Extracting APK from {host}')
        cache_dir = CACHE / 'dex' / info['md5'] / host
        feature_hits = {}
        try:
            hits = records_for(url, info['size'], STORE_URL, literals, feature_hits, cache_dir)
        except OSError as error:
            if index + 1 == len(urls):
                raise
            log(f'{host}: {error}; retrying extraction from alternate CDN')
        else:
            return hits, feature_hits


def build_record(version_name, roles, notes):
    """Turns marker hits into the record the runtime consumes."""
    record = {
        'schema': 2,
        'versionName': version_name,
        'source': 'generated',
        'verified': False,
        'createdAt': 0,
        'hooks': {},
    }
    for role, hits in roles.items():
        if not hits:
            notes.append('%s: no marker hit' % role)
            continue
        owners = {owner for owner, _, _ in hits}
        if len(owners) > 1:
            # A nested class can mention the same literal as its outer class. The outer
            # class owns the logic, so keep only owners that no other owner encloses.
            outer = {o for o in owners if not any(o != other and o.startswith(other + '$') for other in owners)}
            if len(outer) == 1:
                notes.append('%s: narrowed %d classes to %s' % (role, len(owners), outer.copy().pop().split('/')[-1]))
                owners = outer
            else:
                notes.append('%s: marker appears in %d classes (%s)' % (role, len(owners), ', '.join(sorted(owners))[:80]))
                continue
        owner = owners.pop()
        # Only methods declared by the chosen owner count; hits from a nested class that was
        # just ruled out must not contribute a method name.
        methods = sorted({method for hit_owner, method, _ in hits if hit_owner == owner})
        record['hooks'][role] = '%s#%s' % (owner, methods[0])
        if len(methods) > 1:
            notes.append('%s: %d methods mention the marker (%s), kept the first' % (role, len(methods), ','.join(methods)))
    return record


def add_player_queue(record, hits, notes):
    candidates = {queue for _, _, queue in hits if queue is not None}
    if len(candidates) != 1:
        notes.append('player.bottom: expected one complete event queue, found %d' % len(candidates))
        return
    enqueue, event_name, show_flag = candidates.pop()
    record['hooks'].update({
        'player.bottom.enqueue': enqueue,
        'player.bottom.type': event_name,
        'player.bottom.show': show_flag,
    })


def add_cast_roles(record, hits, notes):
    roles = {}
    for marker, role in CAST_MARKERS.items():
        candidates = {target for _, _, target in hits.get(marker, ()) if target}
        if len(candidates) != 1:
            notes.append(f'{role}: expected one matching method, found {len(candidates)}')
            return
        values = candidates.pop()
        roles[role] = values[0]
        if role == 'cast.event':
            roles['cast.song'] = values[1]
            roles['cast.song_id'] = values[2]
    if len({value.split('#')[0] for role, value in roles.items() if role != 'cast.song_id'}) != 1:
        notes.append('cast: playback methods did not resolve to the same playlist')
        return
    record['hooks'].update(roles)


def add_cast_resume_roles(record, hits, notes):
    roles = {}
    for marker, role in CAST_RESUME_MARKERS.items():
        candidates = {target[0] for _, _, target in hits.get(marker, ()) if target}
        if len(candidates) != 1:
            notes.append(f'{role}: expected one resume target, found {len(candidates)}')
            return
        roles[role] = candidates.pop()
    record['hooks'].update(roles)


def add_feature_roles(record, candidates, notes):
    for role in sorted(set(MARKER_SIGNATURES) | set(candidates)):
        targets = candidates.get(role, set())
        if len(targets) == 1:
            record['hooks'][role] = next(iter(targets))
        else:
            notes.append(f'{role}: expected one target, found {len(targets)}')
    drawer = ('more.red_dot_bind', 'more.red_dot_row', 'more.red_dot_view')
    if not all(role in record['hooks'] for role in drawer):
        for role in drawer:
            record['hooks'].pop(role, None)


def merge_same_apk(record, previous):
    identity = record.get('apk', {})
    if not identity.get('md5') or previous.get('apk') != identity:
        return
    if previous.get('versionName') != record.get('versionName'):
        return
    old_hooks = previous.get('hooks', {})
    groups = (
        ('more.red_dot_bind', 'more.red_dot_row', 'more.red_dot_view'),
        ('search.yuanbao', 'search.yuanbao_view'),
        ('search.ai_logo', 'search.ai_logo_view'),
        ('player.music_pet', 'player.music_pet_view'),
    )
    for group in groups:
        if all(old_hooks.get(role) for role in group) and not all(record['hooks'].get(role) for role in group):
            record['hooks'].update((role, old_hooks[role]) for role in group)
    grouped = {role for group in groups for role in group}
    for role, target in old_hooks.items():
        if role not in grouped:
            record['hooks'].setdefault(role, target)
    if previous.get('versionCode', 0) > 0:
        record['versionCode'] = previous['versionCode']


def complete_record(record):
    hooks = record.get('hooks', {})
    roles = ('player.bottom.enqueue', 'player.bottom.type', 'player.bottom.show',
             *CAST_MARKERS.values(), *CAST_RESUME_MARKERS.values(), 'cast.song', 'cast.song_id')
    return all(hooks.get(role) for role in roles)


def current_record(record, version, md5):
    return (complete_record(record) and record.get('extractionRevision') == EXTRACTION_REVISION
            and record.get('versionName') == version and bool(md5)
            and record.get('apk', {}).get('md5', '').upper() == md5.upper())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--version', help='read APK metadata for this version from hostdb')
    parser.add_argument('--only', choices=['version', 'markers'])
    args = parser.parse_args()

    info = recorded_build(args.version) if args.version else detect()
    if 'music_url' not in info:
        return process_build(info, args)
    with tempfile.TemporaryDirectory(prefix='umusic-host-apk-') as directory:
        apk_path = pathlib.Path(directory) / 'host.apk'
        if 'md5' not in info:
            download_music_apk(info, apk_path)
        return process_build(info, args, apk_path)


def process_build(info, args, apk_path=None):
    log('newest: %s  size=%d  md5=%s' % (info['version_name'], info['size'], info['md5']))
    if args.only == 'version':
        return 0

    previous = HOSTDB / (info['version_name'] + '.json')
    if previous.is_file() and not args.force:
        record = json.loads(previous.read_text())
        if current_record(record, info['version_name'], info['md5']):
            log('already recorded: ' + info['version_name'])
            return 0

    literals = [marker[1] for marker in MARKERS] + list(PLAYER_QUEUE_MARKERS) + list(CAST_MARKERS) + list(CAST_RESUME_MARKERS)
    if apk_path is None:
        hits, feature_hits = extract_from_cdn(info, literals)
    else:
        if not apk_path.is_file():
            download_music_apk(info, apk_path)
        hits, feature_hits = scan_local_apk(apk_path, literals)
    # The manifest in this build is not plain binary XML (the first element is a provider,
    # not <manifest>), so versionCode cannot be read reliably. Records are keyed by
    # versionName instead, which the store publishes directly.
    info['versionCode'] = None

    notes = []
    roles = {
        role: [hit for hit in hits.get(literal, [])
               if hit[0].replace('/', '.').startswith(prefix + '.')]
        for role, literal, prefix in MARKERS if role not in MARKER_SIGNATURES
    }
    record = build_record(info['version_name'], roles, notes)
    add_feature_roles(record, feature_hits, notes)
    add_player_queue(record, hits.get(PLAYER_QUEUE_MARKERS[0], []), notes)
    add_cast_roles(record, hits, notes)
    add_cast_resume_roles(record, hits, notes)
    record['version'] = info['version_name']
    record['apk'] = {'size': info['size'], 'md5': info['md5']}
    if 'music_url' in info:
        record['musicDownloadUrl'] = info['music_url']
    if previous.is_file():
        merge_same_apk(record, json.loads(previous.read_text()))
    record['extractionRevision'] = EXTRACTION_REVISION

    log('resolved roles:')
    for role, value in sorted(record['hooks'].items()):
        log('  %-16s %s' % (role, value))
    for note in notes:
        log('  note: %s' % note)

    if not record["hooks"]:
        raise ValueError("no hook points resolved; refusing to publish an empty record")
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / ('%s.json' % info['version_name'])
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
    log('written: %s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
