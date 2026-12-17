#!/bin/bash
# Arch container, real pacman and real Portage, end to end:
#   1. the AUR portage package contents (PyPI wheel, EPREFIX=/usr) are refused and nothing is configured;
#   2. with an unprefixed Portage (upstream sdist, meson) but no gemato / release key, setup is refused;
#   3. with all three: signature-checked sync, a real emerge next to pacman, both guards, removal.
# gemato, the Gentoo key and an unprefixed portage are not in Arch or the AUR; this script supplies them itself (pinned by checksum,
# except the key, which comes over https from Gentoo). Heavy: run as   flock "$HEAVY_LOCK" tests/container-arch.sh
set -u
here=$(cd "$(dirname "$0")/.." && pwd)
exec docker run --rm --name priorus-arch-$$ --memory 2g -v "$here":/src:ro archlinux:latest bash -c '
set -u; fail=0
ok(){ echo "PASS $1"; }; no(){ echo "FAIL $1"; fail=$((fail+1)); }
sp(){ python /sp/bin/sunshine-portage "$@"; }
fatal(){ echo "FAIL $1"; exit 1; }
get(){ curl -sfL -o "/tmp/${1##*/}" "$1" && echo "$2  /tmp/${1##*/}" | sha256sum -c --quiet; }
pacman -Syu --noconfirm --needed python python-installer python-requests rsync wget gnupg base-devel meson ninja >/dev/null 2>&1 || fatal pacman-deps
cp -r /src /sp; cd /sp; install -D data/bashrc.sunshine /usr/share/sunshine-portage/bashrc.sunshine
files=https://files.pythonhosted.org/packages
get $files/py3/p/portage/portage-3.0.77-py3-none-any.whl 8e21cd1fd93ebfd713859217e17df0fd5e50872fda76bb3bd4c37eebc1e16f14 || fatal wheel
python -m installer --destdir=/tmp/wheel /tmp/portage-3.0.77-py3-none-any.whl >/dev/null && cp -a /tmp/wheel/. / || fatal wheel-install
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "EPREFIX=/usr" /tmp/out && [ ! -e /etc/portage/sunshine.conf ] && ok "AUR-style portage (EPREFIX=/usr) is refused, nothing written" || { no prefixed; cat /tmp/out; }
(cd /tmp/wheel && find . \( -type f -o -type l \) -print0) | (cd / && xargs -0 rm -f --)
get $files/db/56/c340199f7997bc3fe62090680ab298dcbd73ffbec99be53debbc9a434a4b/portage-3.0.77.tar.gz 86c1ab598cfbe07cac9a0ff9d480cdbf867adb4c02b4f03dfe549af297efcd0f || fatal sdist
(cd /tmp && tar xzf portage-3.0.77.tar.gz && cd portage-3.0.77 && meson setup build --prefix=/usr --sysconfdir=/etc --localstatedir=/var -Deprefix= >/tmp/meson.log 2>&1 && meson install -C build >>/tmp/meson.log 2>&1) || { tail -20 /tmp/meson.log; fatal meson; }
[ -z "$(portageq envvar EPREFIX)" ] && ok "unprefixed portage built from the upstream sdist" || fatal eprefix
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "release key is missing" /tmp/out && ok "setup refuses without the release key" || { no "no key"; cat /tmp/out; }
install -d /usr/share/openpgp-keys && curl -sf https://qa-reports.gentoo.org/output/service-keys.gpg -o /usr/share/openpgp-keys/gentoo-release.asc || fatal key
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "gemato is missing" /tmp/out && ok "setup refuses without gemato" || { no "no gemato"; cat /tmp/out; }
get $files/61/10/fc08597a94a5a12bf105c51ec926e21a6ea86e93a73c5db095f7eba92401/gemato-20.15-py3-none-any.whl ccd96c572dd05e3120505d9e11c4a6cae6e8d7bb6774ff9dd9d49ba5bb05f8fc && python -m installer --destdir=/ /tmp/gemato-20.15-py3-none-any.whl >/dev/null || fatal gemato
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "gtar is missing" /tmp/out && ok "setup refuses without gtar" || { no "no gtar"; cat /tmp/out; }
ln -s tar /usr/bin/gtar    # what the sunshine-portage package installs
sp setup --binhost >/tmp/out 2>&1; [ $? = 1 ] && grep -q "getuto is missing" /tmp/out && ok "--binhost refused without getuto" || { no binhost; cat /tmp/out; }
before=$(pacman -Qkk 2>&1 | grep -v ": 0 altered" | grep -c altered)
timeout 1500 python bin/sunshine-portage setup --sync >/tmp/out 2>&1; rc=$?; tail -4 /tmp/out
[ $rc = 0 ] && ok "setup --sync: verified sync, profile, ownership map" || fatal "setup --sync (rc=$rc)"
timeout 2400 python bin/sunshine-portage -S --needed --noconfirm tree >/tmp/out 2>&1 && [ -x /usr/bin/tree ] && ok "emerge tree on the Arch base through -S" || { no "install tree"; tail -15 /tmp/out; head -40 /var/tmp/portage/app-text/tree-*/temp/build.log; }
sp check | grep -q ok && ok "check: nothing owned twice" || no check
after=$(pacman -Qkk 2>&1 | grep -v ": 0 altered" | grep -c altered)
[ "$before" = "$after" ] && ok "pacman -Qkk unchanged by the merge ($after packages with altered files before and after)" || no "Qkk $before -> $after"
pacman -S --noconfirm tree >/tmp/out 2>&1; [ $? != 0 ] && grep -q "exists in filesystem" /tmp/out && ok "pacman refuses to overwrite the Portage file" || { no "pacman overwrite"; tail /tmp/out; }
sp -R --noconfirm tree >/tmp/out 2>&1 && [ ! -e /usr/bin/tree ] && ok "-R removes" || { no "-R"; tail -20 /tmp/out; }
# pacman changes the database (and the alpm hook did not run): the list is older, a merge that collides with nothing is still refused
pacman -S --noconfirm tree >/dev/null 2>&1 && pacman -R --noconfirm tree >/dev/null 2>&1 || fatal "pacman tree"
emerge --oneshot app-text/tree >/tmp/out 2>&1; [ $? != 0 ] && grep -q "after the list was made" /tmp/out && [ ! -e /usr/bin/tree ] && ok "real emerge refuses a list older than pacman (hook not run)" || { no stale; tail -30 /tmp/out; }
pacman -S --noconfirm tree >/dev/null 2>&1 || fatal "pacman tree again"
sp map >/dev/null || no map
before_sum=$(sha256sum /usr/bin/tree)
# collision-protect would also refuse an unowned file, so switch it off to prove the pacman guard by itself
FEATURES="-collision-protect -protect-owned" emerge --oneshot app-text/tree >/tmp/out 2>&1; [ $? != 0 ] && grep -q "would overwrite files owned by pacman" /tmp/out && [ "$before_sum" = "$(sha256sum /usr/bin/tree)" ] && ok "real emerge: the guard alone protects a pacman file" || { no guard; tail -30 /tmp/out; }
echo "FAILURES=$fail"; exit $fail'
