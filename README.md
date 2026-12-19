# Dyne Xwayland

[![Test and release](https://github.com/dyne/xwayland/actions/workflows/release.yml/badge.svg)](https://github.com/dyne/xwayland/actions/workflows/release.yml)

A standalone, statically linked Linux X11 server for Wayland compositors.
It lets a compositor manage each X11 application as a separate window. It
runs as the session user, renders through Pixman and Wayland shared memory,
and includes bitmap fonts and a fallback US keyboard map.

This is an independent port of the
[historical XLibre backend](https://github.com/X11Libre/xserver/tree/d042e5a66759cc2a8d0da946001ecfe004b38166/hw/xwayland)
to [XLibre 25.2.0 at 0661a36](https://github.com/X11Libre/xserver/commit/0661a36aca1a104a40b68c47f937be2b50f44b8f).
XLibre [removed the backend](https://github.com/X11Libre/xserver/commit/c8b81fdbc5bbc51e3c3c62ef8f2ac5c728bb57f7)
in June 2025. Dyne maintains this port separately. Only the Wayland backend
is built. The X11 protocol headers and support libraries come from X11Libre
mirrors.

## Install for one account

Download the matching archive and `SHA256SUMS` from
[Releases](https://github.com/dyne/xwayland/releases). Raw executables are
also available for tools that transfer a single binary to a remote host.

| Release suffix | Linux CPU |
| --- | --- |
| x86_64 | 64-bit Intel or AMD |
| arm_64 | AArch64 |
| arm_hf | 32-bit ARM hard-float |
| riscv_64 | 64-bit RISC-V |

For example, to install v0.1.0 on x86-64, run the following in a fresh directory.

```sh
set -eu
base=https://github.com/dyne/xwayland/releases/download/v0.1.0
name=xwayland-v0.1.0-linux-x86_64
aria2c "$base/SHA256SUMS" "$base/$name.tar.gz"
awk -v file="$name.tar.gz" '$2 == file' SHA256SUMS | sha256sum --check -
tar xzf "$name.tar.gz"
install -Dm755 "$name/Xwayland" "$HOME/.local/bin/Xwayland"
"$HOME/.local/bin/Xwayland" -version
```

For a wlroots compositor, set `WLR_XWAYLAND` to the absolute path of this
executable **before starting the compositor**. The compositor supplies the
Wayland connection, X11 listening sockets, window manager connection and
`DISPLAY`. For [ssh-wayremote](https://github.com/dyne/ssh-wayremote),
install the binary on the remote account and start a fresh desktop. Then
launch an installed X11 client such as `xeyes` from Foot. An already-running
desktop keeps its existing configuration.

## Runtime scope

- The target is rootless, software-rendered X11. GPU acceleration, DRI,
  GLX and the hardware-specific VidMode extension are disabled.
- Where available, the server uses `/usr/bin/xkbcomp` and system keyboard
  rules for layout support. Machines without them get the embedded US map.
  The compiled little-endian map in `tools/us.xkm` was produced with
  `xkbcomp -w 0 -xkm tools/us.xkb tools/us.xkm` using xkbcomp 1.4.7 and
  xkeyboard-config 2.42. Regenerate on a little-endian host.
- Applications still need their own executables, libraries and fonts.
  Use a private display per trusted session. X11 clients sharing a display
  can observe and interact with each other.

## Build and test

On an x86-64 Linux builder use Python 3.11+, Meson, Ninja, GCC, pkg-config,
libexpat development headers, patch, tar, xz, binutils and aria2. The tests
also need Bubblewrap with user namespaces, libX11 development headers,
xeyes, xkbcomp and keyboard data. Install qemu-user for cross-target tests.
The workflow includes the Ubuntu package list.

```sh
python3 tools/build.py x86_64
python3 tests/check.py x86_64
python3 tools/package.py x86_64
```

Substitute any release suffix above. The build downloads and verifies
[dyne/musl v4.0.0](https://github.com/dyne/musl/releases/tag/v4.0.0)
and the inputs in `sources.json` with aria2 and SHA-256. Archives are cached
in `cache/`. To use a trusted extracted SDK, point `DYNE_MUSL_ROOT` at
its `dyne/gcc-musl` directory, keeping the sibling target directory intact.
Builds use a fresh working directory and leave `build/<target>/Xwayland`
and its notices. The package command writes to `dist/`.

The core patch registers the standalone backend, exposes Composite redirection
and restores property notifications for window commit control. The keyboard
patch loads a compiled map from memory. When updating XLibre, update the
commit and digest together and check both patches against the new API.

CI builds all four targets on pull requests and pushes to main. It rejects
dynamic executables, checks argument handling and runs each binary against
a pinned ssh-wayremote headless compositor. Both keyboard configurations
must display the test client's pixels, deliver a click and a typed character,
open xeyes alongside it and shut down cleanly.

The first release uses `VERSION`. Subsequent main releases use
[ietf-tools/semver-action](https://github.com/ietf-tools/semver-action)
with conventional commits since the latest reachable release tag. Only a
successful matrix can publish a release.

## Licensing

The backend retains its original copyright and permission notices. See
[COPYING](COPYING), individual source headers and the notices included in
the release archives. Dyne's additions use the MIT license.
