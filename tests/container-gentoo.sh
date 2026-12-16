#!/bin/bash
# Gentoo stage3 container, real Portage: setup, signature-checked sync, a real emerge through the interpreter, and the pacman guard
# refusing real merges. The pacman database is synthetic (stage3 has no pacman); tests/container-arch.sh covers the Arch side.
# Heavy: run as   flock "$HEAVY_LOCK" tests/container-gentoo.sh
set -u
here=$(cd "$(dirname "$0")/.." && pwd)
name=priorus-gentoo-$$
docker volume create priorus-gentoo-tree >/dev/null
exec docker run --rm --name "$name" --memory 2g -v priorus-gentoo-tree:/var/db/repos/gentoo -v "$here":/src:ro gentoo/stage3:latest bash -c '
set -u; cp -r /src /sp; cd /sp; fail=0
ok(){ echo "PASS $1"; }; no(){ echo "FAIL $1"; fail=$((fail+1)); }
sp(){ python3 /sp/bin/sunshine-portage "$@"; }
# emerge must fail AND say why: a failure for another reason proves nothing
refused(){ local why=$1; shift; "$@" >/tmp/out 2>&1; local rc=$?; [ $rc != 0 ] && grep -q "$why" /tmp/out && [ ! -e /usr/bin/tree ]; }
install -D data/bashrc.sunshine /usr/share/sunshine-portage/bashrc.sunshine
claim(){ rm -rf /var/lib/pacman; mkdir -p /var/lib/pacman/local/fake-1-1; { echo %FILES%; printf "%s\n" usr/lib/fake "$@"; } > /var/lib/pacman/local/fake-1-1/files; }
claim
mv /usr/share/openpgp-keys/gentoo-release.asc /tmp/key
sp setup >/dev/null 2>&1; rc=$?; [ $rc = 1 ] && [ ! -e /etc/portage/repos.conf/gentoo.conf ] && ok "setup refuses without the release key" || no "no key (rc=$rc)"
mv /tmp/key /usr/share/openpgp-keys/gentoo-release.asc
timeout 1500 python3 bin/sunshine-portage setup --sync >/tmp/setup 2>&1; rc=$?; tail -4 /tmp/setup
[ $rc = 0 ] && ok "setup --sync: verified sync, profile, ownership map" || no "setup --sync (rc=$rc)"
readlink /etc/portage/make.profile | grep -q systemd && ok "profile is the systemd one" || no profile
python3 - <<PY && ok "every atom in the map exists in the Gentoo tree" || no "atoms in tree"
import json,os,sys
m=json.load(open("/sp/sunshine_portage/atoms.json"));bad=[]
for k,v in list(m["entries"].items())+list(m["provided"].items()):
    a=v["atom"] if isinstance(v,dict) else v
    if not os.path.isdir("/var/db/repos/gentoo/"+a): bad.append((k,a))
print(bad) if bad else None
sys.exit(1 if bad else 0)
PY
rm -f /usr/bin/tree
claim usr/bin/tree; sp map >/dev/null
refused "would overwrite files owned by pacman" timeout 1500 emerge --oneshot app-text/tree && ok "real emerge: guard refuses a file pacman owns" || { no "guard collision"; tail -30 /tmp/out; }
claim; sp map >/dev/null; rm /var/lib/sunshine-portage/pacman-files
refused "no list of pacman" emerge --oneshot app-text/tree && ok "real emerge: guard refuses without a list" || { no "no list"; tail -30 /tmp/out; }
sp -S --noconfirm tree >/tmp/out 2>&1; [ $? = 1 ] && grep -q "guard is not set up" /tmp/out && ok "interpreter refuses without a list" || no "interp no list"
sp map >/dev/null; sleep 1; mkdir /var/lib/pacman/local/later-1-1; echo %FILES% > /var/lib/pacman/local/later-1-1/files
refused "after the list was made" emerge --oneshot app-text/tree && ok "real emerge: guard refuses a stale list" || { no "stale"; tail -30 /tmp/out; }
sp map >/dev/null; mv /usr/share/sunshine-portage/bashrc.sunshine /tmp/guard
refused "guard cannot be loaded" emerge --oneshot app-text/tree && ok "real emerge: a missing guard file stops the merge" || { no "missing guard"; tail -30 /tmp/out; }
mv /tmp/guard /usr/share/sunshine-portage/bashrc.sunshine
# merged /usr: a package installing into /bin must collide with the /usr/bin file pacman owns
mkdir -p /var/db/repos/local/{profiles,metadata,app-misc/alias}; echo local > /var/db/repos/local/profiles/repo_name; echo "masters = gentoo" > /var/db/repos/local/metadata/layout.conf; echo "thin-manifests = true" >> /var/db/repos/local/metadata/layout.conf
printf "%s\n" "EAPI=8" "DESCRIPTION=t" "SLOT=0" "LICENSE=GPL-3+" "KEYWORDS=amd64" "S=\${WORKDIR}" "src_install() { into /; newbin - sunshine-alias <<<x; }" > /var/db/repos/local/app-misc/alias/alias-1.ebuild
printf "[local]\nlocation = /var/db/repos/local\n" > /etc/portage/repos.conf/local.conf
claim usr/bin/sunshine-alias; sp map >/dev/null
emerge --oneshot app-misc/alias >/tmp/out 2>&1; [ $? != 0 ] && grep -q "would overwrite files owned by pacman" /tmp/out && [ ! -e /usr/bin/sunshine-alias ] && ok "real emerge: /bin alias of a pacman file is refused" || { no "alias"; tail -30 /tmp/out; }
claim; sp map >/dev/null
sp -Ss tree 2>/dev/null | grep -q app-text/tree && ok "-Ss" || no "-Ss"
timeout 2400 python3 bin/sunshine-portage -S --needed --noconfirm tree >/tmp/out 2>&1 && [ -x /usr/bin/tree ] && ok "emerge tree installed through -S" || { no "install tree"; tail -30 /tmp/out; }
sp -Q | grep -q "^tree " && ok "-Q lists tree" || no "-Q"
sp -Qo /usr/bin/tree | grep -q app-text/tree && ok "-Qo" || no "-Qo"
sp check | grep -q ok && ok "check: nothing owned twice" || no check
claim usr/bin/tree; sp map >/dev/null 2>&1; [ $? = 1 ] && ok "map fails on a double owner" || no "double owner"
claim; sp map >/dev/null
sp -R --noconfirm tree >/tmp/out 2>&1; [ $? = 0 ] && [ ! -x /usr/bin/tree ] && ok "-R removes" || { no "-R"; tail -20 /tmp/out; }
echo "FAILURES=$fail"; exit $fail'
