# Changelog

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
