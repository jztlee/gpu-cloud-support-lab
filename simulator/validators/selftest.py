#!/usr/bin/env python3
"""INSTRUCTOR-ONLY end-to-end scenario self-test (contains remediations — spoilers).

For each scenario: restore baseline -> inject -> confirm the customer-facing
checks FAIL -> apply the reference fix -> confirm checks PASS -> restore baseline.
Does not touch learner progress (.lab-state/progress.json).

  python3 simulator/validators/selftest.py [scenario-id ...]
"""
import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.kube import kubectl, kjson, get, apply_obj, manifest_obj, ROOT  # noqa: E402
from engine import kube  # noqa: E402
from engine.cli import restore_baseline, iso, now  # noqa: E402
from scenarios.catalog import SCENARIOS, BY_ID, ATLAS, MERIDIAN, VECTOR, GPUSIM  # noqa: E402

LOG = ROOT / ".lab-state" / "selftest.json"


def manual_pipeline_run():
    name = f"selftest-{int(time.time())}"
    kubectl("create", "job", name, "--from=cronjob/etl-pipeline", "-n", "vector-research", check=False)


def fix(sid, data):
    k = kubectl
    if sid == "gpu-insufficient":
        k("scale", "deploy/llm-pretrain-workers", "-n", "atlas-ai", "--replicas=4")
    elif sid in ("wrong-gpu-model", "untolerated-taint"):
        apply_obj(manifest_obj(ATLAS, "Deployment", "llm-pretrain-workers"))
    elif sid == "gpu-not-advertised":
        k("patch", "cm", "nvidia-driver-config", "-n", "gpu-sim", "--type=merge",
          "-p", '{"data":{"nvmlLibraryVersion":"570.172.08","cudaVersion":"12.8"}}')
        k("rollout", "restart", "deploy/nvidia-device-plugin-sim", "-n", "gpu-sim")
    elif sid == "cordoned-nodes":
        k("uncordon", "gpu-h100-node-01", "gpu-h100-node-02")
    elif sid == "node-notready":
        kube.node_exec(data["node"], ["systemctl start kubelet"])
    elif sid == "gpu-quota":
        k("patch", "resourcequota", "atlas-compute-quota", "-n", "atlas-ai", "--type=merge",
          "-p", '{"spec":{"hard":{"requests.nvidia.com/gpu":"24"}}}')
    elif sid == "gpu-xid":
        k("cordon", data["node"])
        k("delete", "pods", "-n", "atlas-ai", "--field-selector", f"spec.nodeName={data['node']}", "--wait=false")
    elif sid in ("crashloop-config", "oomkilled"):
        apply_obj(manifest_obj(MERIDIAN, "ConfigMap", "inference-config"))
        k("rollout", "restart", "deploy/inference-api", "-n", "meridian-intelligence")
    elif sid in ("readiness-probe", "image-pull"):
        apply_obj(manifest_obj(MERIDIAN, "Deployment", "inference-api"))
    elif sid == "missing-secret":
        sec = get("secret", "inference-api-key", "meridian-intelligence")
        k("create", "secret", "generic", "inference-api-key-2026q4", "-n", "meridian-intelligence",
          f"--from-literal=api-key=rotated-{int(time.time())}")
    elif sid == "service-selector":
        apply_obj(manifest_obj(VECTOR, "Service", "feature-store"))
    elif sid == "netpol-dns":
        np = get("networkpolicy", "pipeline-egress-lockdown", "vector-research")
        np["spec"]["egress"].append({"to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                                             "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}}}],
                                     "ports": [{"port": 53, "protocol": "UDP"}, {"port": 53, "protocol": "TCP"}]})
        for f in ("resourceVersion", "uid", "creationTimestamp", "generation", "managedFields"):
            np["metadata"].pop(f, None)
        apply_obj(np)
    elif sid == "pvc-pending":
        k("delete", "pvc", "pipeline-scratch", "-n", "vector-research", "--wait=false")
        k("delete", "jobs", "-n", "vector-research", "-l", "app=etl-pipeline", "--wait=false", check=False)
        time.sleep(10)
        k("patch", "pvc", "pipeline-scratch", "-n", "vector-research", "--type=json",
          "-p", '[{"op":"remove","path":"/metadata/finalizers"}]', check=False)
        time.sleep(5)
        apply_obj({"apiVersion": "v1", "kind": "PersistentVolumeClaim",
                   "metadata": {"name": "pipeline-scratch", "namespace": "vector-research"},
                   "spec": {"accessModes": ["ReadWriteOnce"], "storageClassName": "gp3",
                            "resources": {"requests": {"storage": "1Gi"}}}})
    elif sid == "limitrange-max":
        apply_obj(manifest_obj(VECTOR, "LimitRange", "vector-defaults"))
        k("scale", "deploy/feature-store", "-n", "vector-research", "--replicas=0")
        k("scale", "deploy/feature-store", "-n", "vector-research", "--replicas=1")
    elif sid == "limitrange-default":
        apply_obj(manifest_obj(MERIDIAN, "Deployment", "inference-api"))
    elif sid == "lb-rogue-endpoint":
        k("delete", "deployment", "inference-api-canary", "-n", "meridian-intelligence")
    elif sid == "storage-affinity":
        k("scale", "deploy/feature-store", "-n", "vector-research", "--replicas=1")
    elif sid == "scrape-failure":
        apply_obj(manifest_obj(MERIDIAN, "ServiceMonitor", "inference-api"))
    elif sid == "liveness-probe":
        apply_obj(manifest_obj(MERIDIAN, "Deployment", "inference-api"))
    elif sid in ("target-port", "multi-layer"):
        apply_obj(manifest_obj(VECTOR, "Service", "feature-store"))
        apply_obj(manifest_obj(VECTOR, "NetworkPolicy", "feature-store-ingress"))
    elif sid == "coredns-outage":
        k("scale", "deployment", "coredns", "-n", "kube-system", "--replicas=2")
    elif sid == "tenant-isolation":
        k("delete", "rolebinding", "joint-project-access", "-n", "vector-research")
    elif sid == "gpu-util-anomaly":
        k("delete", "pod", data["pod"], "-n", "atlas-ai", "--wait=false")
    elif sid == "lifecycle-stalled":
        k("delete", "pod", "debug-notebook-7f9c", "-n", "atlas-ai")
    elif sid == "rbac-serviceaccount":
        apply_obj(manifest_obj(VECTOR, "RoleBinding", "pipeline-runner-config"))
    if BY_ID[sid]["customer"] == "Vector Research":
        time.sleep(5)
        manual_pipeline_run()


def poll(state, want_ok, timeout):
    sc = BY_ID[state["scenario"]]
    deadline = time.time() + timeout
    res = []
    while time.time() < deadline:
        try:
            res = sc["checks"](dict(state["data"]))
        except Exception as e:  # transient API errors
            res = [(False, "check error", str(e)[:120])]
        if all(r[0] for r in res) == want_ok:
            return True, res
        time.sleep(10)
    return False, res


def run(sid):
    t0 = time.time()
    out = {"scenario": sid, "started": iso(now())}
    if not restore_baseline(quiet=True):
        out["result"] = "BASELINE_FAILED"
        return out
    state = {"scenario": sid, "data": {}}
    BY_ID[sid]["inject"](state["data"])
    state["data"]["started_at"] = iso(now() - dt.timedelta(seconds=1))
    if BY_ID[sid]["customer"] == "Vector Research":
        time.sleep(5)
        manual_pipeline_run()
    broke, res_b = poll(state, False, 300)
    out["injected_failure_detected"] = broke
    out["checks_while_broken"] = [(r[0], r[1], r[2]) for r in res_b]
    # fresh window for the post-fix pipeline run
    state["data"]["started_at"] = iso(now())
    time.sleep(2)
    fix(sid, state["data"])
    fixed, res_f = poll(state, True, 420)
    out["fix_detected"] = fixed
    out["checks_after_fix"] = [(r[0], r[1], r[2]) for r in res_f]
    if BY_ID[sid].get("cleanup"):
        BY_ID[sid]["cleanup"](state["data"])
    out["reset_ok"] = restore_baseline({"scenario": sid, "data": state["data"]}, quiet=True)
    out["seconds"] = round(time.time() - t0)
    out["result"] = "PASS" if broke and fixed and out["reset_ok"] else "FAIL"
    return out


if __name__ == "__main__":
    ids = sys.argv[1:] or [s["id"] for s in SCENARIOS]
    results = json.loads(LOG.read_text()) if LOG.exists() else {}
    for sid in ids:
        r = run(sid)
        results[sid] = r
        LOG.write_text(json.dumps(results, indent=1))
        print(f"{r['result']:5} {sid:22} broke={r.get('injected_failure_detected')} fixed={r.get('fix_detected')} "
              f"reset={r.get('reset_ok')} {r.get('seconds')}s", flush=True)
        if r["result"] != "PASS":
            for label, rows in (("broken", r.get("checks_while_broken", [])), ("after fix", r.get("checks_after_fix", []))):
                for ok, l, d in rows:
                    print(f"      [{label}] {'ok ' if ok else 'BAD'} {l} ({d})", flush=True)
