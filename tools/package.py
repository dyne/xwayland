#!/usr/bin/env python3
"""Package the verified executable unchanged, both raw and with its notices."""
import argparse
import shutil
import tarfile

from build import ROOT, TOOLS, digest


def package(target):
    version = (ROOT / 'VERSION').read_text().strip()
    name = f'xwayland-v{version}-linux-{target}'
    build = ROOT / 'build' / target
    dist = ROOT / 'dist'
    dist.mkdir(exist_ok=True)
    raw = dist / name
    archive = dist / (name + '.tar.gz')
    shutil.copy2(build / 'Xwayland', raw)
    with tarfile.open(archive, 'w:gz') as tar:
        tar.add(raw, name + '/Xwayland')
        tar.add(build / 'notices', name + '/notices')
        for path in ('README.md', 'LICENSE', 'COPYING', 'VERSION', 'sources.json', 'toolchain.json'):
            tar.add(ROOT / path, name + '/' + path)
    (dist / ('SHA256SUMS.' + target)).write_text(
        ''.join(f'{digest(path)}  {path.name}\n' for path in (raw, archive)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=TOOLS['targets'])
    package(parser.parse_args().target)
