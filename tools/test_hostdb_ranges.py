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

print('PASS: rejects stale ranges, full responses and truncated bodies')
