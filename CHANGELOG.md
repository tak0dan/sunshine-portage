# Changelog

## 0.2.1

- Require effective Portage `userpriv` and the dedicated non-root `portage` account before setup or root package merges.
- Refuse an effective `PORTAGE_USERNAME` override that would run build phases as root.
- Exercise the boundary with a real unprivileged ebuild and signed HTTPS tree sync in the Arch container test.
- Split the container wrapper and body to keep shell quoting literal; compare newly altered pacman packages instead of a brittle count.
