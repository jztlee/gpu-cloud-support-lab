"""`./lab linux ...`: Linux admin drills in a local Docker container (free, nothing on AWS).

  lab linux up            build + start the drill box (container: linux-lab)
  lab linux list          drills and your results
  lab linux start ID      set up a drill (add --guided for an unscored walkthrough)
  lab linux task|hint|check|reveal
  lab linux shell         open a root shell in the box
  lab linux reset         rebuild the box from scratch
"""
import datetime as dt
import json
import subprocess
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scenarios.linux_drills import DRILLS, BY_ID  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".lab-state" / "linux.json"
BOX = "linux-lab"
IMAGE = "gpu-lab/linux-lab:1"
B, G, R, Y, D, X = "\033[1m", "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[0m"


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {"current": None, "results": {}}


def save(s):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(s, indent=2))


def sh(cmd, check=False):
    return subprocess.run(["docker", "exec", BOX, "bash", "-c", cmd], capture_output=True, text=True, check=check)


def running():
    p = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", BOX], capture_output=True, text=True)
    return p.stdout.strip() == "true"


def up(rebuild=False):
    if rebuild:
        subprocess.run(["docker", "rm", "-f", BOX], capture_output=True)
    if running():
        return
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(ROOT / "local" / "linux-lab")], check=True)
    subprocess.run(["docker", "rm", "-f", BOX], capture_output=True)
    subprocess.run(["docker", "run", "-d", "--name", BOX, "--hostname", BOX, "--privileged", "--cgroupns=host",
                    "-v", "/sys/fs/cgroup:/sys/fs/cgroup:rw", "--tmpfs", "/run", "--tmpfs", "/run/lock", IMAGE],
                   check=True, capture_output=True)
    for _ in range(30):
        if sh("systemctl is-system-running 2>/dev/null | grep -Eq 'running|degraded'").returncode == 0:
            break
        subprocess.run(["sleep", "1"])
    sh("mkdir -p /var/lib/lab && chmod 700 /var/lib/lab")


def need():
    if not running():
        sys.exit("The drill box isn't running. Run: ./lab linux up")


def cur(s):
    if not s["current"]:
        sys.exit("No drill in progress. Run: ./lab linux list, then ./lab linux start <id>")
    return s["current"]


def main(argv):
    cmd = argv[0] if argv else "list"
    s = load()
    if cmd == "up":
        up()
        print(f"{G}Drill box ready.{X} Open a shell with: ./lab linux shell")
    elif cmd == "reset":
        up(rebuild=True)
        s["current"] = None
        save(s)
        print(f"{G}Drill box rebuilt from scratch.{X}")
    elif cmd == "list":
        for d in DRILLS:
            r = s["results"].get(d["id"], {})
            mark = f"{G}✓ solo{X}" if r.get("solo") else (f"{Y}✓ guided{X}" if r.get("guided") else "  ")
            print(f"  {mark:16} {d['id']:10} {d['topic']}")
    elif cmd == "start":
        if len(argv) < 2 or argv[1] not in BY_ID:
            sys.exit("Usage: ./lab linux start <id> [--guided]   (ids: " + ", ".join(BY_ID) + ")")
        need()
        d = BY_ID[argv[1]]
        p = sh("mkdir -p /var/lib/lab; " + d["setup"])
        if p.returncode != 0:
            print(f"{R}Setup had errors:{X} {p.stderr.strip()[:300]}")
        s["current"] = {"id": d["id"], "hints": 0, "revealed": False, "guided": "--guided" in argv,
                        "started": dt.datetime.now().isoformat(timespec="seconds")}
        save(s)
        print(f"{B}Drill: {d['topic']}{X}{'  (GUIDED)' if '--guided' in argv else ''}\n")
        print(textwrap.fill(d["task"], 90))
        print(f"\nOpen the box: {B}./lab linux shell{X}   Check your work: {B}./lab linux check{X}   Stuck: ./lab linux hint")
    elif cmd == "task":
        d = BY_ID[cur(s)["id"]]
        print(f"{B}{d['topic']}{X}\n\n" + textwrap.fill(d["task"], 90))
    elif cmd == "hint":
        c = cur(s)
        d = BY_ID[c["id"]]
        if c["hints"] >= 4:
            print("All 4 hints used. `./lab linux reveal` shows the full explanation.")
            return
        c["hints"] += 1
        save(s)
        names = {1: "Layer", 2: "Evidence", 3: "Commands", 4: "Likely cause"}
        print(f"{B}Hint {c['hints']}/4 ({names[c['hints']]}):{X} {d['hints'][c['hints'] - 1]}")
    elif cmd == "check":
        need()
        c = cur(s)
        d = BY_ID[c["id"]]
        ok = sh(d["check"]).returncode == 0
        if ok:
            started = dt.datetime.fromisoformat(c["started"])
            mins = round((dt.datetime.now() - started).total_seconds() / 60, 1)
            r = s["results"].setdefault(d["id"], {})
            if c["guided"] or c["revealed"]:
                r["guided"] = True
            else:
                r["solo"] = True
                r["best_minutes"] = min(mins, r.get("best_minutes", 1e9))
            r["hints"] = c["hints"]
            s["current"] = None
            save(s)
            print(f"{G}PASS{X} {d['topic']}  ({mins} min, {c['hints']} hints)")
            print(f"\n{B}Why it works:{X} " + textwrap.fill(d["explain"], 90))
            if c["guided"]:
                print(f"\nNow do it solo: {B}./lab linux start {d['id']}{X}")
        else:
            print(f"{Y}Not yet.{X} The box isn't in the required state. Keep going, or `./lab linux hint`.")
    elif cmd == "reveal":
        c = cur(s)
        c["revealed"] = True
        save(s)
        d = BY_ID[c["id"]]
        print(f"{B}Explanation:{X} " + textwrap.fill(d["explain"], 90))
        print(f"\n{B}Commands:{X} {d['hints'][2]}\n{B}Fix:{X} {d['hints'][3]}")
    elif cmd == "shell":
        need()
        subprocess.call(["docker", "exec", "-it", "-e", "TERM=xterm-256color", BOX, "bash", "-l"])
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
