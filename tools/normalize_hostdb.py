#!/usr/bin/env python3
"""Renames generated records to hostdb/<versionCode>.json and drops duplicates.

The fetch step names its output after the version string because that is what the store
publishes, but the runtime looks records up by versionCode and the repository keeps one file
per build. The versionCode is read from the APK's own manifest, which the fetch step saved
alongside the record.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOSTDB = ROOT / 'hostdb'


def main():
    HOSTDB.mkdir(exist_ok=True)
    changed = 0
    for path in sorted(HOSTDB.glob('*.json')):
        try:
            record = json.loads(path.read_text())
        except json.JSONDecodeError:
            print('skip unreadable %s' % path.name)
            continue
        code = record.get('versionCode') or record.get('apk', {}).get('versionCode')
        if not code:
            continue                      # already named by the module or lacks the field
        target = HOSTDB / ('%s.json' % code)
        if target != path and target.is_file():
            path.unlink()
            print('removed duplicate %s (kept %s)' % (path.name, target.name))
            continue
        if target != path:
            path.rename(target)
            print('renamed %s -> %s' % (path.name, target.name))
            changed += 1
    print('normalised %d file(s)' % changed)
    return 0


if __name__ == '__main__':
    sys.exit(main())
