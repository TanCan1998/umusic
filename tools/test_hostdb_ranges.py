#!/usr/bin/env python3
"""Regression coverage for CDN responses to APK byte-range requests."""
from unittest.mock import patch

import fetch_host

URL = 'https://cdn.example/host.apk?source=store'
REFERER = 'https://store.example/'
BODY = b'PK\x03\x04'


def read_range():
    return fetch_host.byte_range(URL, 25, 28, REFERER)


with (patch.object(fetch_host, '_cookies', return_value=None),
      patch.object(fetch_host.time, 'sleep'),
      patch.object(fetch_host, '_curl', side_effect=[
          (BODY, 206, b'bytes 50-53/100'),
          (BODY, 200, b''),
          (BODY, 206, b'bytes 25-28/100'),
      ]) as request):
    assert read_range() == BODY
    assert [call.args[0] for call in request.call_args_list] == [
        f'{URL}&hostdb_range=25-28',
        f'{URL}&hostdb_range=25-28&hostdb_retry=1',
        f'{URL}&hostdb_range=25-28&hostdb_retry=2',
    ]
    assert all('Range: bytes=25-28' in call.args[1] for call in request.call_args_list)

with (patch.object(fetch_host, '_cookies', return_value=None),
      patch.object(fetch_host.time, 'sleep'),
      patch.object(fetch_host, '_curl', return_value=(BODY[:2], 206, b'bytes 25-28/100'))):
    try:
        read_range()
    except OSError as error:
        assert 'range 25-28: HTTP 206' in str(error) and '2 bytes' in str(error)
    else:
        raise AssertionError('accepted a truncated response')

with (patch.object(fetch_host, '_cookies', return_value=None),
      patch.object(fetch_host, '_curl', return_value=(b'unavailable', 567, b'')) as request):
    try:
        read_range()
    except fetch_host.ApkReadError as error:
        assert 'HTTP 567' in str(error)
    else:
        raise AssertionError('accepted HTTP 567')
    request.assert_called_once()

md5 = '11071471FD039049E233EC25F126B4D4'
info = {'url': fetch_host.download_url(md5), 'size': 213115764, 'md5': md5}


def scan(url, size, referer, literals, feature_hits, cache_dir):
    if 'imtt2.dd.qq.com' in url:
        feature_hits['partial'] = []
        raise fetch_host.ApkReadError('HTTP 567')
    assert 'imtt.dd.qq.com' in url
    assert not feature_hits
    return {'complete': []}


with patch.object(fetch_host, 'records_for', side_effect=scan) as extract:
    assert fetch_host.extract_from_cdn(info, []) == ({'complete': []}, {})
    assert extract.call_count == 2
    assert extract.call_args_list[0].args[-1] != extract.call_args_list[1].args[-1]

print('PASS: validates ranges, switches CDN on HTTP 567 and discards partial results')
