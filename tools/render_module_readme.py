#!/usr/bin/env python3
"""Renders the module-repository README from the source README.

The two distribution repositories only need what a user reads before installing: the
version, where the entry lives, which host builds were actually verified, and the
privacy/protocol statements. Everything about building, CI and release procedure stays in
the source repository, where it is useful.

Keeping one source means a release cannot ship three different READMEs. It has happened
twice: 1.7 updated the source and the personal repository but left the official one at
1.3, and 1.5 left the personal one at 1.6.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]

SUMMARY = 'QQ音乐净化：广告整理、本地会员与音效、自动签到与领奖、元宝开关。'

# Sections a distribution README keeps, in the order they appear in the source.
KEEP = ('宿主适配与验证', '安装与使用', '隐私与源码范围', '开源协议与致谢')


def section(text, title):
    """The body of one '## title' section, without its heading."""
    pattern = r'^## %s\s*$(.*?)(?=^## |\Z)' % re.escape(title)
    found = re.search(pattern, text, re.S | re.M)
    return found.group(1).strip() if found else ''


def render():
    source = (ROOT / 'README.md').read_text()
    lines = source.split('\n')
    # The first paragraph after the title carries the version and what changed.
    intro = ''
    for line in lines[1:]:
        if line.startswith('## '):
            break
        stripped = line.strip()
        if stripped and not stripped.startswith(('**AI', '[![')):
            intro = stripped
            break

    out = [
        '# U 音', '',
        '[![Latest release](https://img.shields.io/github/v/release/TanCan1998/io.github.tancan1998.umusic?style=flat-square&logo=github)](https://github.com/TanCan1998/io.github.tancan1998.umusic/releases/latest)',
        '[![GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue?style=flat-square)](LICENSE)',
        '', intro, '',
    ]
    out.append('QQ 音乐净化模块，使用现代 libxposed API 102。'
               '入口为「我的」→ 右上角更多 →「U 音设置」。')
    out.append('')
    out.append('源码与构建说明见 [U 音源码仓库](https://github.com/TanCan1998/umusic)。')
    out.append('')
    for title in KEEP:
        body = section(source, title)
        if body:
            out.append('## ' + title)
            out.append('')
            out.append(body)
            out.append('')
    return '\n'.join(out).rstrip() + '\n'


def main():
    text = render()
    (ROOT / 'tools' / 'module-README.md').write_text(text)
    (ROOT / 'tools' / 'module-SUMMARY.txt').write_text(SUMMARY + '\n')
    print('rendered %d chars' % len(text))
    print('summary %d chars' % len(SUMMARY))


if __name__ == '__main__':
    main()
