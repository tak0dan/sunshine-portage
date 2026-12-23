#!/bin/bash
set -u; fail=0
ok(){ echo "PASS $1"; }; no(){ echo "FAIL $1"; fail=$((fail+1)); }
sp(){ python /sp/bin/sunshine-portage "$@"; }
fatal(){ echo "FAIL $1"; exit 1; }
get(){ curl -sfL -o "/tmp/${1##*/}" "$1" && echo "$2  /tmp/${1##*/}" | sha256sum -c --quiet; }
pacman -Syu --noconfirm --needed python python-installer python-requests rsync wget gnupg base-devel meson ninja >/dev/null 2>&1 || fatal pacman-deps
cp -r /src /sp; cd /sp; ln -s /sp/bin/sunshine-portage /usr/bin/sunshine-portage;   # the package installs /usr/bin/sunshine-portage, which the bashrc hook calls
 install -D data/bashrc.sunshine /usr/share/sunshine-portage/bashrc.sunshine
files=https://files.pythonhosted.org/packages
get $files/py3/p/portage/portage-3.0.77-py3-none-any.whl 8e21cd1fd93ebfd713859217e17df0fd5e50872fda76bb3bd4c37eebc1e16f14 || fatal wheel
python -m installer --destdir=/tmp/wheel /tmp/portage-3.0.77-py3-none-any.whl >/dev/null && cp -a /tmp/wheel/. / || fatal wheel-install
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "EPREFIX=/usr" /tmp/out && [ ! -e /etc/portage/sunshine.conf ] && ok "AUR-style portage (EPREFIX=/usr) is refused, nothing written" || { no prefixed; cat /tmp/out; }
(cd /tmp/wheel && find . \( -type f -o -type l \) -print0) | (cd / && xargs -0 rm -f --)
get https://files.pythonhosted.org/packages/d6/d3/5382c8f441015cb1346ceec43e952e8b51418c2efeb780c48241c0f212e2/portage-3.0.84.tar.gz bb0f3218bc6e75e1ffa5595388bbf1e483f32dc96f2d0995d495c0dcc1e15451 || fatal sdist
(cd /tmp && tar xzf portage-3.0.84.tar.gz && cd portage-3.0.84 && meson setup build --prefix=/usr --sysconfdir=/etc --localstatedir=/var -Deprefix= >/tmp/meson.log 2>&1 && meson install -C build >>/tmp/meson.log 2>&1) || { tail -20 /tmp/meson.log; fatal meson; }
[ -z "$(portageq envvar EPREFIX)" ] && ok "unprefixed portage built from the upstream sdist" || fatal eprefix
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "release key is missing" /tmp/out && ok "setup refuses without the release key" || { no "no key"; cat /tmp/out; }
install -d /usr/share/openpgp-keys && curl -sf https://qa-reports.gentoo.org/output/service-keys.gpg -o /usr/share/openpgp-keys/gentoo-release.asc || fatal key
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "gemato is missing" /tmp/out && ok "setup refuses without gemato" || { no "no gemato"; cat /tmp/out; }
get $files/61/10/fc08597a94a5a12bf105c51ec926e21a6ea86e93a73c5db095f7eba92401/gemato-20.15-py3-none-any.whl ccd96c572dd05e3120505d9e11c4a6cae6e8d7bb6774ff9dd9d49ba5bb05f8fc && python -m installer --destdir=/ /tmp/gemato-20.15-py3-none-any.whl >/dev/null || fatal gemato
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "gtar is missing" /tmp/out && ok "setup refuses without gtar" || { no "no gtar"; cat /tmp/out; }
ln -s tar /usr/bin/gtar    # what the sunshine-portage package installs
sp setup >/tmp/out 2>&1; [ $? = 1 ] && grep -q "sandbox is missing" /tmp/out && ok "setup refuses without sandbox (builds would be unconfined)" || { no "no sandbox"; cat /tmp/out; }
# what the gentoo-sandbox package builds: the upstream release tarball, 64-bit, into /usr
pacman -S --noconfirm --needed pax-utils xz >/dev/null 2>&1
curl -sfL -o /tmp/sandbox.tar.xz https://distfiles.gentoo.org/pub/proj/sandbox/sandbox-2.51.tar.xz && \
  echo "375920faf0be83e51bbb2f04ca438bf8aa0dcf2b74f1ee1c3286362827caf07d62364fb421f9ddccc1a514618bdeee5ff6b622ac1849ee1d885a39196c3c2713  /tmp/sandbox.tar.xz" | sha512sum -c --quiet || fatal sandbox-src
(cd /tmp && tar xf sandbox.tar.xz && cd sandbox-2.51 && ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var --libdir=/usr/lib >/tmp/sandbox.log 2>&1 && make -j"$(nproc)" >>/tmp/sandbox.log 2>&1 && make install >>/tmp/sandbox.log 2>&1) || { tail -20 /tmp/sandbox.log; fatal sandbox-build; }
sp setup --binhost >/tmp/out 2>&1; [ $? = 1 ] && grep -q "getuto is missing" /tmp/out && ok "--binhost refused without getuto" || { no binhost; cat /tmp/out; }
altered_packages() {
  pacman -Qkk 2>&1 | awk '/altered files?/ && $0 !~ /, 0 altered/ { package=$1; sub(/:$/, "", package); print package }' | sort -u
}
altered_packages >/tmp/sunshine-qkk-before
timeout 1500 python bin/sunshine-portage setup --sync --webrsync >/tmp/out 2>&1; rc=$?; tail -4 /tmp/out
[ $rc = 0 ] && ok "setup --sync --webrsync: verified sync, profile, ownership map" || fatal "setup --sync --webrsync (rc=$rc)"
features=$(portageq envvar FEATURES)
case " $features " in *" userpriv "*) [ "$(id -u portage)" != 0 ] && ok "root ebuilds run as the non-root portage account" || fatal "portage account is root";; *) fatal "userpriv is absent from effective Portage features";; esac
cp /etc/portage/make.conf /tmp/make.conf.safe
printf '\nPORTAGE_USERNAME="root"\n' >>/etc/portage/make.conf
sp -S --needed --noconfirm tree >/tmp/out 2>&1; rc=$?
cp /tmp/make.conf.safe /etc/portage/make.conf
[ "$rc" != 0 ] && grep -q "PORTAGE_USERNAME is not the dedicated portage account" /tmp/out && [ ! -e /usr/bin/tree ] && ok "root PORTAGE_USERNAME override is refused before emerge" || { no "root build user override"; cat /tmp/out; }
mkdir -p /var/db/repos/local/{profiles,metadata,app-misc/userpriv-probe}
echo local > /var/db/repos/local/profiles/repo_name
printf "masters = gentoo\nthin-manifests = true\n" > /var/db/repos/local/metadata/layout.conf
cat > /var/db/repos/local/app-misc/userpriv-probe/userpriv-probe-1.ebuild <<'EBUILD'
EAPI=8
DESCRIPTION="Priorus userpriv boundary probe"
SLOT="0"
LICENSE=MIT
KEYWORDS=amd64
S="${WORKDIR}"
src_compile() {
  id -u > "${T}/builder-uid"
  [[ $(<"${T}/builder-uid") != 0 ]] || die "ebuild phase ran as root"
  [[ -w /etc ]] && die "ebuild phase can write to /etc"
}
src_install() { insinto /usr/share/sunshine-portage; doins "${T}/builder-uid"; }
EBUILD
grep -Fq 'id -u > "${T}/builder-uid"' "$0" || fatal 'host expanded the ebuild source before Portage ran'
printf "[local]\nlocation = /var/db/repos/local\n" > /etc/portage/repos.conf/local.conf
emerge --oneshot app-misc/userpriv-probe >/tmp/out 2>&1 && [ "$(cat /usr/share/sunshine-portage/builder-uid)" != 0 ] && [ ! -e /etc/sunshine-portage-userpriv-probe ] && ok "hostile ebuild cannot write to /etc and runs as an unprivileged user" || { no "userpriv boundary"; tail -40 /tmp/out; }
timeout 2400 python bin/sunshine-portage -S --needed --noconfirm tree >/tmp/out 2>&1 && [ -x /usr/bin/tree ] && ok "emerge tree on the Arch base through -S" || { no "install tree"; tail -15 /tmp/out; head -40 /var/tmp/portage/app-text/tree-*/temp/build.log; }
sp check | grep -q ok && ok "check: nothing owned twice" || no check
altered_packages >/tmp/sunshine-qkk-after
newly_altered=$(comm -13 /tmp/sunshine-qkk-before /tmp/sunshine-qkk-after)
[ -z "$newly_altered" ] && ok "pacman -Qkk reports no newly altered packages" || { no "Qkk newly altered: $newly_altered"; }
pacman -S --noconfirm tree >/tmp/out 2>&1; [ $? != 0 ] && grep -q "exists in filesystem" /tmp/out && ok "pacman refuses to overwrite the Portage file" || { no "pacman overwrite"; tail /tmp/out; }
sp -R --noconfirm tree >/tmp/out 2>&1 && [ ! -e /usr/bin/tree ] && ok "-R removes" || { no "-R"; tail -20 /tmp/out; }
# pacman changes the database (and the alpm hook did not run): the list is older, a merge that collides with nothing is still refused
pacman -S --noconfirm tree >/dev/null 2>&1 && pacman -R --noconfirm tree >/dev/null 2>&1 || fatal "pacman tree"
emerge --oneshot app-text/tree >/tmp/out 2>&1; [ $? != 0 ] && grep -q "after the list was made" /tmp/out && [ ! -e /usr/bin/tree ] && ok "real emerge refuses a list older than pacman (hook not run)" || { no stale; tail -30 /tmp/out; }
pacman -S --noconfirm tree >/dev/null 2>&1 || fatal "pacman tree again"
sp map >/dev/null || no map
before_sum=$(sha256sum /usr/bin/tree)
# collision-protect would also refuse an unowned file, so switch it off to prove the pacman guard by itself
mv /etc/portage/profile/package.provided /tmp/provided.off     # Portage would refuse tree first: it is provided now
FEATURES="-collision-protect -protect-owned" emerge --oneshot app-text/tree >/tmp/out 2>&1; [ $? != 0 ] && grep -q "would overwrite files owned by pacman" /tmp/out && [ "$before_sum" = "$(sha256sum /usr/bin/tree)" ] && ok "real emerge: the guard alone protects a pacman file" || { no guard; tail -30 /tmp/out; }
mv /tmp/provided.off /etc/portage/profile/package.provided

# ---- Priorus stable checks: a non-leaf package, update, removal, the sandbox, the interface ----
pacman -R --noconfirm tree >/dev/null 2>&1; sp map >/dev/null
install -d -m 0770 -g portage /var/log/sandbox     # what gentoo-sandbox plus setup do
altered_packages >/tmp/sunshine-qkk-before2
grep -q "app-alternatives/lex" /etc/portage/profile/package.provided && ok "alternatives that pacman already satisfies are provided" || no "alternatives provided"
n=$(wc -l < /etc/portage/profile/package.provided); [ "$n" -gt 60 ] && ok "package.provided covers the Arch base ($n entries)" || no "provided too small: $n"
python bin/sunshine-portage -S cowsay </dev/null >/tmp/out 2>&1; [ $? = 2 ] && grep -q "no terminal" /tmp/out && ok "-S without a terminal and without --noconfirm is refused with a clear message" || { no "tty refusal"; cat /tmp/out; }
plan=$(python bin/sunshine-portage -S --yes --dry-run jq 2>/dev/null | sed "s/^emerge --verbose //"); cnt=$(emerge -pv $plan 2>&1 | grep -c '^\[ebuild')
[ "$cnt" -le 12 ] && ok "non-leaf jq plans $cnt packages, not the base ($cnt <= 12)" || { no "jq plan $cnt"; emerge -pv $plan 2>&1 | tail -30; }
FEATURES="-ipc-sandbox -network-sandbox -pid-sandbox" timeout 2400 python bin/sunshine-portage -S --yes jq >/tmp/out 2>&1; rc=$?
[ $rc = 0 ] && ! grep -q "Problem with sandbox" /tmp/out && [ -x /usr/bin/jq ] && echo '{"a":1}' | jq .a | grep -q 1 && ok "-S jq (non-leaf, builds oniguruma too) works under the sandbox" || { no "-S jq rc=$rc"; tail -30 /tmp/out; }
FEATURES="-ipc-sandbox -network-sandbox -pid-sandbox" timeout 2400 python bin/sunshine-portage -S --yes cowsay >/tmp/out 2>&1 && [ -x /usr/bin/cowsay ] && ok "-S cowsay (perl script, perl comes from pacman) works" || { no "-S cowsay"; tail -30 /tmp/out; }
sp check | grep -q ok && ok "check after the installs" || no "check after"
python bin/sunshine-portage -S --yes figlet >/dev/null 2>&1; pacman -S --noconfirm tree >/dev/null 2>&1; python bin/sunshine-portage map >/dev/null
python bin/sunshine-portage -S --yes tree >/tmp/out 2>&1; [ $? = 1 ] && grep -q "already installed by pacman and owns /usr/bin/tree" /tmp/out && ok "-S of a pacman-owned name says so up front" || { no "pacman-owned message"; cat /tmp/out; }
mkdir -p /srv/open; chmod 777 /srv/open
cat > /var/db/repos/local/app-misc/userpriv-probe/userpriv-probe-2.ebuild <<'EBUILD'
EAPI=8
DESCRIPTION="sandbox probe"
SLOT="0"
LICENSE=MIT
KEYWORDS=amd64
S="${WORKDIR}"
src_compile() { touch /srv/open/escape-probe 2>/dev/null && die "ebuild escaped the sandbox"; true; }
src_install() { :; }
EBUILD
FEATURES="-ipc-sandbox -network-sandbox -pid-sandbox" emerge --oneshot =app-misc/userpriv-probe-2 >/tmp/out 2>&1; grep -q "ACCESS DENIED" /tmp/out && [ ! -e /srv/open/escape-probe ] && ok "the sandbox blocks a write outside the build tree" || { no "sandbox probe"; tail -20 /tmp/out; }
timeout 1500 python bin/sunshine-portage -Syu --yes >/tmp/out 2>&1; rc=$?
[ $rc = 0 ] && ! grep -qE "baselayout|sys-apps/openrc|net-misc/iputils" /tmp/out && ok "-Syu: sync and upgrade @selected, exit 0, no Gentoo system packages pulled in" || { no "-Syu rc=$rc"; tail -30 /tmp/out; }
python bin/sunshine-portage -Qu >/dev/null 2>&1; [ $? -le 1 ] && ok "-Qu" || no "-Qu"
python bin/sunshine-portage -R --yes jq >/tmp/out 2>&1; rc=$?
[ $rc = 0 ] && [ ! -e /usr/bin/jq ] && ok "-R jq removes it" || { no "-R jq rc=$rc"; tail -20 /tmp/out; }
# Python/Meson builds: Arch's Python is only in package.provided, which has_version cannot see; the bashrc hook answers for it
pacman -Rdd --noconfirm meson >/dev/null 2>&1; pacman -S --noconfirm --needed pkgconf glib2 >/dev/null 2>&1; python bin/sunshine-portage map >/dev/null
timeout 2400 python bin/sunshine-portage -S --yes irssi >/tmp/out 2>&1; rc=$?
[ $rc = 0 ] && irssi --version | grep -q irssi && ok "-S irssi (meson + python eclass, python-exec first) works with Arch's Python" || { no "-S irssi rc=$rc"; grep -E "ERROR|python_setup|not found" /tmp/out | head; tail -20 /tmp/out; }
[ -e /usr/lib/python-exec/python-exec2 ] && [ ! -e /usr/bin/python3.99 ] && [ "$(pacman -Qo /usr/bin/python3 2>/dev/null | grep -c python)" = 1 ] && ok "python-exec installed without taking pacman's /usr/bin/python links" || no "python-exec links"
python bin/sunshine-portage -R --yes irssi >/tmp/out 2>&1; rc=$?
[ $rc = 0 ] && [ ! -e /usr/bin/irssi ] && [ ! -e /usr/sbin/irssi ] && ok "-R irssi removes it" || { no "-R irssi rc=$rc"; tail -20 /tmp/out; }
python bin/sunshine-portage -R --yes tree >/tmp/out 2>&1; [ $? = 1 ] && [ -x /usr/bin/tree ] && ok "-R of a pacman-owned package is refused and the file stays" || { no "-R pacman-owned"; cat /tmp/out; }
sp check | grep -q ok && ok "check after update and removal" || no "check end"
altered_packages >/tmp/sunshine-qkk-after2
newly=$(comm -13 /tmp/sunshine-qkk-before2 /tmp/sunshine-qkk-after2)
[ -z "$newly" ] && ok "pacman -Qkk unchanged after all of it" || no "Qkk newly altered: $newly"
echo "FAILURES=$fail"; exit $fail
