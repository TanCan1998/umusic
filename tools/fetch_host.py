#!/usr/bin/env python3
"""Fetch the newest QQ Music build and extract the hook points this module needs.

The store page carries the version, the download URL, its md5 and the exact size, so
nothing has to be guessed. The APK is ~190 MB, but only the dex files matter and they can
be pulled with byte ranges: the zip central directory lists every entry with its offset, so
each dex is a handful of small requests instead of a full download.

Output is one record per host build under hostdb/<versionCode>.json, in the shape the module
already reads at runtime.

Usage:
    python3 tools/fetch_host.py            # detect, skip if known, else extract
    python3 tools/fetch_host.py --force    # re-extract even when the record exists
    python3 tools/fetch_host.py --only version   # print the detected version and exit
"""
import argparse
import concurrent.futures
import json
import os
import pathlib
import re
import struct
import sys
import urllib.error
import urllib.request
import zlib
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cdn_challenge

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOSTDB = ROOT / 'hostdb'
CACHE = pathlib.Path(os.environ.get('UMUSIC_CACHE', '/tmp/umusic-qqmusic'))

PACKAGE = 'com.tencent.qqmusic'
STORE_URL = 'https://sj.qq.com/appdetail/%s' % PACKAGE
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

# (role, literal that only that method uses, package prefix used to disambiguate)
#
# Every literal below was confirmed against a real build; a method that mentions it is the
# one the module has to reach. Roles are the names the runtime already looks up.
MARKERS = [
    ('splash.gate', 'SplashEnableHelper', 'com.tencent.qqmusic.business.ad.splash'),
    ('search.hot_ad', 'KEY_CLOSE_SEARCH_HOT_WORD_PAGE_ADVERT_ID', 'com.tencent.qqmusic.fragment.search'),
    ('search.yuanbao', 'initAiAssistant', 'com.tencent.qqmusic.fragment.search'),
    ('search.ai_logo', 'showAiAssistantPag needAnim ', 'com.tencent.qqmusic.fragment.search'),
    ('vip.remind', 'openVipRemindDialog', 'com.tencent.qqmusic.dialog.vipremind'),
]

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


def http(url, headers=None, data=None, timeout=60, retries=3):
    req = urllib.request.Request(url, data=data)
    req.add_header('User-Agent', UA)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    last = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read(), dict(resp.headers)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
            last = err
            if attempt == retries - 1:
                raise
    raise last


_COOKIES = {'value': None}


def _curl(url, headers):
    import subprocess
    cmd = ['curl', '-sS', '--max-time', '120', '--retry', '2', '--retry-delay', '2', '-L']
    for header in headers:
        cmd += ['-H', header]
    cmd.append(url)
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise OSError('curl failed: %s' % result.stderr.decode()[:120])
    return result.stdout


def _cookies(fresh=False):
    """The bot-challenge cookies, solved once and reused for the rest of the run."""
    if _COOKIES['value'] is not None and not fresh:
        return _COOKIES['value']
    # The challenge comes from the CDN host, not the store page, so ask the file itself for
    # one; a one-byte range is enough to trigger it and costs nothing when it is not needed.
    url = _COOKIES.get('url') or STORE_URL
    body = _curl(url, ['User-Agent: %s' % UA, 'Accept: */*', 'Range: bytes=0-0'])
    if not cdn_challenge.looks_like_challenge(body):
        _COOKIES['value'] = None
        return None
    pairs = cdn_challenge.solve(body)
    _COOKIES['value'] = pairs
    return pairs


def byte_range(url, start, end, referer):
    """Reads an inclusive byte range, solving the CDN challenge when it appears.

    The CDN answers bare requests with a short script that computes two cookies. Solving it
    takes one Node run and the cookies then last for the rest of the download, so a range read
    normally costs a single request.
    """
    _COOKIES['url'] = url
    headers_range = 'Range: bytes=%d-%d' % (start, end)
    base = ['Referer: %s' % referer, 'User-Agent: %s' % UA, 'Accept: */*', headers_range]

    for attempt in range(3):
        pairs = _cookies(fresh=attempt > 0)
        headers = list(base)
        if pairs:
            headers.append('Cookie: %s' % cdn_challenge.cookie_header(pairs))
        body = _curl(url, headers)
        if not cdn_challenge.looks_like_challenge(body) and body:
            return body
        wait = 3 * (2 ** attempt)
        log('cdn challenge on attempt %d, waiting %ds' % (attempt + 1, wait))
        time.sleep(wait)
    raise OSError('range request kept returning the challenge: %s' % url)


# --------------------------------------------------------------------------- store


def detect():
    """Reads the newest build from the store page: version, download URL, md5, size."""
    html, _ = http(STORE_URL, {
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    })
    text = html.decode('utf-8', 'replace')
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', text, re.S)
    if not match:
        raise SystemExit('store page no longer embeds __NEXT_DATA__')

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
    if not found:
        raise SystemExit('no QQ Music entry on the store page')
    entry = found[0]
    md5 = (entry.get('md_5') or '').upper()
    size = int(entry.get('apk_size') or 0)
    url = entry.get('download_url') or ''
    # The store sometimes leaves download_url empty while still publishing the md5. The CDN
    # address is the file's md5, and any sj.y segment resolves to the same object, so the
    # direct link can be rebuilt instead of giving up on those responses.
    if not url and md5:
        url = 'https://imtt2.dd.qq.com/sjy.00009/sjy.00004/16891/apk/%s.apk' % md5
    url = url.replace('http://imtt2.dd.qq.com', 'https://imtt2.dd.qq.com')
    return {'version_name': entry['version_name'], 'url': url, 'md5': md5, 'size': size}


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
        except OSError:
            tail = b''
        if tail.rfind(b'PK\x05\x06') >= 0:
            break
        log('retry central directory tail (%d)' % (attempt + 1))
    eocd = tail.rfind(b'PK\x05\x06')
    if eocd < 0:
        raise SystemExit('end of central directory not found')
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


def read_dex(url, entry, referer):
    """Pulls one dex, reusing a cached copy when the same build was fetched before.

    A full run moves ~87 MB over a rate-limited link, so the cache matters while iterating
    on the analysis itself.
    """
    name, lho, csize, usize, method = entry
    cache = CACHE / 'dex' / name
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
            elif opcode in (0x03, 0x06, 0x09, 0x14, 0x17, 0x1b, 0x24, 0x25, 0x26, 0x2a, 0x2b, 0x2c, 0xfc, 0xfd) or 0x6e <= opcode <= 0x78:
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

    def scan(self, wanted):
        """Every (literal, owner, method) whose code mentions one of the wanted literals."""
        if not wanted:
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
            for count in (direct_methods, virtual_methods):
                method_index = 0
                for _ in range(count):
                    diff, p = uleb(self.d, p)
                    access, p = uleb(self.d, p)
                    code_off, p = uleb(self.d, p)
                    method_index += diff
                    if code_off == 0:
                        continue
                    literal = self.mentions(code_off, by_index)
                    if literal:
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
                        hits.append((literal, owner, name, queue))
        return hits

    def mentions(self, code_off, by_index):
        data = self.d
        insns_size = struct.unpack_from('<I', data, code_off + 12)[0]
        p = code_off + 16
        end = p + insns_size * 2
        while p + 1 < end:
            unit = struct.unpack_from('<H', data, p)[0]
            op = unit & 0xff
            if op == 0x1a:                      # const-string
                ref = struct.unpack_from('<H', data, p + 2)[0]
                if ref in by_index:
                    return by_index[ref]
                p += 4
            elif op == 0x1b:                    # const-string/jumbo
                ref = struct.unpack_from('<I', data, p + 2)[0]
                if ref in by_index:
                    return by_index[ref]
                p += 6
            elif op == 0x14:                    # const-wide
                p += 10
            elif op in (0x13, 0x15):            # const / const-wide/16
                p += 4
            elif op in (0x16, 0x17):            # const-wide/32, const-string-like wide
                p += 6
            else:
                p += 2
        return None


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


def records_for(apk_url, apk_size, referer, literals):
    """Downloads every dex in parallel and collects the marker hits."""
    cd = central_directory(apk_url, apk_size, referer)
    entries = dex_entries(cd)
    log('dex entries: %d' % len(entries))

    results = {}
    failures = []

    def worker(entry):
        try:
            name, data = read_dex(apk_url, entry, referer)
            return name, data, None
        except Exception as err:                # keep going: one bad dex must not stop us
            return entry[0], None, err

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for name, data, err in pool.map(worker, entries):
            if err:
                failures.append('%s: %s' % (name, err))
                continue
            dex = Dex(data)
            wanted = dex.wanted_strings(set(literals))
            for literal, owner, method, queue in dex.scan(wanted):
                results.setdefault(literal, []).append((owner, method, queue))

    for message in failures:
        log('warning: %s' % message)
    if not entries or failures:
        raise ValueError(f"incomplete DEX scan: {len(failures)} failures in {len(entries)} entries")
    return results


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


def complete_record(record):
    hooks = record.get('hooks', {})
    roles = ('player.bottom.enqueue', 'player.bottom.type', 'player.bottom.show',
             *CAST_MARKERS.values(), *CAST_RESUME_MARKERS.values(), 'cast.song', 'cast.song_id')
    return all(hooks.get(role) for role in roles)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--only', choices=['version', 'markers'])
    args = parser.parse_args()

    info = detect()
    log('newest: %s  size=%d  md5=%s' % (info['version_name'], info['size'], info['md5']))
    if args.only == 'version':
        return 0

    existing = sorted(p.stem for p in HOSTDB.glob('*.json')) if HOSTDB.is_dir() else []
    known_names = set()
    for path in HOSTDB.glob('*.json') if HOSTDB.is_dir() else []:
        try:
            record = json.loads(path.read_text())
            if complete_record(record):
                known_names.add(record.get('versionName'))
        except Exception:
            pass
    if info['version_name'] in known_names and not args.force:
        log('already recorded: %s (hostdb %s)' % (info['version_name'], ','.join(existing)))
        return 0

    literals = [marker[1] for marker in MARKERS] + list(PLAYER_QUEUE_MARKERS) + list(CAST_MARKERS) + list(CAST_RESUME_MARKERS)
    hits = records_for(info['url'], info['size'], STORE_URL, literals)
    # The manifest in this build is not plain binary XML (the first element is a provider,
    # not <manifest>), so versionCode cannot be read reliably. Records are keyed by
    # versionName instead, which the store publishes directly.
    info['versionCode'] = None

    notes = []
    roles = {role: hits.get(literal, []) for role, literal, _ in MARKERS}
    record = build_record(info['version_name'], roles, notes)
    add_player_queue(record, hits.get(PLAYER_QUEUE_MARKERS[0], []), notes)
    add_cast_roles(record, hits, notes)
    add_cast_resume_roles(record, hits, notes)
    record['version'] = info['version_name']
    record['apk'] = {'size': info['size'], 'md5': info['md5']}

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
