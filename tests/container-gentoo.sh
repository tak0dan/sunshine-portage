#!/bin/bash
# Gentoo stage3 container: map atoms exist in the real tree, sync works, a small emerge works through the interpreter.
# Heavy: run as   flock /home/tak/shrimp-work/locks/heavy.lock tests/container-gentoo.sh
set -u
here=$(cd "$(dirname "$0")/.." && pwd)
docker rm -f priorus-gentoo >/dev/null 2>&1
docker volume create priorus-gentoo-tree >/dev/null
exec docker run --rm --name priorus-gentoo --memory 2g -v priorus-gentoo-tree:/var/db/repos/gentoo -v "$here":/src:ro gentoo/stage3:latest bash -c '
set -u; cp -r /src /sp; cd /sp; fail=0
ok(){ echo "PASS $1"; }; no(){ echo "FAIL $1"; fail=$((fail+1)); }
python3 bin/sunshine-portage setup >/dev/null && timeout 1500 emerge --sync --quiet && ok "emerge --sync via the repos.conf that setup generated" || no "rsync sync"
[ -d /var/db/repos/gentoo/app-text/tree ] || { timeout 1500 emerge-webrsync -q && ok "emerge-webrsync" || no "webrsync"; }
python3 bin/sunshine-portage setup --binhost && ok "setup --binhost" || no setup
readlink /etc/portage/make.profile | grep -q systemd && ok "profile is the systemd one" || no profile
python3 - <<PY && ok "every atom in the map exists in the Gentoo tree" || no "atoms in tree"
import json,os,sys
m=json.load(open("/sp/sunshine_portage/atoms.json"));bad=[]
for k,v in list(m["entries"].items())+list(m["provided"].items()):
    a=v["atom"] if isinstance(v,dict) else v
    if not os.path.isdir("/var/db/repos/gentoo/"+a): bad.append((k,a))
for k,a in bad: print(k,a,"->",[os.path.join(c,a.split("/")[1]) for c in os.listdir("/var/db/repos/gentoo") if os.path.isdir("/var/db/repos/gentoo/"+c+"/"+a.split("/")[1])])
sys.exit(1 if bad else 0)
PY
python3 bin/sunshine-portage -Ss tree 2>/dev/null | head -3 | grep -qi tree && ok "-Ss" || no "-Ss"
python3 bin/sunshine-portage -Si --noconfirm tree 2>&1 | grep -q "app-text/tree" && ok "-Si (build plan)" || no "-Si"
timeout 2400 python3 bin/sunshine-portage -S --needed --noconfirm tree 2>&1 | tail -15; 
[ -x /usr/bin/tree ] && ok "emerge tree installed through -S" || no "install tree"
python3 bin/sunshine-portage -Q | grep -q "^tree " && ok "-Q lists tree" || no "-Q"
python3 bin/sunshine-portage -Qo /usr/bin/tree | grep -q app-text/tree && ok "-Qo" || no "-Qo"
python3 bin/sunshine-portage -Ql tree | grep -q /usr/bin/tree && ok "-Ql" || no "-Ql"
python3 bin/sunshine-portage -R --noconfirm tree >/dev/null 2>&1; [ ! -x /usr/bin/tree ] && ok "-R removes" || no "-R"
python3 bin/sunshine-portage check | grep -q ok && ok "check: nothing owned twice" || no check
echo "FAILURES=$fail"; exit $fail'
