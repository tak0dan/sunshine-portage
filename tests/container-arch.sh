#!/bin/bash
# Arch container, real pacman and real Portage, end to end:
#   1. the AUR portage package contents (PyPI wheel, EPREFIX=/usr) are refused and nothing is configured;
#   2. with an unprefixed Portage (upstream sdist, meson) but no gemato / release key, setup is refused;
#   3. with all three: signature-checked sync, an explicitly unprivileged ebuild phase, a real emerge next to pacman, both guards, removal.
# gemato, the Gentoo key and an unprefixed portage are not in Arch or the AUR; this script supplies them itself (pinned by checksum,
# except the key, which comes over https from Gentoo). Heavy: run as   flock "$HEAVY_LOCK" tests/container-arch.sh
set -u
here=$(cd "$(dirname "$0")/.." && pwd)
exec docker run --rm --name priorus-arch-$$ --memory 2g -v "$here":/src:ro archlinux:latest bash /src/tests/container-arch-inner.sh
