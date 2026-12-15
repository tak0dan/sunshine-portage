# sunshine-portage

Pacman-style commands for Gentoo Portage, for the Priorus and Midra suns of SunshineOS (GPL-3.0-or-later).

    sunshine-portage -Syu                  # sync the tree, upgrade @world
    sunshine-portage -S --needed firefox   # emerge www-client/firefox (notes explain name, USE flags)
    sunshine-portage -R tree               # emerge --depclean app-text/tree
    sunshine-portage -Ss term | -Si pkg | -Q | -Qi | -Ql | -Qo FILE | -Qe | -Qu
    sunshine-portage --dry-run -S vim      # print the commands only
    sunshine-portage setup [--binhost]     # configure Portage on an Arch base
    sunshine-portage map | check           # ownership map / nothing owned twice

Notes go to stderr as `note:` lines; output is plain when piped. Library: `from sunshine_portage import translate, Env, run_plan`
(`translate(argv)` returns a `Plan` with `.commands`, `.notes`, `.error`, `.output`, `.status`; nothing runs until `run_plan`).
Design: `docs/DESIGN.md`. Tests: `python3 -m unittest discover -s tests`; containers: `tests/container-gentoo.sh`, `tests/container-arch.sh`.
