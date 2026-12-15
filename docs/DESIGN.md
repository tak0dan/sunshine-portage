# Priorus: Portage on an Arch base

## Prior art
- **Gentoo Prefix / RAP** (Gentoo on another OS, in an offset `EPREFIX`): safest, never collides, but carries its own libc and toolchain,
  so builds are large and slow; it is the fallback if the shared-root design below proves unsafe.
- **The Arch `portage` package** (AUR, the PyPI wheel 3.0.77): ships `emerge`, `make.globals`, `repos.conf` defaults but no profile or tree.
  It runs on Arch with `ROOT=/`, nothing else needed except the `portage` user, a tree and a profile.
- **`package.provided`**: Portage's own way to say "this is already installed by something else" (used by Docker images and Prefix).
- **Exherbo/Funtoo** keep the same idea (one owner per file, an explicit list of what the base supplies); no tool to copy there.

## Decision
One owner per file, decided by who installed the package.
1. **pacman owns the base**: kernel, boot loader, firmware, drivers, systemd, glibc, toolchain, desktop session, and everything installed
   by the installer's Apps page. The list of base packages that have a Gentoo twin is `provided` in `atoms.json`.
2. **Portage owns everything installed afterwards through `sunshine-portage -S`.**
3. **The map is generated, never hand-edited** (`sunshine-portage map`, run after every pacman transaction by an alpm hook):
   - `/etc/portage/profile/package.provided`: the pacman base as Gentoo `category/name-version`, so Portage never rebuilds glibc or gcc;
   - `/var/lib/sunshine-portage/pacman-files`: every file pacman owns, sorted;
   - `/var/lib/sunshine-portage/ownership.json`: counts and `owned_twice` (must be empty).
4. **Guards on both sides.** pacman already refuses to overwrite files it does not own, so Portage-installed files are safe. For Portage the
   guard is `FEATURES="collision-protect protect-owned"` plus a `pre_pkg_preinst` hook (`bashrc.sunshine`) that aborts the merge if any file
   in the image is on the pacman list. `sunshine-portage check` re-verifies the whole system.
5. **The interpreter refuses instead of guessing**: asking Portage for a base package (`-S glibc`) or removing one (`-R glibc`) is an error that
   points to pacman; unknown names are searched in the Gentoo tree and used only when exactly one package matches (with a note).
6. **Sync** is rsync (signature-checked when the Gentoo release key is installed), falling back to `emerge-webrsync` over https when the
   network blocks port 873. An optional **binary host** (`getbinpkg`, `x86-64` or `x86-64-v3` chosen from the CPU) avoids long builds.
7. The profile is the highest `default/linux/amd64/NN.N/systemd`.

## Known limits
- Shared `ROOT=/` means a Portage-built library can be replaced by a newer pacman one (ABI drift); `emerge @preserved-rebuild` and `-Syu`
  on both sides are the remedy. Pinning is by `package.provided` versions only.
- Names differ between distributions: the map covers common packages; the rest is found by tree search.
