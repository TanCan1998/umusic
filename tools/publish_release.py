#!/usr/bin/env python3
"""Publishes the tested CI artifact and mirrors it to the distribution repositories.

Three repositories take part:

* the source repository publishes the tag and carries the code;
* the official listing (Xposed-Modules-Repo) is what LSPosed and Vector read, so it must
  carry the release and the same bytes;
* the personal repository is a mirror that keeps working if the listing is ever removed.

The APK is uploaded to all three from the same CI artifact, so the bytes are identical by
construction. Documentation is rendered once from the source README and pushed to both
distribution repositories, which used to drift: 1.5 left one at 1.6 and 1.7 left the other
at 1.3.
"""
import base64
import json
import os
import pathlib
import subprocess
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'release.json').read_text())
REPO = os.environ['GITHUB_REPOSITORY']
TAG = os.environ['GITHUB_REF_NAME']
API = 'https://api.github.com'


def token(name):
    value = os.environ.get(name)
    if not value:
        raise SystemExit('%s is required before a public release' % name)
    return value


def gh(args, token_value=None):
    env = dict(os.environ)
    if token_value:
        env['GH_TOKEN'] = token_value
    subprocess.run(['gh'] + args, env=env, check=True)


def api(path, data=None, method='GET', token_value=None):
    body = json.dumps(data).encode() if data is not None else None
    headers = {'Authorization': 'Bearer ' + token_value,
               'Accept': 'application/vnd.github+json'}
    if body:
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(API + path, data=body, method=method, headers=headers)
    try:
        return json.load(urllib.request.urlopen(request))
    except urllib.error.HTTPError as error:
        detail = error.read().decode('utf-8', 'replace')[:300]
        raise SystemExit('%s %s -> %s %s' % (method, path, error.code, detail))


def sync_documentation(repo, token_value):
    """Pushes the rendered README and SUMMARY to one distribution repository."""
    readme = (ROOT / 'tools' / 'module-README.md').read_bytes()
    summary = (ROOT / 'tools' / 'module-SUMMARY.txt').read_bytes()
    for name, content in (('README.md', readme), ('SUMMARY', summary)):
        path = '/repos/%s/contents/%s' % (repo, name)
        try:
            current = api(path, token_value=token_value)
            sha = current['sha']
        except SystemExit:
            sha = None                      # first push: the file does not exist yet
        payload = {
            'message': 'Describe the %s release' % CONFIG['version_name'],
            'content': base64.b64encode(content).decode(),
        }
        if sha:
            payload['sha'] = sha
        api(path, payload, 'PUT', token_value)
        print('%s: %s synced' % (repo, name))


def main():
    official = 'Xposed-Modules-Repo/%s' % CONFIG['package']
    personal = CONFIG['module_repository']
    module_tag = '%s-%s' % (CONFIG['version_code'], CONFIG['version_name'])

    assets = [str(p) for p in (ROOT / 'dist').iterdir() if p.is_file()]
    notes = ROOT / 'RELEASE_NOTES.md'

    # The source repository publishes the tag itself, using the workflow's own token.
    gh(['release', 'create', TAG, '--repo', REPO, '--verify-tag',
        '--title', CONFIG['title'] + ' ' + TAG, '--notes-file', str(notes)] + assets)

    # The two distribution repositories need a token that can write to the organisation,
    # which the workflow token cannot. Both get the same module tag and the same bytes.
    for repo in (official, personal):
        gh(['release', 'create', module_tag, '--repo', repo, '--title', CONFIG['version_name'],
            '--notes-file', str(notes)] + assets, token('MODULE_REPO_TOKEN'))
        sync_documentation(repo, token('MODULE_REPO_TOKEN'))

    print('Published %s to %s, %s and %s from identical CI artifacts'
          % (module_tag, REPO, official, personal))


if __name__ == '__main__':
    main()
