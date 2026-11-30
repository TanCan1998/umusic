"""Solves the store CDN's bot challenge and returns the cookies it wants.

The CDN answers a bare request with a short page of obfuscated JavaScript that computes two
cookies and then reloads. Running that script in a JavaScript engine yields the exact values,
so the caller can present them on the next request. Nothing needs a real browser: the script
only uses string arithmetic and `document.cookie`.

Keeping this in its own module makes the rest of the fetch code read like ordinary range
downloading.
"""
import json
import pathlib
import re
import subprocess
import tempfile

CHALLENGE_HINT = b'<script>'


def looks_like_challenge(body):
    """True when the response is the bot page rather than the file that was asked for."""
    head = body[:64]
    return head.lstrip()[:8].lower().startswith(CHALLENGE_HINT[:8]) or b'_0x' in head


def solve(body):
    """Runs the challenge script and returns the cookies it produced."""
    text = body.decode('utf-8', 'replace')
    match = re.search(r'<script>([\s\S]*?)</script>', text)
    if not match:
        return None

    script = match.group(1)
    runner = '''
const fs=require('fs');
const js=fs.readFileSync(process.argv[2],'utf8');
const cookies=[];
global.document={set cookie(v){cookies.push(v);},get cookie(){return cookies.join('; ');}};
global.location={reload(){}};
global.setTimeout=function(){};
global.window=global;
try{eval(js);}catch(e){console.error('EVAL '+e.message);}
process.stdout.write(JSON.stringify(cookies));
'''
    with tempfile.TemporaryDirectory() as tmp:
        js_path = pathlib.Path(tmp) / 'challenge.js'
        run_path = pathlib.Path(tmp) / 'run.js'
        js_path.write_text(script)
        run_path.write_text(runner)
        result = subprocess.run(['node', str(run_path), str(js_path)],
                                capture_output=True, text=True, timeout=30)
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        raw = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None

    pairs = []
    for entry in raw:
        for part in entry.split(';'):
            part = part.strip()
            if '=' in part and not part.startswith('path='):
                name, _, value = part.partition('=')
                if name and value and name not in ('path', 'expires', 'domain'):
                    pairs.append((name.strip(), value.strip()))
    return pairs or None


def cookie_header(pairs):
    return '; '.join('%s=%s' % (name, value) for name, value in pairs)
