"""Customer-facing health checks.

Each check returns (ok: bool, label: str, detail: str). Labels/details describe
the *customer-visible outcome* (e.g. "inference API answers /v1/predict"),
never the injected fault, so `lab verify` does not leak the root cause.
"""
import base64
import datetime as dt
import json

from engine.kube import kjson, kubectl, get


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _ts(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def deployment_healthy(ns, name, min_replicas=1, label=None):
    d = get("deployment", name, ns)
    label = label or f"{ns}/{name} fully available"
    if not d:
        return False, label, "workload not found"
    spec = d["spec"].get("replicas", 1)
    st = d.get("status", {})
    ok = (spec >= min_replicas and st.get("availableReplicas", 0) == spec and st.get("updatedReplicas", 0) == spec
          and st.get("readyReplicas", 0) == spec and st.get("observedGeneration", 0) >= d["metadata"]["generation"]
          and st.get("unavailableReplicas", 0) == 0)
    return ok, label, f"{st.get('availableReplicas', 0)}/{spec} available"


def no_pending_pods(ns, selector, label):
    pods = kjson("get", "pods", "-n", ns, "-l", selector)["items"]
    pending = [p["metadata"]["name"] for p in pods if p["status"].get("phase") == "Pending"
               and not p["metadata"].get("deletionTimestamp")]
    return not pending, label, f"{len(pending)} waiting to start" if pending else "all started"


def pods_running_count(ns, selector, n, label):
    pods = kjson("get", "pods", "-n", ns, "-l", selector)["items"]
    running = [p for p in pods if p["status"].get("phase") == "Running" and not p["metadata"].get("deletionTimestamp")]
    return len(running) >= n, label, f"{len(running)} running (expect >= {n})"


def gpu_workers_running(min_workers=2):
    """Atlas training: all workers scheduled and running, and at least min_workers of them."""
    d = get("deployment", "llm-pretrain-workers", "atlas-ai")
    pods = kjson("get", "pods", "-n", "atlas-ai", "-l", "app=llm-pretrain")["items"]
    running = [p for p in pods if p["status"].get("phase") == "Running" and not p["metadata"].get("deletionTimestamp")]
    pending = [p for p in pods if p["status"].get("phase") == "Pending" and not p["metadata"].get("deletionTimestamp")]
    want = d["spec"].get("replicas", 0) if d else 0
    gpus = 0
    if running:
        lim = running[0]["spec"]["containers"][0].get("resources", {}).get("limits", {})
        gpus = int(lim.get("nvidia.com/gpu", 0))
    ok = d is not None and want >= min_workers and len(running) == want and not pending and gpus >= 4
    return ok, "Atlas distributed training: all workers running on H100 capacity", \
        f"{len(running)}/{want} workers running, {len(pending)} waiting"


def probe_exec(cmd, timeout=40):
    pod = kjson("get", "pods", "-n", "lab-system", "-l", "app=lab-probe")["items"]
    pod = [p for p in pod if p["status"].get("phase") == "Running"]
    if not pod:
        return 1, "lab-probe not running"
    p = kubectl("exec", "-n", "lab-system", pod[0]["metadata"]["name"], "--", "sh", "-c", cmd, check=False, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).strip()


def inference_api_works(attempts=6):
    # use whatever Secret the deployment currently references (customers may legitimately rotate it)
    dep = get("deployment", "inference-api", "meridian-intelligence")
    ref = {"name": "inference-api-key", "key": "api-key"}
    try:
        for e in dep["spec"]["template"]["spec"]["containers"][0].get("env", []):
            if e["name"] == "API_KEY":
                ref = e["valueFrom"]["secretKeyRef"]
    except Exception:
        pass
    sec = get("secret", ref["name"], "meridian-intelligence")
    key = base64.b64decode(sec["data"][ref["key"]]).decode() if sec and ref["key"] in sec.get("data", {}) else "missing"
    url = "http://inference-api.meridian-intelligence.svc.cluster.local/v1/predict?text=great+fast+service"
    ok_count = 0
    out = ""
    for _ in range(attempts):
        rc, out = probe_exec(f"wget -q -T 4 -O - --header 'X-API-Key: {key}' '{url}'")
        if rc == 0 and '"label"' in out:
            ok_count += 1
    return ok_count == attempts, "Meridian inference API answers predictions reliably", \
        f"{ok_count}/{attempts} probe requests succeeded"


def pipeline_success_since(since_iso, label="Vector ETL pipeline completes successfully"):
    """A pipeline Job that STARTED after `since_iso` must have succeeded, and the newest finished one too."""
    jobs = kjson("get", "jobs", "-n", "vector-research", "-l", "app=etl-pipeline")
    items = jobs["items"] if jobs else []
    since = _ts(since_iso)
    recent = [j for j in items if j.get("status", {}).get("startTime") and _ts(j["status"]["startTime"]) > since]
    finished = [j for j in recent if j["status"].get("succeeded") or j["status"].get("failed")]
    if not finished:
        return False, label, "no pipeline run has finished since the check window opened (runs every 2 min)"
    newest = max(finished, key=lambda j: j["status"]["startTime"])
    ok = bool(newest["status"].get("succeeded"))
    return ok, label, f"latest run {newest['metadata']['name']}: {'succeeded' if ok else 'failed'}"


def feature_store_reachable():
    rc, out = probe_exec("echo PING | nc -w 3 feature-store.vector-research.svc.cluster.local 6379")
    return rc == 0 and "PONG" in out, "Vector feature store reachable on its Service", "PONG" if "PONG" in out else "no response"


def nodes_ready(real_only=True):
    nodes = kjson("get", "nodes")["items"]
    bad = []
    for n in nodes:
        if real_only and n["metadata"]["labels"].get("type") == "kwok":
            continue
        cond = {c["type"]: c["status"] for c in n["status"].get("conditions", [])}
        if cond.get("Ready") != "True":
            bad.append(n["metadata"]["name"])
    return not bad, "All real worker nodes Ready", f"NotReady: {', '.join(bad)}" if bad else "all Ready"


def gpu_capacity_advertised(nodes, per_node=8):
    bad = []
    for n in nodes:
        node = get("node", n)
        a = int((node or {}).get("status", {}).get("allocatable", {}).get("nvidia.com/gpu", "0"))
        if a < per_node:
            bad.append(f"{n}={a}")
    return not bad, "GPU capacity advertised to the scheduler on H100 nodes", ", ".join(bad) or "all advertising 8 GPUs"


def deployment_rolled_out_after(ns, name, since_iso):
    """Pods of the deployment were (re)created after `since_iso` — i.e. a change was actually rolled out."""
    pods = kjson("get", "pods", "-n", ns, "-l", f"app={name}")["items"]
    since = _ts(since_iso)
    fresh = [p for p in pods if _ts(p["metadata"]["creationTimestamp"]) > since]
    return bool(fresh), f"{ns}/{name} running a current revision", f"{len(fresh)} pods started during incident"


def no_restarts(ns, selector, label):
    pods = kjson("get", "pods", "-n", ns, "-l", selector)["items"]
    live = [p for p in pods if not p["metadata"].get("deletionTimestamp")]
    r = sum(cs.get("restartCount", 0) for p in live for cs in p["status"].get("containerStatuses", []))
    return r == 0 and bool(live), label, f"{r} restarts across {len(live)} pods"


def can_i(verb, resource, ns, group, user="lab-check@example"):
    p = kubectl("auth", "can-i", verb, resource, "-n", ns, f"--as={user}", f"--as-group={group}",
                "--as-group=system:authenticated", check=False)
    return p.stdout.strip() == "yes"
