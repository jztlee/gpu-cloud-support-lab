"""Linux admin drills for core support topics.

!!! INSTRUCTOR-ONLY FILE: it contains the setups and checks (spoilers). !!!

Each drill: setup (bash, run as root in the linux-lab container), task text
(what the learner sees), check (bash; exit 0 = solved), 4 progressive hints,
and an explanation shown by `./lab linux reveal`.
"""

DRILLS = [
    dict(
        id="hosts", topic="Networking: /etc/hosts",
        task="The app on this box can't reach its database host `db.internal`. The database's IP is "
             "10.20.30.40. Make `db.internal` resolve correctly on this machine.",
        setup=r"""
cp /etc/hosts /var/lib/lab/hosts.orig
echo '10.20.30.0/24   db.internal db' >> /etc/hosts
""",
        check=r"""
[ "$(getent hosts db.internal | awk '{print $1}')" = "10.20.30.40" ] && ! grep -q '/' <(grep -v '^#' /etc/hosts)
""",
        hints=["Name resolution on the box itself: which local file maps names to IPs before DNS?",
               "Look at the line for db.internal. Is the address a single IP?",
               "getent hosts db.internal ; cat /etc/hosts ; then fix it with nano /etc/hosts",
               "The entry uses CIDR notation (10.20.30.0/24). /etc/hosts needs ONE IP per line: 10.20.30.40 db.internal"],
        explain="/etc/hosts format is `IP  hostname  [aliases]`, one address per line. A CIDR range like "
                "10.20.30.0/24 is invalid, so the line is ignored. Fix: `10.20.30.40  db.internal db`. "
                "Verify with `getent hosts db.internal` (it follows /etc/nsswitch.conf, unlike dig).",
    ),
    dict(
        id="route", topic="Networking: ip route / default gateway",
        task="Users report this server has 'no internet': `curl -sI http://deb.debian.org` fails, but the "
             "local network still works. Find out why and restore internet access. The network's gateway is "
             "the first usable address of this machine's subnet.",
        setup=r"""
ip route show default | awk '{print $3}' > /var/lib/lab/gw
ip route del default
""",
        check=r"""
ip route show default | grep -q 'default via' && curl -s -o /dev/null -m 6 http://deb.debian.org
""",
        hints=["Layer 3 routing: how does the box know where to send traffic that isn't local?",
               "Compare the routing table with what a working server has. Is there a route for 'everything else'?",
               "ip route show ; ip addr ; then: ip route add default via <gateway-ip> dev eth0",
               "The default route was deleted. Add it back: ip route add default via <first IP of the subnet> dev eth0"],
        explain="`ip route show` had only the connected subnet, with no `default via ...` line, so any destination "
                "outside the subnet had no route. Fix: `ip route add default via <gw> dev eth0`. On a real "
                "server, make it persistent in netplan/NetworkManager.",
    ),
    dict(
        id="dns", topic="Networking: DNS resolver",
        task="`dig example.com` and `curl http://example.com` time out, but `ping` to an IP works. "
             "Your network team says the approved resolver is the one Docker provides: it's saved in "
             "/var/lib/lab/approved-resolver. Fix name resolution.",
        setup=r"""
grep '^nameserver' /etc/resolv.conf | head -1 | awk '{print $2}' > /var/lib/lab/approved-resolver
cp /etc/resolv.conf /var/lib/lab/resolv.conf.orig
sed -i 's/^nameserver .*/nameserver 10.255.255.1/' /etc/resolv.conf
""",
        check=r"""
[ -n "$(dig +short +time=2 +tries=1 example.com)" ]
""",
        hints=["DNS: which resolver is this machine asking?",
               "Find the resolver configuration file and test that resolver directly.",
               "cat /etc/resolv.conf ; dig @$(cat /var/lib/lab/approved-resolver) example.com ; nano /etc/resolv.conf",
               "resolv.conf points at 10.255.255.1, which doesn't answer. Replace it with the approved resolver."],
        explain="`dig` times out because `/etc/resolv.conf` lists a dead nameserver. `dig @<ip>` tests a specific "
                "resolver, proving the approved one works. Note: DNS uses UDP 53 (TCP for large responses).",
    ),
    dict(
        id="sudoedit", topic="Security: sudo vim vs sudoedit",
        task="The team gave user `support` this sudo rule so they can edit /etc/app/app.conf: "
             "`/etc/sudoers.d/support`. (1) Prove why it's dangerous: as `support` (`su - support`), use that rule to "
             "create the file /root/proof as root WITHOUT editing app.conf. (2) Then replace the rule with a "
             "safe one so support can still edit app.conf. Use visudo.",
        setup=r"""
id support >/dev/null 2>&1 || useradd -m -s /bin/bash support
mkdir -p /etc/app && echo 'timeout=10' > /etc/app/app.conf
echo 'support ALL=(root) NOPASSWD: /usr/bin/vim /etc/app/app.conf' > /etc/sudoers.d/support
chmod 440 /etc/sudoers.d/support
rm -f /root/proof
""",
        check=r"""
[ -e /root/proof ] && visudo -cf /etc/sudoers.d/support >/dev/null \
 && grep -Eq 'sudoedit[[:space:]]+/etc/app/app.conf' /etc/sudoers.d/support \
 && ! grep -q '/usr/bin/vim' /etc/sudoers.d/support
""",
        hints=["Think about what an editor running as root can do besides editing one file.",
               "Inside vim you can run shell commands and open other files. Try it as support with the sudo rule.",
               "su - support ; sudo vim /etc/app/app.conf ; inside vim type  :!touch /root/proof  ; later: visudo -f /etc/sudoers.d/support",
               "vim as root = full root (:!bash, :e /etc/shadow). Safe rule: support ALL=(root) NOPASSWD: sudoedit /etc/app/app.conf"],
        explain="`sudo vim FILE` runs vim as root, and vim can spawn a shell (`:!bash`) or open any file (`:e /etc/shadow`), "
                "so the rule grants full root. `sudoedit FILE` (sudo -e) copies the file to a temp file, runs YOUR "
                "editor as YOU, then copies it back as root, so there's no root shell escape. Always edit sudoers with "
                "`visudo` (it syntax-checks; a broken sudoers can lock everyone out of sudo).",
    ),
    dict(
        id="systemd", topic="Services: systemctl + journalctl",
        task="The `inference-api` service on this box won't start after last night's config change. "
             "Get it running (and make sure it would still start after a reboot).",
        setup=r"""
mkdir -p /opt/inference /etc/inference
cat > /opt/inference/run.sh <<'EOS'
#!/bin/bash
if [ -z "$MODEL" ]; then echo "FATAL: MODEL is not set"; exit 1; fi
echo "inference-api serving model $MODEL"; exec sleep infinity
EOS
chmod 755 /opt/inference/run.sh
echo 'MODEL=sentiment-v3' > /etc/inference/inference.env
cat > /etc/systemd/system/inference-api.service <<'EOS'
[Unit]
Description=Meridian inference API (lab)
After=network.target
[Service]
EnvironmentFile=/etc/inference/inferance.env
ExecStart=/opt/inference/run.sh
Restart=no
[Install]
WantedBy=multi-user.target
EOS
systemctl daemon-reload; systemctl disable inference-api >/dev/null 2>&1; systemctl start inference-api || true
""",
        check=r"""
systemctl is-active --quiet inference-api && systemctl is-enabled --quiet inference-api
""",
        hints=["Service manager layer: ask systemd what happened, then read the service's logs.",
               "Look at the unit's status and the last log lines; then compare the unit file's paths to what exists on disk.",
               "systemctl status inference-api ; journalctl -u inference-api -n 20 --no-pager ; systemctl cat inference-api ; ls /etc/inference",
               "EnvironmentFile has a typo (inferance.env). Fix the unit, then: systemctl daemon-reload && systemctl enable --now inference-api"],
        explain="`journalctl -u inference-api` shows systemd failed to load the environment file: the unit says "
                "`inferance.env`, but the file is `inference.env`. After editing a unit you MUST run "
                "`systemctl daemon-reload`. `enable` makes it start at boot, and `--now` also starts it now.",
    ),
    dict(
        id="perms", topic="Permissions: chmod/chown/setgid",
        task="User `support` (group `analysts`) must be able to (1) run /opt/tools/report.sh and (2) create files in "
             "/srv/shared, and (3) new files in /srv/shared must automatically belong to group `analysts`. "
             "Don't make anything world-writable.",
        setup=r"""
id support >/dev/null 2>&1 || useradd -m -s /bin/bash support
getent group analysts >/dev/null || groupadd analysts
usermod -aG analysts support
mkdir -p /opt/tools /srv/shared
printf '#!/bin/bash\necho "report OK"\n' > /opt/tools/report.sh
chown root:root /opt/tools/report.sh; chmod 644 /opt/tools/report.sh
chown root:root /srv/shared; chmod 755 /srv/shared; rm -f /srv/shared/*
""",
        check=r"""
su - support -c '/opt/tools/report.sh' >/dev/null 2>&1 \
 && su - support -c 'touch /srv/shared/lab-check && stat -c %G /srv/shared/lab-check' 2>/dev/null | grep -qx analysts \
 && [ $(( 0$(stat -c %a /srv/shared) & 2 )) -eq 0 ] && rm -f /srv/shared/lab-check
""",
        hints=["File permissions and ownership: who owns these, and what bits are set?",
               "Check the mode of the script and the directory; check which group owns the directory.",
               "ls -l /opt/tools/report.sh ; ls -ld /srv/shared ; id support ; chmod / chgrp",
               "chmod 755 /opt/tools/report.sh ; chgrp analysts /srv/shared ; chmod 2775 /srv/shared  (the 2 = setgid)"],
        explain="The script was 644 (no execute bit), so: `chmod 755` (rwx r-x r-x). The directory was root:root 755, so "
                "the group couldn't write: `chgrp analysts /srv/shared` + `chmod 2775`. The leading 2 is the **setgid** "
                "bit on a directory: new files inherit the directory's group. Octal: r=4 w=2 x=1; special bits: "
                "4=setuid, 2=setgid, 1=sticky.",
    ),
    dict(
        id="text", topic="Text processing: grep / awk / sed",
        task="Analyse /var/log/app/access.log (fields: IP DATE METHOD PATH STATUS BYTES). Write your answers to "
             "/root/answers.txt, one per line: (1) the number of requests with status 500, (2) the IP with the "
             "most requests. (3) Also save the unique IPs, sorted, one per line, to /root/ips.txt. (4) Finally, in "
             "/etc/app/limits.conf change EVERY `timeout=<number>` to `timeout=30` using sed.",
        setup=r"""
mkdir -p /var/log/app /etc/app
python3 - <<'EOP'
import random
random.seed(42)
ips = ["10.0.0.%d" % i for i in (5, 7, 9, 12, 40)]
weights = [5, 30, 10, 3, 2]
paths = ["/v1/predict", "/healthz", "/v1/models", "/metrics"]
with open("/var/log/app/access.log", "w") as f:
    for i in range(400):
        ip = random.choices(ips, weights)[0]
        st = random.choices([200, 404, 500], [80, 8, 12])[0]
        f.write(f"{ip} 2026-12-12T10:{i%60:02d}:00Z GET {random.choice(paths)} {st} {random.randint(100,5000)}\n")
EOP
printf 'name=api\ntimeout=10\nretries=3\ntimeout=125\n# timeout=7 (old)\n' > /etc/app/limits.conf
rm -f /root/answers.txt /root/ips.txt
""",
        check=r"""
L=/var/log/app/access.log
a1=$(awk '$5==500' $L | wc -l); a2=$(awk '{print $1}' $L | sort | uniq -c | sort -rn | head -1 | awk '{print $2}')
[ "$(sed -n 1p /root/answers.txt | tr -d ' ')" = "$a1" ] && [ "$(sed -n 2p /root/answers.txt | tr -d ' ')" = "$a2" ] \
 && diff -q <(awk '{print $1}' $L | sort -u) /root/ips.txt >/dev/null \
 && ! grep -E 'timeout=[0-9]+$' /etc/app/limits.conf | grep -vq 'timeout=30$' && [ "$(grep -c 'timeout=30' /etc/app/limits.conf)" -ge 2 ]
""",
        hints=["Text tools: grep finds lines, awk picks columns, sort/uniq count, sed edits.",
               "Status is field 5 and IP is field 1. Count, then group and count.",
               "awk '$5==500' FILE | wc -l ; awk '{print $1}' FILE | sort | uniq -c | sort -rn | head -1 ; awk '{print $1}' FILE | sort -u > /root/ips.txt",
               "sed -E -i 's/timeout=[0-9]+/timeout=30/g' /etc/app/limits.conf  (needs -E for + ; or use [0-9]\\+ in basic regex)"],
        explain="`awk '$5==500'` filters on a column, and `sort | uniq -c | sort -rn` is the classic 'top N' pipeline. "
                "`sort -u` gives unique lines. In sed, `+` is literal in BASIC regex, so use `sed -E` (extended) for "
                "`[0-9]+`. That's a common screening question.",
    ),
    dict(
        id="regex", topic="Regular expressions",
        task="In /root/regex/ write ONE extended regex into pattern.txt that matches every line of good.txt and "
             "none of bad.txt (whole-line match: it's tested with `grep -Ex`). The lines are GPU node names.",
        setup=r"""
mkdir -p /root/regex && cd /root/regex
printf 'gpu-h100-node-01\ngpu-h100-node-12\ngpu-a100-node-07\ngpu-a100-node-99\n' > good.txt
printf 'gpu-h100-node-1\ngpu-v100-node-01\ncpu-h100-node-01\ngpu-h100-node-001\ngpu-H100-node-01\ngpu-a100-node-ab\n' > bad.txt
rm -f pattern.txt
""",
        check=r"""
cd /root/regex && P=$(head -1 pattern.txt) && [ -n "$P" ] \
 && [ "$(grep -Exc -- "$P" good.txt)" = 4 ] && [ "$(grep -Exc -- "$P" bad.txt)" = 0 ]
""",
        hints=["Regex building blocks: literal text, alternatives (a|b), character classes [0-9], counts {n}.",
               "What's the same in every good line? What varies, and how many characters is each varying part?",
               "Test as you go: grep -Ex 'gpu-(h|a)100-node-[0-9]+' good.txt bad.txt",
               "gpu-(h|a)100-node-[0-9]{2}   (exactly two digits; lowercase only)"],
        explain="`gpu-(h|a)100-node-[0-9]{2}` combines literal text, alternation `(h|a)`, a character class `[0-9]` and "
                "an exact count `{2}`. `-x` anchors the whole line (like ^...$). Know these: `.` any char, `*` 0+, `+` 1+, "
                "`?` 0/1, `^` start, `$` end, `[^...]` not-in-set.",
    ),
    dict(
        id="disk", topic="Disks: dd backup + read-only mounts",
        task="(1) Back up the 'disk' /srv/disk.img to /backup/disk.img with dd, without mounting it, and prove the "
             "copy is identical with sha256sum. (2) /root/mount-output.txt is a `mount` listing from a customer's "
             "node: write the TYPE of the filesystem mounted read-only into /root/answer-mount.txt.",
        setup=r"""
mkdir -p /backup; rm -f /backup/disk.img /root/answer-mount.txt
dd if=/dev/urandom of=/srv/disk.img bs=1M count=16 status=none && mkfs.ext4 -q -F /srv/disk.img
cat > /root/mount-output.txt <<'EOM'
/dev/nvme0n1p1 on / type ext4 (rw,relatime)
proc on /proc type proc (rw,nosuid,nodev,noexec,relatime)
tmpfs on /run type tmpfs (rw,nosuid,nodev,size=3276800k,mode=755)
/dev/nvme1n1 on /mnt/datasets type xfs (rw,noatime,attr2,inode64)
/dev/loop3 on /snap/core22/1380 type squashfs (ro,nodev,relatime,errors=continue)
tmpfs on /dev/shm type tmpfs (rw,nosuid,nodev)
EOM
""",
        check=r"""
[ -f /backup/disk.img ] && [ "$(sha256sum < /srv/disk.img)" = "$(sha256sum < /backup/disk.img)" ] \
 && grep -qix squashfs /root/answer-mount.txt
""",
        hints=["Block-level copy vs file-level copy; and how mount options show read-only.",
               "dd copies raw bytes from an input file/device to an output. In mount output, look inside the parentheses.",
               "dd if=/srv/disk.img of=/backup/disk.img bs=4M status=progress ; sha256sum /srv/disk.img /backup/disk.img ; grep '(ro' /root/mount-output.txt",
               "The squashfs line has (ro,...). echo squashfs > /root/answer-mount.txt"],
        explain="`dd if=SRC of=DST bs=4M` copies raw blocks, so the source doesn't need to be mounted (on a real disk: "
                "if=/dev/sdb). Matching sha256 sums prove an identical copy. In `mount` output, options are in "
                "parentheses: `ro` = read-only, `rw` = read-write. Same skill as spotting a read-only mount: scan for `ro`.",
    ),
    dict(
        id="files", topic="Files + FHS: rmdir vs rm -r",
        task="Clean up /srv/releases: remove the EMPTY directory v1 with the command made for empty directories, and "
             "remove v2 (which still has files) entirely. Then answer in /root/answer-fhs.txt: which of these is NOT an "
             "FHS directory: /srv /opt /data /var /media ?",
        setup=r"""
rm -rf /srv/releases; mkdir -p /srv/releases/v1 /srv/releases/v2/bin /srv/releases/v3
echo build > /srv/releases/v2/bin/app; echo keep > /srv/releases/v3/README; rm -f /root/answer-fhs.txt
""",
        check=r"""
[ ! -e /srv/releases/v1 ] && [ ! -e /srv/releases/v2 ] && [ -f /srv/releases/v3/README ] && grep -qx '/data' /root/answer-fhs.txt
""",
        hints=["Two different commands remove directories. One only works on empty ones.",
               "Try removing v2 with the empty-directory command first and read the error.",
               "rmdir /srv/releases/v1 ; rmdir /srv/releases/v2 (fails) ; rm -r /srv/releases/v2 ; echo ... > /root/answer-fhs.txt",
               "rmdir for empty, rm -r for non-empty. /data is not in the FHS."],
        explain="`rmdir` only removes EMPTY directories (safe by design), while `rm -r` removes a directory and "
                "everything in it (and `rm -rf` won't ask). FHS dirs: /bin /boot /dev /etc /home /lib /media /mnt /opt "
                "/proc /root /run /sbin /srv /tmp /usr /var. /data is a common convention but not FHS.",
    ),
    dict(
        id="kernel", topic="Kernel config + boot (GRUB)",
        task="Answer in /root/answer-kernel.txt, one per line: (1) the running kernel release, (2) the full path of "
             "the running kernel's config if it's compiled in, (3) the preemption setting found in that config "
             "(the CONFIG_PREEMPT* line that is =y, write the option name), (4) the two places GRUB's boot.img can live "
             "(write: MBR PBR).",
        setup=r"""
rm -f /root/answer-kernel.txt
""",
        check=r"""
f=/root/answer-kernel.txt
[ "$(sed -n 1p $f)" = "$(uname -r)" ] && [ "$(sed -n 2p $f)" = "/proc/config.gz" ] \
 && { [ ! -r /proc/config.gz ] || zcat /proc/config.gz | grep -Eq "^$(sed -n 3p $f)=y$"; } \
 && sed -n 4p $f | grep -qi mbr && sed -n 4p $f | grep -qi pbr
""",
        hints=["Kernel facts come from the kernel itself: uname and /proc.",
               "If the kernel was built with IKCONFIG_PROC, its config is exposed as a compressed file under /proc.",
               "uname -r ; ls /proc/config.gz ; zcat /proc/config.gz | grep -E '^CONFIG_PREEMPT'",
               "Line 3 is whichever CONFIG_PREEMPT... has =y (e.g. CONFIG_PREEMPT_VOLUNTARY). boot.img: MBR or partition boot record."],
        explain="`uname -r` = running kernel release. `/proc/config.gz` exists when built with CONFIG_IKCONFIG_PROC "
                "(else check /boot/config-$(uname -r)). Preemption models: none (server), voluntary, preemptible, "
                "fully preemptible/RT (CONFIG_PREEMPT_RT, real-time). GRUB on BIOS: boot.img (446 bytes) in the MBR or "
                "a partition boot record, then core.img; on UEFI the firmware loads grubx64.efi from the ESP.",
    ),
    dict(
        id="vim", topic="Editors: vim essentials",
        task="Using VIM (not nano), edit /root/vim-practice.txt: delete line 3, replace every 'colour' with 'color', then "
             "save and quit with a single command other than :wq.",
        setup=r"""
printf 'GPU fleet notes\nThe colour of the alert is red.\nDELETE THIS LINE\nAnother colour reference.\ncolour colour\n' > /root/vim-practice.txt
""",
        check=r"""
f=/root/vim-practice.txt
! grep -q 'DELETE THIS LINE' $f && ! grep -q colour $f && [ "$(grep -o color $f | wc -l)" -eq 4 ] && [ "$(wc -l < $f)" -eq 4 ]
""",
        hints=["Vim has modes: Normal (commands), Insert (typing), Command-line (:).",
               "Move to a line with its number + G; delete a line with dd; substitute with :%s/old/new/g",
               "vim /root/vim-practice.txt ; 3G ; dd ; :%s/colour/color/g ; then :x or ZZ",
               "3G dd   :%s/colour/color/g   ZZ"],
        explain="Normal-mode `3G` jumps to line 3 and `dd` deletes it. `:%s/colour/color/g` substitutes on all lines "
                "(%), all occurrences (g). Save+quit: `:wq`, `:x`, or `ZZ` (the last two only write if changed). `:q!` "
                "quits without saving.",
    ),
    dict(
        id="resources", topic="Processes + disk space",
        task="This node is slow and alerts say the root disk is filling. Find and stop the runaway process, and find "
             "and remove the huge file that's filling /var/log (it's a junk debug dump).",
        setup=r"""
nohup bash -c 'exec -a debug-collector yes > /dev/null' >/dev/null 2>&1 &
mkdir -p /var/log/debug && fallocate -l 400M /var/log/debug/core-dump.bin
""",
        check=r"""
! pgrep -f debug-collector >/dev/null && ! pgrep -x yes >/dev/null && [ ! -e /var/log/debug/core-dump.bin ]
""",
        hints=["Two classic resources: CPU (processes) and disk (files).",
               "Sort processes by CPU; find which directory is largest.",
               "top (press P, q to quit) or ps aux --sort=-%cpu | head ; kill <PID> ; df -h / ; du -sh /var/log/* | sort -h",
               "A `yes` process (renamed debug-collector) burns 100% CPU; /var/log/debug/core-dump.bin is 400M. kill it and rm the file."],
        explain="`ps aux --sort=-%cpu | head` or `top` shows the CPU hog, then `kill PID` (SIGTERM), or `kill -9` only if "
                "it ignores that. `df -h` shows which filesystem is full, and `du -sh /var/log/* | sort -h` finds which "
                "directory. Note: deleting a file a process still holds open doesn't free space until the process closes "
                "it (`lsof | grep deleted`).",
    ),
    dict(
        id="fleet-api", topic="Practical scripting: REST API + JSON (curl/jq)",
        task="A fleet API runs on this box at http://localhost:8088. `GET /machines` lists machines as JSON. "
             "`POST /machines/<id>/offline` takes one offline. Mark EVERY machine whose `healthy` is false offline, and "
             "no others. Use curl + jq (a loop is fine).",
        setup=r"""
mkdir -p /opt/fleet
cat > /opt/fleet/api.py <<'EOP'
import json, re
from http.server import BaseHTTPRequestHandler, HTTPServer
DB = "/var/lib/lab/fleet.json"
def load(): return json.load(open(DB))
def save(d): json.dump(d, open(DB, "w"))
class H(BaseHTTPRequestHandler):
    def _s(self, code, obj):
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write((json.dumps(obj) + "\n").encode())
    def do_GET(self):
        if self.path.rstrip("/") == "/machines": return self._s(200, load())
        self._s(404, {"error": "not found"})
    def do_POST(self):
        m = re.fullmatch(r"/machines/([\w-]+)/offline", self.path)
        if not m: return self._s(404, {"error": "not found"})
        d = load()
        for x in d:
            if x["id"] == m.group(1):
                x["state"] = "offline"; save(d); return self._s(200, x)
        self._s(404, {"error": "no such machine"})
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", 8088), H).serve_forever()
EOP
python3 - <<'EOJ'
import json, random
random.seed(7)
ms = [{"id": f"m-{i:03d}", "hostname": f"gpu-h100-{i:03d}", "healthy": random.random() > 0.25, "state": "production"} for i in range(1, 21)]
json.dump(ms, open("/var/lib/lab/fleet.json", "w"))
EOJ
cat > /etc/systemd/system/fleet-api.service <<'EOS'
[Unit]
Description=Lab fleet API
[Service]
ExecStart=/usr/bin/python3 /opt/fleet/api.py
Restart=always
[Install]
WantedBy=multi-user.target
EOS
systemctl daemon-reload; systemctl restart fleet-api; sleep 1
""",
        check=r"""
python3 - <<'EOC'
import json, sys
d = json.load(open("/var/lib/lab/fleet.json"))
ok = all((m["state"] == "offline") == (not m["healthy"]) for m in d)
sys.exit(0 if ok else 1)
EOC
""",
        hints=["APIs and JSON: fetch the list, filter it, act on each item.",
               "Look at the JSON first, then select the ids where healthy is false.",
               "curl -s localhost:8088/machines | jq '.[] | select(.healthy==false) | .id'",
               "for id in $(curl -s localhost:8088/machines | jq -r '.[] | select(.healthy==false) | .id'); do curl -s -X POST localhost:8088/machines/$id/offline; done"],
        explain="`jq '.[] | select(.healthy==false) | .id'` iterates the array, filters, and projects one field; `-r` "
                "prints raw strings for a shell loop. Also mention safety: dry-run first (echo the "
                "ids), rate-limit, check each response code, and log what you changed. The same shape fits 'drain these "
                "nodes' with kubectl and jq.",
    ),
    dict(
        id="slurm", topic="Slurm concepts: drained node, pending job",
        task="User `support` submitted a job on this one-node Slurm cluster, and it sits PENDING. Find out why "
             "(job reason + node drain reason). The platform team says the InfiniBand device problem from that drain "
             "reason has now been fixed on the node. Verify the device is present, return the node to service, and "
             "confirm the job completes.",
        setup=r"""
mkdir -p /etc/slurm /var/spool/slurmctld /var/spool/slurmd /var/log/slurm && chown slurm: /var/spool/slurmctld /var/log/slurm 2>/dev/null || true
[ -f /etc/munge/munge.key ] || (mungekey -c -f 2>/dev/null || dd if=/dev/urandom bs=1 count=1024 of=/etc/munge/munge.key status=none)
chown munge: /etc/munge/munge.key; chmod 400 /etc/munge/munge.key
CPUS=$(nproc)
cat > /etc/slurm/slurm.conf <<EOC
ClusterName=lab
SlurmctldHost=linux-lab
SlurmUser=slurm
AuthType=auth/munge
ProctrackType=proctrack/linuxproc
TaskPlugin=task/none
JobAcctGatherType=jobacct_gather/none
SelectType=select/cons_tres
SelectTypeParameters=CR_Core
MpiDefault=none
ReturnToService=0
StateSaveLocation=/var/spool/slurmctld
SlurmdSpoolDir=/var/spool/slurmd
SlurmctldLogFile=/var/log/slurm/slurmctld.log
SlurmdLogFile=/var/log/slurm/slurmd.log
NodeName=linux-lab CPUs=$CPUS State=UNKNOWN
PartitionName=gpu Nodes=linux-lab Default=YES MaxTime=INFINITE State=UP
EOC
printf 'CgroupPlugin=disabled\n' > /etc/slurm/cgroup.conf
id support >/dev/null 2>&1 || useradd -m -s /bin/bash support
systemctl restart munge slurmctld slurmd; sleep 3
scontrol update nodename=linux-lab state=resume >/dev/null 2>&1 || true
rmdir /dev/infiniband 2>/dev/null || true
scontrol update nodename=linux-lab state=drain reason="NHC: check_file_test: -e /dev/infiniband returned 1"
rm -f /home/support/train-*.out
su - support -c 'sbatch --job-name=train-rank0 --output=/home/support/train-%j.out --wrap "hostname; echo training step ok"' >/dev/null
mkdir -p /dev/infiniband
""",
        check=r"""
[ -z "$(squeue -h)" ] && ls /home/support/train-*.out >/dev/null 2>&1 && grep -q 'training step ok' /home/support/train-*.out \
 && ! sinfo -h -o '%T' | grep -qi drain
""",
        hints=["Batch scheduler layer: Slurm decides why a job waits, and it records why a node is out of service.",
               "Read the job's reason column, then the node's drain reason. Check the device path the reason mentions.",
               "squeue ; sinfo ; sinfo -R ; scontrol show node linux-lab ; ls -ld /dev/infiniband",
               "Node drained by NHC because /dev/infiniband was missing. It exists now, so: scontrol update nodename=linux-lab state=resume ; then squeue until the job finishes."],
        explain="`squeue` shows the job PENDING with a reason like `ReqNodeNotAvail` (or `Resources`). `sinfo -R` shows "
                "*why* the node is drained: `NHC: check_file_test: -e /dev/infiniband returned 1` means the node health "
                "check found no InfiniBand device, which is a platform/hardware issue. With Slurm on Kubernetes, the platform fixes the "
                "hardware, and a passing HPC Verification returns the node; here you resume it yourself with "
                "`scontrol update nodename=... state=resume`. Exit codes to know: 137/139/143 = 128 + SIGKILL/SIGSEGV/SIGTERM.",
    ),
]

BY_ID = {d["id"]: d for d in DRILLS}
