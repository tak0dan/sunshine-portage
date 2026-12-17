# Maintainer: tak0dan <200241398+tak0dan@users.noreply.github.com>
pkgname=sunshine-portage
pkgver=0.1.1
pkgrel=1
pkgdesc='Pacman-style commands for Gentoo Portage on an Arch base, with a generated pacman/Portage ownership map'
arch=('any')
url='https://github.com/tak0dan/sunshine-portage'
license=('GPL-3.0-or-later')
# The AUR portage package (the PyPI wheel) is built with EPREFIX=/usr and is refused by setup.
# gemato and openpgp-keys-gentoo-release are not in Arch or the AUR yet; without them nothing downloaded could be verified, so the
# package is deliberately uninstallable until the Sunshine repo carries them. portage must be built with an empty EPREFIX.
depends=('python' 'portage' 'gemato' 'openpgp-keys-gentoo-release' 'rsync' 'wget' 'gnupg' 'pacman')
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
  install -d "$pkgdir/usr/bin"
  ln -s tar "$pkgdir/usr/bin/gtar"   # Portage calls GNU tar by Gentoo's name
  install -Dm755 bin/sunshine-portage "$pkgdir/usr/bin/sunshine-portage"
  # the installed script finds the package next to itself; point it at site-packages instead
  sed -i "s|sys.path.insert(0, .*|sys.path.insert(0, '$py')|" "$pkgdir/usr/bin/sunshine-portage"
}
