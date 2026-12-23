# Changelog

## 0.3.2

- Python and Meson builds work. Portage's `has_version`/`best_version` only read `/var/db/pkg`, so Gentoo's python eclass concluded that Arch's
  Python (which is in `package.provided`) is not installed and `meson` (hence irssi and most modern projects) died in `python_setup`.
  The Portage bashrc hook now asks `sunshine-portage has-version|best-version` as well, which answers from `package.provided`
  (versions, slots and `:slot/subslot` are checked; USE dependencies are trusted). Nothing is written to `/var/db/pkg`; pacman stays the only owner.
- `dev-lang/python-exec` (a `@system` package with no Arch twin) is installed first, once, by `-S`/`-Su` when it is missing, without its
  `native-symlinks` (those would overwrite pacman's `/usr/bin/python*`); `map` writes the matching `package.use.force`/`package.use`.
- `map` sets `LIBDIR_amd64="lib"` in `sunshine-provided.conf`: Gentoo's profile says `lib64`, Arch has no `/usr/lib64`, so pkg-config
  and the linker looked where nothing is (irssi: "Dependency glib-2.0 not found"). It also sets `FEATURES="-multilib-strict"`: that QA check
  treats every 64-bit library in `/usr/lib` as a mistake, and `/usr/lib` is where Arch keeps them.

## 0.3.1

- setup creates the sandbox log directory through tmpfiles (no pacman -Qkk GID mismatch).

## 0.3.0

- `package.provided` now covers everything pacman has installed that Gentoo also has (same-name packages, `python-x` -> `dev-python/x`, names a
  package `provides`, the portage build account). Before, only 43 curated names were provided and `-S cowsay` planned 75 packages
  (perl, curl, rsync, portage...) and died on a circular dependency. The map is regenerated after the first sync, when the tree exists.
- `-S`/`-R` of a name pacman has installed stops up front and says so (and which file pacman owns); same for an atom in `package.provided`.
- Without a terminal a change needs `--noconfirm` (alias `--yes`); with a terminal `--ask` is used as before.
- `-Su`/`-Syu`/`-Qu` work on `@selected` (what you installed), not Gentoo's `@system`, which pacman owns.
- `setup` requires the sandbox (`gentoo-sandbox` package): without it Portage silently builds unconfined.

## 0.2.1

- Require effective Portage `userpriv` and the dedicated non-root `portage` account before setup or root package merges.
- Refuse an effective `PORTAGE_USERNAME` override that would run build phases as root.
- Exercise the boundary with a real unprivileged ebuild and signed HTTPS tree sync in the Arch container test.
- Split the container wrapper and body to keep shell quoting literal; compare newly altered pacman packages instead of a brittle count.
