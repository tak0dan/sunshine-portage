#!/bin/bash
# Arch container: Portage (the Arch `portage` wheel package contents) next to pacman, the hook leaves both consistent.
# Heavy: run as   flock /home/tak/shrimp-work/locks/heavy.lock tests/container-arch.sh
set -u
here=$(cd "$(dirname "$0")/.." && pwd)
docker rm -f priorus-arch >/dev/null 2>&1
exec docker run --rm --name priorus-arch --memory 2g -v "$here":/src:ro archlinux:latest bash -c '
set -u; fail=0
ok(){ echo "PASS $1"; }; no(){ echo "FAIL $1"; fail=$((fail+1)); }
pacman -Sy --noconfirm --needed python python-pip python-installer rsync gnupg git >/dev/null 2>&1 || { echo FAIL pacman-deps; exit 1; }
cd /tmp && python -c "import urllib.request as u;u.urlretrieve(\"https://files.pythonhosted.org/packages/py3/p/portage/portage-3.0.77-py3-none-any.whl\",\"p.whl\")" \
  && python -m installer --destdir=/ p.whl >/dev/null && ok "Arch portage package contents (wheel, as in the AUR PKGBUILD) installed" || no wheel
cp -r /src /sp && cd /sp
install -d /usr/share/sunshine-portage && cp data/bashrc.sunshine /usr/share/sunshine-portage/
python3 bin/sunshine-portage validate-map | grep -q ok && ok "map validates" || no map
python3 bin/sunshine-portage setup --webrsync >/dev/null && ok "setup on Arch" || no setup
grep -q "source /usr/share/sunshine-portage/bashrc.sunshine" /etc/portage/bashrc && ok "guard hooked into /etc/portage/bashrc" || no bashrc
[ -s /etc/portage/profile/package.provided ] && grep -q "sys-libs/glibc-" /etc/portage/profile/package.provided && ok "package.provided lists the pacman glibc" || no provided
n=$(wc -l < /var/lib/sunshine-portage/pacman-files); [ "$n" -gt 1000 ] && ok "pacman file list: $n files" || no "pacman files"
# a Portage package that collides with a pacman file must be refused, and an innocent one merged: fake image through the guard
mkdir -p /tmp/img/usr/bin; : > /tmp/img/usr/bin/bash
bash -c "die(){ echo DIE; exit 9; }; eerror(){ :; }; CATEGORY=a PF=b EBUILD_PHASE=preinst D=/tmp/img; source /usr/share/sunshine-portage/bashrc.sunshine" >/dev/null; [ $? = 9 ] && ok "guard refuses a file pacman owns (/usr/bin/bash)" || no "guard refuse"
rm /tmp/img/usr/bin/bash; : > /tmp/img/usr/bin/sunshine-test-only
bash -c "die(){ exit 9; }; eerror(){ :; }; CATEGORY=a PF=b EBUILD_PHASE=preinst D=/tmp/img; source /usr/share/sunshine-portage/bashrc.sunshine"; [ $? = 0 ] && ok "guard allows a new file" || no "guard allow"
# a real emerge --pretend of a mapped package would need the tree; here: fake Portage-owned package, then the map must stay consistent
d=/var/db/pkg/app-text/tree-9.9; mkdir -p $d; printf "obj /usr/bin/sunshine-test-only abc 1\n" > $d/CONTENTS
python3 bin/sunshine-portage check | grep -q ok && ok "check: nothing owned twice" || no check
# pacman installs and removes a package: hook-equivalent refresh keeps the map consistent
pacman -S --noconfirm --needed tree >/dev/null 2>&1 && python3 bin/sunshine-portage map >/dev/null && grep -qx /usr/bin/tree /var/lib/sunshine-portage/pacman-files && ok "pacman -S tree: map refreshed, tree is pacman-owned" || no "pacman tree"
python3 bin/sunshine-portage -S --dry-run tree 2>&1 | grep -q "emerge" && ok "interpreter still maps -S tree (Portage side) without touching pacman files" || no "interp"
printf "obj /usr/bin/tree abc 1\n" >> $d/CONTENTS
python3 bin/sunshine-portage check >/dev/null; [ $? = 1 ] && ok "check detects an injected double owner" || no "check detect"
cp /src/hooks/sunshine-portage-map.hook /tmp/h && grep -q "Exec = " /tmp/h && ok "alpm hook present"
echo "FAILURES=$fail"; exit $fail'
