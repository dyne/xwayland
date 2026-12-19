#!/usr/bin/env python3
"""Exercise the actual release binary, including on emulated architectures."""
import argparse
import os
from pathlib import Path
import shutil
import resource
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from build import TOOLS, acquire

HOST = ('https://github.com/dyne/ssh-wayremote/releases/download/v0.5.0/'
        'ssh-wayremote-host-v0.5.0-linux-x86_64')
HOST_SHA256 = '02f2426ea46a94189399ae2186fce06a7e2cb4be0e070e9a33c64f04bc372bc3'
QEMU = {'arm_hf': 'qemu-arm', 'arm_64': 'qemu-aarch64', 'riscv_64': 'qemu-riscv64'}


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(binary, emulator):
    elf = subprocess.check_output(['readelf', '-l', '-d', binary], text=True)
    check('INTERP' not in elf and '(NEEDED)' not in elf, 'dynamic ELF')
    version = (ROOT / 'VERSION').read_text().strip()
    result = subprocess.run([*emulator, binary, '-version'], capture_output=True,
                            timeout=10, text=True, check=True)
    check(f'Dyne Xwayland {version} (XLibre ' in result.stderr, result.stderr)
    bad = subprocess.run([*emulator, binary, '-listenfd'], capture_output=True, timeout=10)
    check(bad.returncode > 0 and b'listenfd' in bad.stderr, 'missing descriptor accepted')
    for flag, value in (('-wm', 'abc'), ('-listenfd', '0x1'), ('-initfd', '-1'),
                        ('-wm', '99999999999999999999999'), ('-listenfd', '99999')):
        bad = subprocess.run([*emulator, binary, flag, value, '-version'],
                             capture_output=True, timeout=10)
        check(bad.returncode != 0 and b'Invalid descriptor' in bad.stderr,
              f'accepted {flag} {value}')
    print('PASS static ELF, version and argument validation', flush=True)


def session(binary, emulator, root, bare):
    host = root / 'host'
    shutil.copyfile(acquire('host', HOST, HOST_SHA256), host)
    host.chmod(0o755)
    launcher = root / 'Xwayland'
    launcher.write_text('#!/bin/sh\nexec ' + ' '.join(emulator + ['/server']) + ' -verbose 3 "$@"\n')
    launcher.chmod(0o755)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', ROOT / 'tests/client.c',
                    '-lX11', '-o', root / 'client'], check=True)
    fifo = root / 'control'
    os.mkfifo(fifo, 0o600)
    (root / 'frames').mkdir()
    log = root / 'host.log'
    cmd = ['bwrap', '--unshare-all', '--die-with-parent', '--new-session',
           '--ro-bind', '/usr', '/usr', '--ro-bind', '/etc', '/etc',
           '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
           '--symlink', 'usr/bin', '/bin', '--tmpfs', '/tmp', '--proc', '/proc',
           '--dev', '/dev', '--tmpfs', '/dev/shm', '--bind', root, '/run/test',
           '--ro-bind', binary, '/server']
    if bare:
        cmd += ['--tmpfs', '/usr/share/X11/xkb', '--ro-bind', '/dev/null', '/usr/bin/xkbcomp']
    cmd += ['--', '/run/test/host', '--desktop', '--test-control', '/run/test/control',
            '--snapshots', '/run/test/frames']
    env = dict(PATH='/usr/bin:/bin', HOME='/run/test', XDG_RUNTIME_DIR='/run/test',
               WLR_XWAYLAND='/run/test/Xwayland', LC_ALL='C.UTF-8')
    with log.open('w') as stream:
        process = subprocess.Popen(cmd, stdout=stream, stderr=subprocess.STDOUT, env=env)

    def wait(predicate, label):
        deadline = time.monotonic() + 15
        while not predicate():
            check(process.poll() is None and time.monotonic() < deadline,
                  f'{label} failed (status {process.poll()})\n{log.read_text()}')
            time.sleep(0.025)

    sequence = 0

    def send(*fields):
        nonlocal sequence
        sequence += 1
        data = ('\t'.join(map(str, fields)) + '\n').encode()
        fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        try:
            check(os.write(fd, data) == len(data), 'short control write')
        finally:
            os.close(fd)
        wait(lambda: f'CONTROL sequence={sequence} errno=0' in log.read_text(), str(fields))

    def painted():
        frames = sorted((root / 'frames').glob('*.ppm'))
        return frames and b'\xcc\x22\x00' * 80 in frames[-1].read_bytes()

    try:
        wait(lambda: 'READY ' in log.read_text(), 'compositor startup')
        send('spawn', '/run/test/client')
        wait(painted, 'colored X11 window')
        send('motion', 90, 110)
        send('button', 272, 1)
        send('button', 272, 0)
        send('key', 30, 1)
        send('key', 30, 0)
        for event in ('button 1', 'key a'):
            wait(lambda: event in (root / 'client.log').read_text(), event)
        send('spawn', '/usr/bin/xeyes')
        wait(lambda: 'FOCUS title=xeyes' in log.read_text() and
             'MAP count=2' in log.read_text(), 'second X11 client')
        check(('using built-in US keymap' in log.read_text()) == bare, log.read_text())
        # Ask the compositor to signal itself inside the private PID namespace.
        send('spawn', '/bin/sh', '-c', 'kill -TERM "$PPID"')
        check(process.wait(timeout=10) == 0 and 'remaining=0' in log.read_text(),
              'shutdown failed\n' + log.read_text())
        print('PASS pixels, input, xeyes and cleanup with', 'embedded XKB' if bare else 'system XKB')
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=TOOLS['targets'])
    args = parser.parse_args()
    binary = ROOT / 'build' / args.target / 'Xwayland'
    emulator = [QEMU[args.target]] if args.target in QEMU else []
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    verify(binary, emulator)
    for bare in (True, False):
        with tempfile.TemporaryDirectory(dir=ROOT / 'build') as tmp:
            session(binary, emulator, Path(tmp), bare)
