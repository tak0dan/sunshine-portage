# Priorus: Portage on an Arch base

## Prior art
- **Gentoo Prefix / RAP** (Gentoo on another OS, in an offset `EPREFIX`): safest, never collides, but carries its own libc and toolchain,
  so builds are large and slow; it is the fallback if the shared-root design below proves unsafe.
- **The Arch `portage` package** (AUR, the PyPI wheel 3.0.77): ships `emerge`, `make.globals`, `repos.conf` defaults but no profile or tree.
  It is prefixed (see Known limits), so it is not usable as it is.
- **`package.provided`**: Portage's own way to say "this is already installed by something else" (used by Docker images and Prefix).
- **Exherbo/Funtoo** keep the same idea (one owner per file, an explicit list of what the base supplies); no tool to copy there.

## Decision
One owner per file, decided by who installed the package.
1. **pacman owns the base**: kernel, boot loader, firmware, drivers, systemd, glibc, toolchain, desktop session, and everything installed
   by the installer's Apps page. The curated list of base packages that have a Gentoo twin is `provided` in `atoms.json`; `sunshine-portage map` extends it with every installed pacman package (or package it `provides`) whose name is unique in the Gentoo tree, plus `python-x`/`perl-x`/`ruby-x` -> `dev-python/x` etc.
2. **Portage owns everything installed afterwards through `sunshine-portage -S`.**
3. **The map is generated, never hand-edited** (`sunshine-portage map`, run after every pacman transaction by an alpm hook):
   - `/etc/portage/profile/package.provided`: the pacman base as Gentoo `category/name-version`, so Portage never rebuilds glibc or gcc;
   - `/var/lib/sunshine-portage/pacman-files`: every file pacman owns, sorted;
   - `/var/lib/sunshine-portage/ownership.json`: counts and `owned_twice` (must be empty).
4. **Guards on both sides.** pacman already refuses to overwrite files it does not own, so Portage-installed files are safe. For Portage the
   guard is `FEATURES="userpriv collision-protect protect-owned"` plus a `pre_pkg_preinst` hook (`bashrc.sunshine`) that aborts the merge if any file
   in the image is on the pacman list. `sunshine-portage check` re-verifies the whole system.
   Gentoo's `sandbox` is not available on the Arch base. Setup creates a dedicated non-root `portage` account and refuses setup or package
   merges unless effective Portage features include `userpriv`; ebuild build phases therefore cannot write to root-owned system paths.
   Package merges still run as root, guarded by the ownership map and pre-install hook. The Arch container test includes a hostile ebuild that
   attempts to write under `/etc` and verifies that the attempt fails.
5. **The interpreter refuses instead of guessing**: asking Portage for a base package (`-S glibc`) or removing one (`-R glibc`) is an error that
   points to pacman; unknown names are searched in the Gentoo tree and used only when exactly one package matches (with a note).
6. **Sync** is rsync, falling back to Gentoo's `emerge-webrsync` snapshot when the network blocks port 873. The mirror may transfer the
   snapshot over HTTP; Portage verifies its OpenPGP signature with the Gentoo release key before trusting it:
   without the Gentoo release key or `gemato`, `setup` refuses. An optional **binary host** (`getbinpkg`, `x86-64` or `x86-64-v3` chosen
   from the CPU) is configured only when `getuto` succeeds, and signatures are then required (`binpkg-request-signature`).
7. The profile is the highest `default/linux/amd64/NN.N/systemd`.

## Failing closed
- The guard merges nothing without a pacman file list newer than the pacman database. `map` removes the old list before it builds a new
  one, so a failed or interrupted run leaves none. Paths are compared through the merged-/usr links (`/bin` is `/usr/bin`).
- `setup`, `map`, `check` and the interpreter return an error when a step, the pacman database or Portage itself cannot be trusted.

## Known limits
- **The Arch/AUR `portage` package cannot be used.** Installed from the PyPI wheel it has `EPREFIX=/usr`, so it reads
  `/usr/etc/portage` and records packages in `/usr/var/db/pkg`. It must be built from the sdist with meson and `-Deprefix=`
  (`tests/container-arch.sh` does so). `setup` and the interpreter refuse a prefixed Portage.
- Shared `ROOT=/` means a Portage-built library can be replaced by a newer pacman one (ABI drift); `emerge @preserved-rebuild` and `-Syu`
  on both sides are the remedy. Pinning is by `package.provided` versions only.
- Names differ between distributions: the map covers common packages; the rest is found by tree search.
- The Gentoo `sandbox` package is not shipped for this Arch setup. `userpriv` is required and checked to keep ebuild phases non-root; system
  installation still runs with root privileges after the ebuild has produced its image.
