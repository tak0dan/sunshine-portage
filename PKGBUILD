# Maintainer: tak0dan <200241398+tak0dan@users.noreply.github.com>
pkgname=sunshine-portage
pkgver=0.1.0
pkgrel=1
pkgdesc='Pacman-style commands for Gentoo Portage on an Arch base, with a generated pacman/Portage ownership map'
arch=('any')
url='https://github.com/tak0dan/sunshine-portage'
license=('GPL-3.0-or-later')
# portage is the AUR wheel package (3.0.77+); the Sunshine repo carries it, as it does other AUR packages.
depends=('python' 'portage' 'rsync' 'gnupg' 'pacman')
optdepends=('eix: faster -Ss' 'gentoolkit: eclean-dist for -Sc')

package() {
  cd "$startdir"
  local py; py=$(python -c 'import sysconfig;print(sysconfig.get_path("purelib"))')
  install -Dm644 -t "$pkgdir$py/sunshine_portage" sunshine_portage/__init__.py sunshine_portage/setup.py
  install -Dm644 sunshine_portage/atoms.json "$pkgdir/usr/share/sunshine-portage/atoms.json"
  install -Dm644 data/bashrc.sunshine "$pkgdir/usr/share/sunshine-portage/bashrc.sunshine"
  install -Dm644 hooks/sunshine-portage-map.hook "$pkgdir/usr/share/libalpm/hooks/sunshine-portage-map.hook"
  install -Dm644 docs/DESIGN.md "$pkgdir/usr/share/doc/$pkgname/DESIGN.md"
  install -Dm644 README.md "$pkgdir/usr/share/doc/$pkgname/README.md"
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
  install -Dm755 bin/sunshine-portage "$pkgdir/usr/bin/sunshine-portage"
  # the installed script finds the package next to itself; point it at site-packages instead
  sed -i "s|sys.path.insert(0, .*|sys.path.insert(0, '$py')|" "$pkgdir/usr/bin/sunshine-portage"
}
