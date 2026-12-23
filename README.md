[English](README.md) | [Українська](README.uk.md) | [Español](README.es.md) | [Français](README.fr.md)

# sunshine-portage

Pacman-style commands for Gentoo Portage, for the Priorus and Midra suns of SunshineOS (GPL-3.0-or-later).

    sunshine-portage -Syu                  # sync the tree, upgrade what Portage installed (@selected)
    sunshine-portage -S --needed firefox   # emerge www-client/firefox (notes explain name, USE flags)
    sunshine-portage -R tree               # emerge --depclean app-text/tree
    sunshine-portage -Ss term | -Si pkg | -Q | -Qi | -Ql | -Qo FILE | -Qe | -Qu
    sunshine-portage --dry-run -S vim      # print the commands only
    sunshine-portage setup --sync          # configure Portage and fetch the signed tree (rsync, or a signed snapshot)
    sunshine-portage map | check           # ownership map / nothing owned twice

Notes go to stderr as `note:` lines; output is plain when piped. Library: `from sunshine_portage import translate, Env, run_plan`
(`translate(argv)` returns a `Plan` with `.commands`, `.notes`, `.error`, `.output`, `.status`; nothing runs until `run_plan`).
`setup` exits 0 only when complete, 3 when there is no Gentoo tree yet, 1 when it refuses or fails. It needs a Portage built with an
empty `EPREFIX`, `gemato` and the Gentoo release key; Arch and the AUR ship none of the three yet. `--binhost` also needs `getuto`.
Use `setup --sync --webrsync` to fetch Gentoo's signed snapshot when rsync is blocked. Gentoo's webrsync mirror may serve
the snapshot over HTTP; Portage verifies its OpenPGP signature with the packaged Gentoo release key before trusting it.

## Safety on an Arch base

Setup requires the effective Portage `userpriv` feature and creates a dedicated non-root `portage` account. Ebuild build phases run as that
account; root package merges remain protected by the generated pacman ownership map and a pre-install collision check. This boundary is
tested with a real ebuild that attempts to write under `/etc`. It is not a full Gentoo sandbox: do not treat it as process or filesystem
isolation from all host resources.

Design: `docs/DESIGN.md`. Tests: `python3 -m unittest discover -s tests`; containers: `tests/container-gentoo.sh`, `tests/container-arch.sh`.
