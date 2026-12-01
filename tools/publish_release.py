#!/usr/bin/env python3
"""Publishes the CI artifact to all three repositories, or re-syncs an existing release.

Three repositories take part, and they do not share a tag convention:

* the source repository carries the code and uses ``v<version>`` (``v1.8``);
* the official listing (Xposed-Modules-Repo) is what LSPosed and Vector read, and uses
  ``<versionCode>-<versionName>`` (``19-1.8``), the convention that repository expects;
* the personal repository is a mirror that keeps working if the listing is ever removed,
  and uses the same tag as the listing.

Both module tags are derived from ``release.json``, never from the ref that triggered the
run, so a mistyped source tag cannot produce a module release with the wrong number.

Every step reconciles instead of creating: a repository whose release is missing gets one,
an existing release is brought up to date, and an asset is only uploaded when it is absent
or its size differs. Running the job again after a partial failure repairs the state.

``--sync`` does not build anything. It reads the assets of the source release that already
exists and mirrors those exact bytes, which is what a manual run should do: rebuilding on
a branch would publish something that no tag describes.
"""
import base64
import json
import os
import pathlib
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'release.json').read_text())
API = 'https://api.github.com'
UPLOADS = 'https://uploads.github.com'


def require(name):
    value = os.environ.get(name)
    if not value:
        raise SystemExit('%s is required before a public release' % name)
    return value


class Repo:
    def __init__(self, slug, token):
        self.slug = slug
        self.token = token

    def call(self, path, data=None, method='GET', absolute=None, raw=False):
        url = (absolute or API) + ('' if absolute else '/repos/' + self.slug) + path
        if isinstance(data, bytes):
            body = data
        elif data is None:
            body = None
        else:
            body = json.dumps(data).encode()
        headers = {'Authorization': 'Bearer ' + self.token,
                   'Accept': 'application/vnd.github+json'}
        if body is not None:
            headers['Content-Type'] = 'application/octet-stream' if raw else 'application/json'
        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request) as response:
                payload = response.read()
                return json.loads(payload) if payload else {}
        except urllib.error.HTTPError as error:
            detail = error.read().decode('utf-8', 'replace')[:300]
            raise SystemExit('%s %s -> %s %s' % (method, url, error.code, detail))

    def download(self, url, destination):
        request = urllib.request.Request(
            url, headers={'Authorization': 'Bearer ' + self.token,
                          'Accept': 'application/octet-stream'})
        with urllib.request.urlopen(request) as response:
            destination.write_bytes(response.read())
        return destination

    def release(self, tag):
        try:
            return self.call('/releases/tags/' + tag)
        except SystemExit:
            return None

    def create_release(self, tag, title, notes):
        # Creating a release also creates the tag at the default branch when it is absent,
        # which is all a distribution repository needs: its tag marks a documentation
        # snapshot, and the artifact is what users actually install.
        return self.call('/releases', {
            'tag_name': tag,
            'name': title,
            'body': notes,
            'draft': False,
            'prerelease': False,
            'make_latest': 'true',
        }, 'POST')

    def update_release(self, release, title, notes):
        if release.get('name') == title and release.get('body') == notes:
            return release
        return self.call('/releases/%d' % release['id'], {'name': title, 'body': notes}, 'PATCH')

    def upload(self, release, path):
        name = path.name
        for asset in release.get('assets', []):
            if asset['name'] != name:
                continue
            if asset['size'] == path.stat().st_size:
                return 'present'
            self.call('/releases/assets/%d' % asset['id'], method='DELETE')
        self.call('/releases/%d/assets?name=%s' % (release['id'], name),
                  path.read_bytes(), 'POST', absolute=UPLOADS, raw=True)
        return 'uploaded'

    def sync_documents(self):
        """Pushes the rendered README and SUMMARY to one distribution repository."""
        readme = (ROOT / 'tools' / 'module-README.md').read_bytes()
        summary = (ROOT / 'tools' / 'module-SUMMARY.txt').read_bytes()
        for name, content in (('README.md', readme), ('SUMMARY', summary)):
            try:
                sha = self.call('/contents/' + name)['sha']
            except SystemExit:
                sha = None
            payload = {
                'message': 'Describe the %s release' % CONFIG['version_name'],
                'content': base64.b64encode(content).decode(),
            }
            if sha:
                payload['sha'] = sha
            self.call('/contents/' + name, payload, 'PUT')
            print('  %s: %s synced' % (self.slug, name))


def publish(repo, tag, title, notes, assets, require_tag):
    if require_tag and repo.release(tag) is None:
        raise SystemExit('%s: tag %s has no release to publish from' % (repo.slug, tag))
    release = repo.release(tag)
    if release is None:
        release = repo.create_release(tag, title, notes)
        print('  %s: release %s created' % (repo.slug, tag))
    else:
        release = repo.update_release(release, title, notes)
        print('  %s: release %s reconciled' % (repo.slug, tag))
    for path in assets:
        print('  %s: %s %s' % (repo.slug, path.name, repo.upload(release, path)))
    return release


def source_assets(repo, tag, folder):
    """Downloads the assets of an existing source release, so a sync copies real bytes."""
    release = repo.release(tag)
    if release is None:
        raise SystemExit('%s has no release for %s: publish it first' % (repo.slug, tag))
    paths = []
    for asset in release.get('assets', []):
        destination = folder / asset['name']
        repo.download(asset['url'], destination)
        paths.append(destination)
        print('  downloaded %s (%d bytes)' % (asset['name'], destination.stat().st_size))
    return paths


def main():
    sync_only = '--sync' in sys.argv or os.environ.get('SYNC_ONLY') == '1'
    source = require('GITHUB_REPOSITORY')
    source_token = require('GITHUB_TOKEN')
    module_token = require('MODULE_REPO_TOKEN')

    # The source tag is what the caller named; the module tags come from release.json and
    # must agree with it, or a mistyped tag would publish a mislabelled module release.
    tag = os.environ.get('GITHUB_REF_NAME', '')
    expected = 'v' + CONFIG['version_name']
    if not tag.startswith('v'):
        tag = expected
    if tag != expected:
        raise SystemExit('tag %s does not match release.json (%s)' % (tag, expected))

    module_tag = '%s-%s' % (CONFIG['version_code'], CONFIG['version_name'])
    title = CONFIG['title'] + ' ' + tag
    module_title = CONFIG['version_name']
    notes = (ROOT / 'RELEASE_NOTES.md').read_text()

    source_repo = Repo(source, source_token)
    module_repos = [Repo('Xposed-Modules-Repo/%s' % CONFIG['package'], module_token),
                    Repo(CONFIG['module_repository'], module_token)]

    if sync_only:
        print('sync %s -> %s' % (tag, module_tag))
        with tempfile.TemporaryDirectory() as folder:
            assets = source_assets(source_repo, tag, pathlib.Path(folder))
            if not assets:
                raise SystemExit('%s release %s carries no assets' % (source, tag))
            for repo in module_repos:
                print('distribution %s (%s)' % (repo.slug, module_tag))
                publish(repo, module_tag, module_title, notes, assets, require_tag=False)
                repo.sync_documents()
    else:
        assets = sorted(p for p in (ROOT / 'dist').iterdir() if p.is_file())
        if not assets:
            raise SystemExit('dist/ is empty: nothing to publish')
        print('publish %s (%s)' % (source, tag))
        publish(source_repo, tag, title, notes, assets, require_tag=False)
        for repo in module_repos:
            print('distribution %s (%s)' % (repo.slug, module_tag))
            publish(repo, module_tag, module_title, notes, assets, require_tag=False)
            repo.sync_documents()

    print('%s is now published to all three repositories' % CONFIG['version_name'])


if __name__ == '__main__':
    main()
