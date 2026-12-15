"""lab — GPU cloud support training CLI.

  lab start | status | next [--id ID] [--category TEXT] | ticket | hint | verify
      submit | reveal | reset | score | destroy | baseline | list
"""
import argparse
import datetime as dt
import json
import random
import re
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine import kube  # noqa: E402
from engine.kube import ROOT, STATE, kubectl, kjson, get  # noqa: E402
from scenarios.catalog import SCENARIOS, BY_ID, SLA  # noqa: E402
from validators import checks as c  # noqa: E402

PROGRESS = STATE / "progress.json"
KEYS = ROOT / "simulator" / "answer-keys"
ET = ZoneInfo("America/New_York")
B, G, R, Y, D, X = "\033[1m", "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[0m"
REPORT_SECTIONS = ["Customer-reported symptoms", "Business impact", "Investigation steps", "Evidence collected",
                   "Root cause", "Remediation", "Verification", "Preventive recommendations",
                   "Customer-facing resolution update", "Ownership (platform provider or customer)"]


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def et(t):
    return t.astimezone(ET).strftime("%Y-%m-%d %H:%M %Z")


def load():
    if PROGRESS.exists():
        return json.loads(PROGRESS.read_text())
    return {"counter": 0, "current": None, "history": []}


def save(p):
    STATE.mkdir(exist_ok=True)
    PROGRESS.write_text(json.dumps(p, indent=2))


def key(sid):
    return json.loads((KEYS / f"{sid}.json").read_text())


def show_checks(results):
    ok_all = True
    for ok, label, detail in results:
        ok_all &= bool(ok)
        print(f"  {G+'PASS'+X if ok else R+'FAIL'+X}  {label}  {D}({detail}){X}")
    return ok_all


# ---------------------------------------------------------------------------
# baseline
# ---------------------------------------------------------------------------
def baseline_checks():
    res = [c.nodes_ready(),
           c.deployment_healthy("gpu-sim", "nvidia-device-plugin-sim", 1, "GPU device plugin (sim) healthy"),
           c.gpu_capacity_advertised(["gpu-h100-node-01", "gpu-h100-node-02", "gpu-a100-node-01", "gpu-a100-node-02"]),
           c.gpu_workers_running(),
           c.deployment_healthy("atlas-ai", "eval-harness", 1, "Atlas eval-harness available"),
           c.deployment_healthy("atlas-ai", "checkpoint-sync", 1, "Atlas checkpoint-sync (real, EBS) available"),
           c.deployment_healthy("meridian-intelligence", "inference-api", 2, "Meridian inference-api available"),
           c.inference_api_works(attempts=3),
           c.deployment_healthy("vector-research", "feature-store", 1, "Vector feature store available"),
           c.feature_store_reachable()]
    return res


def restore_baseline(state=None, quiet=False):
    say = (lambda *a: None) if quiet else print
    say(f"{D}Restoring healthy baseline...{X}")
    if state:
        sc = BY_ID.get(state["scenario"])
        if sc and sc.get("cleanup"):
            sc["cleanup"](state.get("data", {}))
    # real workers: kubelet must be running; nodes schedulable
    for n in kjson("get", "nodes")["items"]:
        name = n["metadata"]["name"]
        kubectl("uncordon", name, check=False)
    # baseline manifests (injections were applied with kubectl apply => re-apply reverts them)
    kubectl("apply", "-f", str(ROOT / "kubernetes/platform/"))
    kubectl("apply", "-f", str(ROOT / "gpu-simulation/fake-gpu-nodes.yaml"))
    kubectl("apply", "-f", str(ROOT / "gpu-simulation/gpu-sim-components.yaml"))
    kubectl("apply", "-f", str(ROOT / "kubernetes/customers/"))
    kubectl("delete", "networkpolicy", "pipeline-egress-lockdown", "-n", "vector-research", "--ignore-not-found")
    for kind_, name, ns in [("rolebinding", "joint-project-access", "vector-research"),
                            ("deployment", "inference-api-canary", "meridian-intelligence"),
                            ("limitrange", "tenant-defaults", "meridian-intelligence")]:
        kubectl("delete", kind_, name, "-n", ns, "--ignore-not-found")
    kubectl("delete", "pod", "debug-notebook-7f9c", "-n", "atlas-ai", "--ignore-not-found", "--wait=false")
    for n in ("gpu-h100-node-01", "gpu-h100-node-02", "gpu-a100-node-01", "gpu-a100-node-02"):
        kubectl("label", "node", n, "node.gpu-cloud.lab/state=production", "node.gpu-cloud.lab/pending-state-",
                "--overwrite", check=False)
    kubectl("delete", "events", "-n", "default", "--field-selector", "involvedObject.kind=Node,source=lab-lifecycle-sim",
            "--ignore-not-found", check=False)
    kubectl("annotate", "node", "gpu-h100-node-02", "node.gpu-cloud.lab/cordonReason-", "lab.gpu-cloud/pending-since-",
            check=False)
    cd = get("deployment", "coredns", "kube-system")
    if cd and cd["spec"].get("replicas", 0) == 0:
        kubectl("scale", "deployment", "coredns", "-n", "kube-system", "--replicas=2")
    # device plugin must re-read its (restored) config
    dp = get("deployment", "nvidia-device-plugin-sim", "gpu-sim")
    if not dp or dp.get("status", {}).get("availableReplicas", 0) < 1:
        kubectl("delete", "pods", "-n", "gpu-sim", "-l", "app=nvidia-device-plugin-sim", "--wait=false", check=False)
    # pods stuck Pending/crashing from the old revision get replaced quickly
    for ns, sel in [("atlas-ai", "app=llm-pretrain"), ("meridian-intelligence", "app=inference-api")]:
        for p in kjson("get", "pods", "-n", ns, "-l", sel)["items"]:
            st = p["status"]
            waiting = any(cs.get("state", {}).get("waiting") for cs in st.get("containerStatuses", []))
            if st.get("phase") == "Pending" or waiting:
                kubectl("delete", "pod", p["metadata"]["name"], "-n", ns, "--wait=false", check=False)
    deadline = time.time() + 420
    while time.time() < deadline:
        res = baseline_checks()
        if all(r[0] for r in res):
            say(f"{G}Baseline healthy.{X}")
            return True
        time.sleep(10)
    say(f"{R}Baseline did not fully recover in time:{X}")
    show_checks(baseline_checks())
    return False


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------
def cmd_start(a):
    kube.verify_context()
    p = load()
    print(f"{B}GPU Cloud Support Lab{X}  — cluster context '{kube.CONTEXT}' verified "
          f"({(STATE / 'cluster-endpoint').read_text().strip()})")
    exp = STATE / "expires-at"
    if exp.exists():
        print(f"Environment auto-expires at {exp.read_text().strip()} UTC (reaper deletes nodes + cluster).")
    print("\nBaseline health:")
    ok = show_checks(baseline_checks())
    if not ok:
        print(f"\n{Y}Baseline not healthy. Run `lab reset` (or wait a minute if the cluster just came up).{X}")
    else:
        print(f"\n{G}Ready.{X} Run {B}lab next{X} to receive your first customer ticket.")
    save(p)


# Ticket intake fields follow common GPU-cloud support templates
# (org, cluster, region/zone, namespace, Low/Medium/High/Urgent priority). Values are lab fiction.
CLUSTER_NAME = "lab-gpu-01"
REGION_ZONE = "region-1 / region-1a"
PRIORITY = {"P1": "Urgent", "P2": "High", "P3": "Medium"}
ORG_IDS = {"Atlas AI": "atlas01", "Meridian Intelligence": "meridn01", "Vector Research": "vectr01"}
TICKET_NS = {"Atlas AI": "atlas-ai", "Meridian Intelligence": "meridian-intelligence",
             "Vector Research": "vector-research"}


def ticket_text(t):
    sc = BY_ID[t["scenario"]]
    opened = dt.datetime.fromisoformat(t["opened_at"].replace("Z", "+00:00"))
    began = dt.datetime.fromisoformat(t["began_at"].replace("Z", "+00:00"))
    return textwrap.dedent(f"""\
    ==========================================================================
    Ticket:        {t['ticket_id']}
    Customer:      {sc['customer']}   (Org ID: {ORG_IDS.get(sc['customer'].split(' (')[0], 'internal')})
    Cluster:       {CLUSTER_NAME}   Region/Zone: {REGION_ZONE}
    Namespace:     {TICKET_NS.get(sc['customer'].split(' (')[0], '(not stated)')}
    Priority:      {PRIORITY[sc['severity']]} ({sc['severity']})
    SLA target:    {SLA[sc['severity']]} minutes to mitigation
    Opened:        {et(opened)}
    Issue began:   ~{et(began)} (customer estimate)
    --------------------------------------------------------------------------
    Customer report:
    {textwrap.fill(sc['symptoms'], 74, subsequent_indent='    ')}

    Business impact:
    {textwrap.fill(sc['impact'], 74, subsequent_indent='    ')}

    Expected behavior:
    {textwrap.fill(sc['expected'], 74, subsequent_indent='    ')}

    Customer-provided evidence:
    {textwrap.fill(sc['evidence'], 74, subsequent_indent='    ')}
    ==========================================================================""")


def report_template(t):
    sc = BY_ID[t["scenario"]]
    s = [f"# Incident report — {t['ticket_id']} ({sc['customer']}, {sc['severity']})", "",
         f"_Opened {t['opened_at']}. Fill in every section, then run `lab submit`._", ""]
    prompts = {
        "Customer-reported symptoms": "What the customer saw, in their words.",
        "Business impact": "Who/what was affected and how badly.",
        "Investigation steps": "Numbered list of what you checked, in order, and why.",
        "Evidence collected": "Key command output / events / metrics (trimmed) that proved the cause.",
        "Root cause": "The actual cause, and the layer it lives in.",
        "Remediation": "Exactly what you changed, and the risk of that change.",
        "Verification": "How you proved the customer's expected behaviour is restored.",
        "Preventive recommendations": "What would stop this recurring or catch it sooner.",
        "Customer-facing resolution update": "The message you would post on the ticket.",
        "Ownership (platform provider or customer)": "Provider, customer, or shared, with reasoning; escalation needed?",
    }
    for sec in REPORT_SECTIONS:
        s += [f"## {sec}", f"<!-- {prompts[sec]} -->", "", ""]
    return "\n".join(s)


def cmd_next(a):
    kube.verify_context()
    p = load()
    if p["current"] and not a.force:
        print(f"{Y}Incident {p['current']['ticket_id']} is still open.{X} Submit it (`lab submit`), "
              f"or abandon it with `lab reset`.")
        return
    if not restore_baseline(p["current"]):
        print(f"{R}Not starting a new incident on an unhealthy baseline.{X}")
        return
    done = {h["scenario"] for h in p["history"]}
    pool = SCENARIOS
    if a.id:
        if a.id not in BY_ID:
            sys.exit(f"unknown scenario id. Known: {', '.join(BY_ID)}")
        pool = [BY_ID[a.id]]
    elif a.category:
        pool = [s for s in SCENARIOS if a.category.lower() in s["category"].lower()]
    fresh = [s for s in pool if s["id"] not in done] or pool
    top = min(s["priority"] for s in fresh)
    choice = random.choice([s for s in fresh if s["priority"] == top]) if not a.id else pool[0]
    p["counter"] += 1
    tid = f"INC-{p['counter']:04d}"
    began = now() - dt.timedelta(minutes=random.randint(6, 25))
    state = {"ticket_id": tid, "scenario": choice["id"], "data": {}, "hints": 0, "revealed": False,
             "began_at": iso(began), "guided": bool(getattr(a, "guided", False))}
    print(f"{D}Preparing incident...{X}")
    choice["inject"](state["data"])
    state["data"]["started_at"] = iso(now())
    state["opened_at"] = iso(now())
    p["current"] = state
    save(p)
    (ROOT / "tickets").mkdir(exist_ok=True)
    (ROOT / "tickets" / f"{tid}.md").write_text("```\n" + ticket_text(state) + "\n```\n")
    rp = ROOT / "incident-reports" / f"{tid}.md"
    rp.parent.mkdir(exist_ok=True)
    if not rp.exists():
        rp.write_text(report_template(state))
    print(ticket_text(state))
    if state["guided"]:
        print(f"\n{Y}GUIDED walkthrough{X}: not scored, so use hints freely and work through it step by step. "
              f"Afterwards run {B}lab redo{X} to solve the same scenario solo.")
    print(f"\nThe clock is running. Write your report in {B}incident-reports/{tid}.md{X}.")
    print("Commands: lab hint | lab verify | lab submit | lab reveal | lab status")


def need_current(p):
    if not p["current"]:
        sys.exit("No open incident. Run `lab next`.")
    return p["current"]


def cmd_ticket(a):
    print(ticket_text(need_current(load())))


def cmd_status(a):
    p = load()
    if not p["current"]:
        print("No open incident.")
    else:
        t = p["current"]
        sc = BY_ID[t["scenario"]]
        el = (now() - dt.datetime.fromisoformat(t["opened_at"].replace("Z", "+00:00"))).total_seconds() / 60
        sla = SLA[sc["severity"]]
        col = G if el < sla * 0.75 else (Y if el < sla else R)
        print(f"{t['ticket_id']}  {sc['customer']}  {sc['severity']}  elapsed {col}{el:.0f} min{X} / SLA {sla} min"
              f"  hints used {t['hints']}/4{'  (REVEALED)' if t['revealed'] else ''}{'  (GUIDED)' if t.get('guided') else ''}")
    exp = STATE / "expires-at"
    if exp.exists():
        print(f"Environment expires {exp.read_text().strip()} UTC")
    print(f"Completed incidents: {len(p['history'])}/{len(SCENARIOS)}")


def cmd_hint(a):
    p = load()
    t = need_current(p)
    hints = key(t["scenario"])["hints"]
    if t["hints"] >= len(hints):
        print("All hints used. `lab reveal` gives the full explanation (and marks the incident as revealed).")
        return
    level = t["hints"] + 1
    names = {1: "Layer to investigate", 2: "Evidence to gather", 3: "A relevant diagnostic command", 4: "Likely root cause"}
    print(f"{B}Hint {level}/4 — {names[level]}:{X}\n  {textwrap.fill(hints[level - 1], 90, subsequent_indent='  ')}")
    t["hints"] = level
    save(p)


def run_checks(t):
    sc = BY_ID[t["scenario"]]
    data = dict(t["data"])
    return sc["checks"](data)


def cmd_verify(a):
    p = load()
    t = need_current(p)
    print(f"Customer-facing verification for {t['ticket_id']}:")
    ok = show_checks(run_checks(t))
    print(f"\n{G+'Customer functionality restored.'+X if ok else Y+'Not resolved yet from the customer’s point of view.'+X}")
    if ok and not t.get("first_verified_at"):
        t["first_verified_at"] = iso(now())
        save(p)


def report_completeness(text):
    filled = {}
    for i, sec in enumerate(REPORT_SECTIONS):
        nxt = REPORT_SECTIONS[i + 1] if i + 1 < len(REPORT_SECTIONS) else None
        pat = re.escape(f"## {sec}") + r"(.*?)" + (re.escape(f"## {nxt}") if nxt else r"\Z")
        m = re.search(pat, text, re.S)
        body = re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S).strip() if m else ""
        filled[sec] = len(body) >= 30
    return filled


def cmd_submit(a):
    p = load()
    t = need_current(p)
    rp = ROOT / "incident-reports" / f"{t['ticket_id']}.md"
    filled = report_completeness(rp.read_text() if rp.exists() else "")
    missing = [s for s, ok in filled.items() if not ok]
    print(f"Validating environment for {t['ticket_id']}...")
    results = run_checks(t)
    ok = show_checks(results)
    if missing and not t.get("guided"):
        print(f"\n{Y}Report sections still empty:{X} " + ", ".join(missing))
        if not a.force:
            print("Fill them in incident-reports/ and submit again (or `lab submit --force`).")
            return
    if not ok and not a.force:
        print(f"\n{R}The customer's expected functionality is not restored, so the ticket cannot be closed.{X}")
        print("Keep investigating, or `lab submit --force` to close it as unresolved.")
        return
    opened = dt.datetime.fromisoformat(t["opened_at"].replace("Z", "+00:00"))
    ttr = (now() - opened).total_seconds() / 60
    sc = BY_ID[t["scenario"]]
    rec = {"ticket_id": t["ticket_id"], "scenario": t["scenario"], "category": sc["category"],
           "customer": sc["customer"], "severity": sc["severity"], "opened_at": t["opened_at"],
           "closed_at": iso(now()), "minutes": round(ttr, 1), "sla_minutes": SLA[sc["severity"]],
           "resolved": ok, "hints": t["hints"], "revealed": t["revealed"], "guided": t.get("guided", False),
           "auto": {"verification_15": 15 if ok else 0,
                    "report_sections_filled": f"{sum(filled.values())}/{len(filled)}"},
           "grade": None, "report": str(rp.relative_to(ROOT))}
    p["history"].append(rec)
    p["current"] = None
    save(p)
    print(f"\n{G}Submitted {t['ticket_id']}{X}: time to resolution {ttr:.0f} min (SLA {SLA[sc['severity']]} min), "
          f"hints {t['hints']}, {'REVEALED' if t['revealed'] else 'not revealed'}.")
    print(f"Verification of recovery: {rec['auto']['verification_15']}/15 (automatic).")
    print("For the full 100-point rubric (see incident-reports/README.md), have a teammate review your report.")
    print("Run `lab next` for the next incident (it restores the baseline first).")


def cmd_reveal(a):
    p = load()
    t = need_current(p)
    if not a.yes:
        ans = input("Reveal the full answer? This is recorded on the incident. [y/N] ")
        if ans.strip().lower() != "y":
            return
    k = key(t["scenario"])
    t["revealed"] = True
    save(p)
    print(f"{B}Root cause:{X}\n  {textwrap.fill(k['root_cause'], 90, subsequent_indent='  ')}\n")
    print(f"{B}Remediation:{X}")
    for s in k["remediation"]:
        print(f"  - {s}")
    print(f"\n{B}Verification:{X}\n  {k['verification']}\n\n{B}Ownership:{X} {k['ownership']}")


def cmd_reset(a):
    p = load()
    cur = p["current"]
    if cur:
        print(f"Abandoning {cur['ticket_id']} (recorded as abandoned).")
        sc = BY_ID[cur["scenario"]]
        p["history"].append({"ticket_id": cur["ticket_id"], "scenario": cur["scenario"], "category": sc["category"],
                             "customer": sc["customer"], "severity": sc["severity"], "opened_at": cur["opened_at"],
                             "closed_at": iso(now()), "resolved": False, "abandoned": True, "hints": cur["hints"],
                             "revealed": cur["revealed"], "grade": None})
        p["current"] = None
        save(p)
    restore_baseline(cur)


def cmd_score(a):
    p = load()
    if not p["history"]:
        print("No incidents completed yet.")
        return
    print(f"{'Ticket':9} {'Scenario':22} {'Category':26} {'Min':>5} {'SLA':>4} {'Res':>4} {'Hints':>5} {'Grade':>6}")
    cats = {}
    for h in p["history"]:
        g = h.get("grade") or {}
        total = g.get("total", "-")
        print(f"{h['ticket_id']:9} {h['scenario'][:22]:22} {h['category'][:26]:26} {str(h.get('minutes', '-')):>5} "
              f"{str(h.get('sla_minutes', '-')):>4} {'yes' if h.get('resolved') else 'no':>4} {h['hints']:>5} {str(total):>6}"
              f"{'  GUIDED' if h.get('guided') else ''}{'  revealed' if h.get('revealed') else ''}{'  abandoned' if h.get('abandoned') else ''}")
        cats.setdefault(h["category"], []).append(h)
    print("\nBy category:")
    for k_, v in cats.items():
        solo = sum(1 for x in v if x.get('resolved') and not x.get('guided') and not x.get('revealed'))
        print(f"  {k_:30} {sum(1 for x in v if x.get('resolved'))}/{len(v)} resolved, {solo} solo")
    untouched = sorted({s['category'] for s in SCENARIOS} - set(cats))
    if untouched:
        print("  Not yet practised: " + ", ".join(untouched))


def cmd_grade(a):
    """Instructor command: record a rubric grade for a submitted incident."""
    p = load()
    h = next((x for x in p["history"] if x["ticket_id"] == a.ticket), None)
    if not h:
        sys.exit("no such submitted ticket")
    parts = dict(root_cause=a.rca, methodology=a.method, remediation=a.remediation, verification=a.verification,
                 communication=a.comms, documentation=a.docs)
    h["grade"] = {**parts, "total": sum(parts.values()), "notes": a.notes or ""}
    save(p)
    print(f"Recorded {a.ticket}: {h['grade']['total']}/100")


def cmd_guided(a):
    """Mark the open incident as a guided walkthrough (not scored)."""
    p = load()
    t = need_current(p)
    t["guided"] = True
    save(p)
    print(f"{t['ticket_id']} is now a GUIDED walkthrough (not scored). When done: lab submit, then lab redo.")


def cmd_redo(a):
    """Re-run the most recent scenario solo, as a fresh ticket."""
    p = load()
    if p["current"]:
        sys.exit(f"{p['current']['ticket_id']} is still open. Submit it or `lab reset` first.")
    if not p["history"]:
        sys.exit("Nothing to redo yet.")
    a.id, a.category, a.force, a.guided = p["history"][-1]["scenario"], None, False, False
    print(f"{B}Solo attempt{X}: same scenario as {p['history'][-1]['ticket_id']}, fresh environment, no walkthrough.")
    cmd_next(a)


def cmd_list(a):
    p = load()
    done = {h["scenario"] for h in p["history"] if h.get("resolved")}
    for s in SCENARIOS:
        print(f"  {'✓' if s['id'] in done else ' '} P{s['priority']}  {s['id']:22} {s['category']:28} {s['customer']}")


def cmd_baseline(a):
    kube.verify_context()
    ok = show_checks(baseline_checks())
    sys.exit(0 if ok else 1)


def cmd_destroy(a):
    subprocess.call([str(ROOT / "scripts" / "down.sh")])


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "linux":
        from engine import linux
        return linux.main(sys.argv[2:])
    ap = argparse.ArgumentParser(prog="lab", description="GPU cloud support training CLI")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("start").set_defaults(f=cmd_start)
    sp.add_parser("status").set_defaults(f=cmd_status)
    n = sp.add_parser("next")
    n.add_argument("--id")
    n.add_argument("--category")
    n.add_argument("--force", action="store_true")
    n.add_argument("--guided", action="store_true", help="walkthrough mode (not scored)")
    n.set_defaults(f=cmd_next)
    sp.add_parser("guided", help="mark the open incident as a guided walkthrough").set_defaults(f=cmd_guided)
    sp.add_parser("redo", help="re-run the last scenario solo").set_defaults(f=cmd_redo)
    sp.add_parser("ticket").set_defaults(f=cmd_ticket)
    sp.add_parser("hint").set_defaults(f=cmd_hint)
    sp.add_parser("verify").set_defaults(f=cmd_verify)
    s = sp.add_parser("submit")
    s.add_argument("--force", action="store_true")
    s.set_defaults(f=cmd_submit)
    r = sp.add_parser("reveal")
    r.add_argument("--yes", action="store_true")
    r.set_defaults(f=cmd_reveal)
    sp.add_parser("reset").set_defaults(f=cmd_reset)
    sp.add_parser("score").set_defaults(f=cmd_score)
    sp.add_parser("list").set_defaults(f=cmd_list)
    sp.add_parser("baseline").set_defaults(f=cmd_baseline)
    sp.add_parser("destroy").set_defaults(f=cmd_destroy)
    g = sp.add_parser("grade", help=argparse.SUPPRESS)
    g.add_argument("ticket")
    for f_ in ("rca", "method", "remediation", "verification", "comms", "docs"):
        g.add_argument(f"--{f_}", type=int, required=True)
    g.add_argument("--notes")
    g.set_defaults(f=cmd_grade)
    a = ap.parse_args()
    try:
        a.f(a)
    except kube.GuardError as e:
        sys.exit(f"{R}SAFETY STOP:{X} {e}")


if __name__ == "__main__":
    main()
