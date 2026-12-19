#!/usr/bin/env python3
"""Build a static Xwayland using Dyne's Linux SDK."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = json.loads((ROOT / 'toolchain.json').read_text())
SOURCES = json.loads((ROOT / 'sources.json').read_text())


def run(*args, **kw):
    subprocess.run(args, check=True, **kw)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def acquire(name, url, sha256):
    cache = ROOT / 'cache'
    cache.mkdir(exist_ok=True)
    file = cache / (name + '.tar')
    if not file.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            run('aria2c', '--no-conf', '--no-netrc', '--follow-torrent=false',
                '--follow-metalink=false', '--file-allocation=none', '--summary-interval=0',
                '--max-tries=4', '--retry-wait=2', '--connect-timeout=20', '--timeout=60',
                '--checksum=sha-256=' + sha256, '--dir=' + tmp, '--out=archive', url)
            (Path(tmp) / 'archive').replace(file)
    if digest(file) != sha256:
        raise ValueError(f'checksum mismatch: {file}')
    return file


def extract(archive, dest, strip=1):
    dest.mkdir(parents=True)
    run('tar', '--no-same-owner', '-xf', archive, f'--strip-components={strip}', '-C', dest)


def build(target, work, version):
    t = TOOLS['targets'][target]
    triple = t['triple']
    if 'DYNE_MUSL_ROOT' in os.environ:
        root = Path(os.environ['DYNE_MUSL_ROOT']).resolve()
    else:
        name = 'dyne-gcc-musl-' + target
        archive = acquire(name, f"https://github.com/dyne/musl/releases/download/{TOOLS['release']}/{name}.tar.xz",
                          t['archive_sha256'])
        extract(archive, work / 'sdk', 0)
        root = work / 'sdk/dyne/gcc-musl'
    sdk = root.parent / triple
    compiler = root / 'bin' / (triple + '-gcc')
    if digest(compiler) != t['compiler_sha256']:
        raise ValueError('wrong Dyne compiler')
    for key in ('CC', 'CFLAGS', 'CPPFLAGS', 'LDFLAGS', 'CPATH', 'LIBRARY_PATH',
                'PKG_CONFIG_PATH', 'PKG_CONFIG_LIBDIR', 'PKG_CONFIG_SYSROOT_DIR'):
        os.environ.pop(key, None)
    cc = (['ccache'] if shutil.which('ccache') else []) + [str(compiler)]
    prefix = work / 'prefix'
    pc = [str(d) for d in (prefix / 'lib/pkgconfig', prefix / 'share/pkgconfig', sdk / 'lib/pkgconfig')]
    cross = work / 'musl.ini'
    cross.write_text(f"""[binaries]
c = {cc!r}
ar = '{root}/bin/{triple}-ar'
strip = '{root}/bin/{triple}-strip'
pkg-config = 'pkg-config'

[host_machine]
system = 'linux'
cpu_family = '{t["cpu"]}'
cpu = '{t["cpu"]}'
endian = 'little'

[properties]
needs_exe_wrapper = true
pkg_config_libdir = {pc!r}

[built-in options]
c_args = ['-I{prefix}/include', '-I{sdk}/include']
c_link_args = ['-static', '-L{sdk}/lib']
prefer_static = true
""")
    src = work / 'src'
    for name, info in SOURCES.items():
        archive = acquire(name, **info)
        extract(archive, src / name)

    def meson(name, *options):
        dest = work / name
        run('meson', 'setup', dest, src / name, '--prefix', prefix, '--libdir=lib',
            '--buildtype=release', '--wrap-mode=nofallback', '--default-library=static',
            '--cross-file', cross, *options)
        if name == 'core':
            run('ninja', '-C', dest, '-j8', '-k0', 'hw/xwayland/Xwayland')
        else:
            run('ninja', '-C', dest, '-j8', 'install')

    native = work / 'native'
    run('meson', 'setup', work / 'scanner', src / 'wayland', '--prefix', native, '--libdir=lib',
        '-Dlibraries=false', '-Dtests=false', '-Ddocumentation=false', '-Ddtd_validation=false')
    run('ninja', '-C', work / 'scanner', 'install')
    os.environ['PKG_CONFIG_PATH_FOR_BUILD'] = str(native / 'lib/pkgconfig')
    os.environ['PATH'] = str(native / 'bin') + os.pathsep + os.environ['PATH']
    meson('wayland', '-Dscanner=false', '-Dtests=false', '-Ddocumentation=false', '-Ddtd_validation=false')
    meson('wayland-protocols', '-Dtests=false')
    meson('xorgproto')
    meson('xau')
    cvt = src / 'libxcvt/lib/meson.build'
    cvt.write_text(cvt.read_text().replace('shared_library(', 'library('))
    meson('libxcvt')
    for name in ('libX11', 'libxkbfile'):
        shutil.copytree(src / name / 'include/X11', prefix / 'include/X11', dirs_exist_ok=True)
    shutil.copyfile(src / 'libX11/include/X11/XlibConf.h.in', prefix / 'include/X11/XlibConf.h')
    shutil.copyfile(ROOT / 'tools/font.build', src / 'libXfont/meson.build')
    meson('libXfont')
    core = src / 'core'
    prepare(core)
    meson('core', '-Dxorg=false', '-Dxvfb=false', '-Dxnest=false', '-Dxephyr=false',
          '-Dxfbdev=false', '-Dglamor=false', '-Dglx=false', '-Dxdmcp=false',
          '-Ddri1=false', '-Ddri2=false', '-Ddri3=false', '-Ddrm=false', '-Dudev=false',
          '-Dudev_kms=false', '-Dsystemd_notify=false', '-Dsystemd_logind=false',
          '-Dseatd_libseat=false', '-Ddocs=false', '-Ddevel-docs=false', '-Dtests=false',
          '-Dxwl_version=' + version, '-Dsha1=libcrypto',
          '-Ddefault_font_path=built-ins', '-Dxkb_dir=/usr/share/X11/xkb', '-Dxkb_bin_dir=/usr/bin')

    output = ROOT / 'build' / target
    output.mkdir(exist_ok=True)
    binary = work / 'core/hw/xwayland/Xwayland'
    run(root / 'bin' / (triple + '-strip'), binary)
    shutil.copy2(binary, output / 'Xwayland')
    notices = output / 'notices'
    shutil.copytree(ROOT / 'notices', notices, dirs_exist_ok=True)
    headers = set()
    for path in (ROOT / 'hw/xwayland').glob('*.[ch]'):
        text = path.read_text()
        if text.startswith('/*'):
            headers.add(text.split('*/', 1)[0] + '*/')
    (notices / 'backend.txt').write_text('\n\n'.join(sorted(headers)) + '\n')
    for name in SOURCES:
        for path in (src / name).glob('COPYING*'):
            shutil.copyfile(path, notices / (name + '-' + path.name))
    for name in ('libffi/LICENSE', 'pixman/COPYING'):
        shutil.copyfile(sdk / 'share/licenses' / name, notices / name.replace('/', '-'))
    for header in (src / 'libxkbfile/include/X11/extensions').glob('*.h'):
        shutil.copyfile(header, notices / header.name)


def prepare(core):
    for name in ('core.patch', 'keyboard.patch'):
        run('patch', '-p1', '--fuzz=0', '--batch', '-i', ROOT / 'patches' / name, cwd=core)
    shutil.copytree(ROOT / 'hw/xwayland', core / 'hw/xwayland')
    data = (ROOT / 'tools/us.xkm').read_bytes()
    header = core / 'Xext/xkeyboard/us-keymap.h'
    header.write_text('static unsigned char xwl_us_keymap[] = {\n' +
                      ',\n'.join(','.join(map(str, data[i:i+24]))
                                  for i in range(0, len(data), 24)) + '\n};\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=TOOLS['targets'])
    args = parser.parse_args()
    version = (ROOT / 'VERSION').read_text().strip()
    if not re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}', version):
        parser.error('VERSION must contain MAJOR.MINOR.PATCH')
    (ROOT / 'build').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix=args.target + '-') as work:
        build(args.target, Path(work), version)
