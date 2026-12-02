"""Incident scenario catalog.

!!! INSTRUCTOR-ONLY FILE — reading this spoils the exercises. !!!

Each scenario defines:
  ticket  -> what the customer reports (symptoms only)
  inject  -> the real change made to the cluster
  checks  -> customer-facing validators that must pass for resolution
  cleanup -> anything restore_baseline() would not undo on its own
Hints / root cause / remediation live in ../answer-keys/<id>.json.
"""
import datetime as dt
import json
import time

from engine import kube
from engine.kube import apply_obj, get, kjson, kubectl, manifest_obj
from validators import checks as c

ATLAS = "kubernetes/customers/atlas-ai.yaml"
MERIDIAN = "kubernetes/customers/meridian-intelligence.yaml"
VECTOR = "kubernetes/customers/vector-research.yaml"
GPUSIM = "gpu-simulation/gpu-sim-components.yaml"
H100_NODES = ["gpu-h100-node-01", "gpu-h100-node-02"]
ALL_GPU_NODES = H100_NODES + ["gpu-a100-node-01", "gpu-a100-node-02"]


def _trainer():
    return manifest_obj(ATLAS, "Deployment", "llm-pretrain-workers")


def _inference():
    return manifest_obj(MERIDIAN, "Deployment", "inference-api")


def _delete_pods(ns, selector):
    kubectl("delete", "pods", "-n", ns, "-l", selector, "--wait=false", check=False)


def _bump_template(obj, reason):
    obj["spec"]["template"]["metadata"].setdefault("annotations", {})["deploy.meridian.ai/revision"] = reason
    return obj


def _atlas_core(state):
    return [c.gpu_workers_running()]


def _meridian_core(state):
    return [c.deployment_healthy("meridian-intelligence", "inference-api", 2,
                                 "Meridian inference-api: all replicas updated and available"),
            c.inference_api_works()]


def _vector_core(state):
    return [c.deployment_healthy("vector-research", "feature-store", 1, "Vector feature store available"),
            c.pipeline_success_since(state["started_at"])]


# ---------------------------------------------------------------------------
# injections
# ---------------------------------------------------------------------------
def inj_gpu_insufficient(state):
    t = _trainer()
    t["spec"]["replicas"] = 5
    apply_obj(t)


def inj_wrong_gpu_model(state):
    t = _trainer()
    t["spec"]["template"]["spec"]["nodeSelector"] = {"nvidia.com/gpu.product": "NVIDIA-H100-SXM5-80GB"}
    apply_obj(t)


def inj_untolerated_taint(state):
    t = _trainer()
    t["spec"]["template"]["spec"]["tolerations"] = [
        tol for tol in t["spec"]["template"]["spec"]["tolerations"] if tol["key"] != "gpu-cloud.lab/reserved-for"]
    t["spec"]["template"]["metadata"].setdefault("annotations", {})["helm.atlas.ai/chart"] = "atlas-train-2.4.0"
    apply_obj(t)


def inj_gpu_not_advertised(state):
    cm = manifest_obj(GPUSIM, "ConfigMap", "nvidia-driver-config")
    cm["data"]["nvmlLibraryVersion"] = "580.65.06"
    cm["data"]["cudaVersion"] = "13.0"
    apply_obj(cm)
    # wait until the healthy plugin pod is really gone, or it re-advertises GPUs while terminating
    kubectl("delete", "pods", "-n", "gpu-sim", "-l", "app=nvidia-device-plugin-sim", "--wait=true",
            "--timeout=90s", check=False)
    time.sleep(3)
    for n in ALL_GPU_NODES:  # kubelet stops advertising a resource once its plugin unregisters
        kubectl("patch", "node", n, "--subresource=status", "--type=merge",
                "-p", json.dumps({"status": {"capacity": {"nvidia.com/gpu": "0"}, "allocatable": {"nvidia.com/gpu": "0"}}}))
    _delete_pods("atlas-ai", "app=llm-pretrain")  # nightly job restart picks up the change


def inj_cordoned(state):
    for n in H100_NODES:
        kubectl("cordon", n)
    _delete_pods("atlas-ai", "app=llm-pretrain")  # evicted during the "maintenance"


def inj_node_notready(state):
    pods = kjson("get", "pods", "-n", "meridian-intelligence", "-l", "app=inference-api")["items"]
    node = next(p["spec"]["nodeName"] for p in pods if p["spec"].get("nodeName"))
    iid = kube.instance_id_for_node(node)
    state["node"], state["instance_id"] = node, iid
    kube.ssm_run(iid, ["systemctl stop kubelet"])


def cleanup_node_notready(state):
    iid = state.get("instance_id")
    if iid:
        try:
            kube.ssm_run(iid, ["systemctl start kubelet"])
        except Exception as e:  # noqa
            print(f"  ! could not restart kubelet via SSM: {e}")


def inj_gpu_quota(state):
    q = manifest_obj(ATLAS, "ResourceQuota", "atlas-compute-quota")
    q["spec"]["hard"]["requests.nvidia.com/gpu"] = "6"
    apply_obj(q)
    _delete_pods("atlas-ai", "app=llm-pretrain")


def inj_gpu_xid(state):
    pods = kjson("get", "pods", "-n", "atlas-ai", "-l", "app=llm-pretrain")["items"]
    node = next((p["spec"]["nodeName"] for p in pods if p["spec"].get("nodeName") in H100_NODES), H100_NODES[1])
    state["node"] = node
    cm = manifest_obj(GPUSIM, "ConfigMap", "gpu-faults")
    cm["data"]["faults.json"] = json.dumps({node: {"5": {"xid": 79, "health": "failed"},
                                                   "4": {"util": 41}, "6": {"util": 38}, "7": {"util": 44}}})
    apply_obj(cm)


def chk_gpu_xid(state):
    node = state["node"]
    n = get("node", node)
    isolated = n["spec"].get("unschedulable") or any(
        t["effect"] in ("NoSchedule", "NoExecute") and t["key"] not in ("lab.gpu-cloud/simulated", "nvidia.com/gpu")
        for t in n["spec"].get("taints", []))
    pods = kjson("get", "pods", "-n", "atlas-ai", "--field-selector", f"spec.nodeName={node}")["items"]
    pods = [p for p in pods if not p["metadata"].get("deletionTimestamp")]
    return [
        (bool(isolated), "Faulty hardware fenced off from new customer workloads", "fenced" if isolated else "still accepting work"),
        (not pods, "No Atlas workloads running on the affected hardware", f"{len(pods)} Atlas pods still there"),
        c.gpu_workers_running(),
    ]


def inj_crashloop(state):
    cm = manifest_obj(MERIDIAN, "ConfigMap", "inference-config")
    cm["data"]["MODEL_NAME"] = "sentiment-v4"
    cm["data"]["MODEL_PATH"] = "/models/sentiment-v4.json"
    apply_obj(cm)
    apply_obj(_bump_template(_inference(), "v4.0.0"))


def inj_oom(state):
    cm = manifest_obj(MERIDIAN, "ConfigMap", "inference-config")
    cm["data"]["MODEL_CACHE_MB"] = "320"
    apply_obj(cm)
    apply_obj(_bump_template(_inference(), "v3.3.0-perf"))


def inj_readiness(state):
    d = _bump_template(_inference(), "v3.2.1")
    d["spec"]["template"]["spec"]["containers"][0]["readinessProbe"]["httpGet"]["path"] = "/ready"
    apply_obj(d)
    time.sleep(3)
    _delete_pods("meridian-intelligence", "app=inference-api")


def inj_missing_secret(state):
    d = _bump_template(_inference(), "v3.2.2-keyrotation")
    d["spec"]["template"]["spec"]["containers"][0]["env"][0]["valueFrom"]["secretKeyRef"]["name"] = "inference-api-key-2026q4"
    apply_obj(d)


def inj_image_pull(state):
    d = _bump_template(_inference(), "v3.2.3")
    d["spec"]["template"]["spec"]["containers"][0]["image"] = "public.ecr.aws/docker/library/python:3.12-slim-bookworn"
    apply_obj(d)


def inj_service_selector(state):
    s = manifest_obj(VECTOR, "Service", "feature-store")
    s["spec"]["selector"] = {"app": "feature-store", "tier": "cache"}
    apply_obj(s)


def inj_netpol_dns(state):
    np = {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": "pipeline-egress-lockdown", "namespace": "vector-research",
                     "annotations": {"security.vector.ai/ticket": "SEC-1187 restrict pipeline egress"}},
        "spec": {"podSelector": {"matchLabels": {"app": "etl-pipeline"}}, "policyTypes": ["Egress"],
                 "egress": [
                     {"to": [{"podSelector": {"matchLabels": {"app": "feature-store"}}}],
                      "ports": [{"port": 6379, "protocol": "TCP"}]},
                     {"ports": [{"port": 443, "protocol": "TCP"}]}]}}
    apply_obj(np)


def cleanup_netpol_dns(state):
    kubectl("delete", "networkpolicy", "pipeline-egress-lockdown", "-n", "vector-research", "--ignore-not-found")


def inj_pvc_pending(state):
    pvc = {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
           "metadata": {"name": "pipeline-scratch", "namespace": "vector-research"},
           "spec": {"accessModes": ["ReadWriteOnce"], "storageClassName": "gp3-fast",
                    "resources": {"requests": {"storage": "1Gi"}}}}
    apply_obj(pvc)
    cj = manifest_obj(VECTOR, "CronJob", "etl-pipeline")
    vols = cj["spec"]["jobTemplate"]["spec"]["template"]["spec"]["volumes"]
    for v in vols:
        if v["name"] == "scratch":
            v.pop("emptyDir", None)
            v["persistentVolumeClaim"] = {"claimName": "pipeline-scratch"}
    apply_obj(cj)


def cleanup_pvc_pending(state):
    kubectl("delete", "jobs", "-n", "vector-research", "-l", "app=etl-pipeline", "--wait=false", check=False)
    kubectl("delete", "pvc", "pipeline-scratch", "-n", "vector-research", "--ignore-not-found", "--wait=false")


def inj_rbac(state):
    kubectl("delete", "rolebinding", "pipeline-runner-config", "-n", "vector-research")


# ---------------------------------------------------------------------------
# catalog
# ---------------------------------------------------------------------------
SCENARIOS = [
    dict(id="gpu-insufficient", priority=1, category="GPU scheduling", customer="Atlas AI", severity="P1",
         inject=inj_gpu_insufficient, checks=_atlas_core,
         symptoms="We scaled our 7B pre-training run from 2 to 5 workers (4x H100 each) for the final phase. "
                  "Only some workers start; the rest have sat in Pending for 15+ minutes. Your Grafana fleet "
                  "dashboard shows 14+ free GPUs, so capacity is clearly there. Is the scheduler broken?",
         impact="Final-phase training cannot start; every hour delayed pushes our model release.",
         expected="All requested training workers scheduled and running.",
         evidence="`kubectl get deploy llm-pretrain-workers -n atlas-ai` shows READY 4/5 (customer screenshot).",
         ),
    dict(id="wrong-gpu-model", priority=1, category="GPU scheduling", customer="Atlas AI", severity="P1",
         inject=inj_wrong_gpu_model, checks=_atlas_core,
         symptoms="We migrated our training manifests from our previous GPU provider this morning. Since the "
                  "redeploy none of our training workers will start. Your platform shows plenty of H100 nodes.",
         impact="Production training pipeline completely blocked.",
         expected="Training workers running on H100 nodes.",
         evidence="All llm-pretrain-workers pods in Pending in namespace atlas-ai.",
         ),
    dict(id="untolerated-taint", priority=1, category="GPU scheduling", customer="Atlas AI", severity="P1",
         inject=inj_untolerated_taint, checks=_atlas_core,
         symptoms="After upgrading our internal training Helm chart to 2.4.0 our workers are stuck Pending. "
                  "Nothing in the GPU request changed. We suspect your H100 nodes are unhealthy.",
         impact="Training stopped; 16 H100s reserved for us are idle.",
         expected="Training workers scheduled on our H100 capacity.",
         evidence="Helm upgrade completed successfully at the time shown above.",
         ),
    dict(id="gpu-not-advertised", priority=1, category="GPU node management", customer="Atlas AI", severity="P1",
         inject=inj_gpu_not_advertised, checks=lambda s: [
             c.deployment_healthy("gpu-sim", "nvidia-device-plugin-sim", 1, "GPU device management healthy on GPU nodes"),
             c.gpu_capacity_advertised(ALL_GPU_NODES), c.gpu_workers_running()],
         symptoms="Our nightly training restart failed. Workers are Pending with 'Insufficient nvidia.com/gpu' even "
                  "though we are the only tenant on these H100 nodes and nothing else is running there. "
                  "Our eval job that was already running is still fine.",
         impact="All new GPU work blocked across our account.",
         expected="New GPU pods schedule on our reserved nodes.",
         evidence="FailedScheduling: 0/8 nodes are available: ... Insufficient nvidia.com/gpu (customer paste).",
         ),
    dict(id="cordoned-nodes", priority=1, category="GPU node management", customer="Atlas AI", severity="P1",
         inject=inj_cordoned, checks=_atlas_core,
         symptoms="Your maintenance notice MW-2291 said GPU node maintenance would finish two hours ago. "
                  "Our training workers were evicted during the window and have not come back since.",
         impact="Training down for 2+ hours past the announced window.",
         expected="Workers resume on our H100 nodes after maintenance.",
         evidence="Maintenance notice MW-2291: 'H100 node pool firmware update, 06:00-08:00 ET'.",
         ),
    dict(id="node-notready", priority=1, category="Node management / Linux", customer="Meridian Intelligence",
         severity="P2", inject=inj_node_notready, cleanup=cleanup_node_notready,
         checks=lambda s: [c.nodes_ready()] + _meridian_core(s) + [
             c.deployment_healthy("vector-research", "feature-store", 1, "Vector feature store available")],
         symptoms="We saw a burst of errors a few minutes ago and one of our inference-api replicas no longer "
                  "looks healthy. Our dashboards show one fewer node reporting metrics. Other tenants on the cluster "
                  "may be affected too.",
         impact="Reduced inference capacity; risk of full outage if another pod is lost.",
         expected="Both inference replicas healthy on healthy nodes.",
         evidence="Error spike started at the time shown above.",
         ),
    dict(id="gpu-quota", priority=1, category="GPU scheduling", customer="Atlas AI", severity="P2",
         inject=inj_gpu_quota, checks=_atlas_core,
         symptoms="Only one of our two training workers comes up after this morning's restart. Strangely there is "
                  "no Pending pod for the second worker at all; it simply doesn't exist. Our tenant admin did a "
                  "'cost governance' review yesterday.",
         impact="Training running at half throughput.",
         expected="Both training workers running.",
         evidence="`kubectl get pods -n atlas-ai -l app=llm-pretrain` shows one pod.",
         ),
    dict(id="gpu-xid", priority=1, category="GPU hardware health", customer="Atlas AI", severity="P1",
         inject=inj_gpu_xid, checks=chk_gpu_xid,
         symptoms="Step time on our training run doubled about 20 minutes ago and rank 5 on one worker logs "
                  "'NCCL WARN Cuda failure: unspecified launch failure'. Pods are all Running and nothing changed "
                  "on our side. Please investigate your hardware.",
         impact="Training throughput halved; risk of losing the run.",
         expected="Training runs at full speed on healthy GPUs.",
         evidence="NCCL error excerpt from rank 5 (above). All pods show Running.",
         ),
    dict(id="crashloop-config", priority=2, category="Workload troubleshooting", customer="Meridian Intelligence",
         severity="P2", inject=inj_crashloop, checks=_meridian_core,
         symptoms="We rolled out sentiment model v4 an hour ago. The deployment never completes, our capacity is "
                  "halved, and one pod keeps restarting.",
         impact="Half capacity during peak traffic; v4 launch blocked.",
         expected="inference-api fully rolled out with all replicas serving.",
         evidence="kubectl rollout status hangs at 'Waiting for deployment ... 1 of 2 updated replicas are available'.",
         ),
    dict(id="oomkilled", priority=2, category="Workload troubleshooting", customer="Meridian Intelligence",
         severity="P2", inject=inj_oom, checks=_meridian_core,
         symptoms="We applied a performance tuning change to warm a bigger cache. The new pod restarts every few "
                  "seconds and the rollout is stuck.",
         impact="Degraded capacity; latency rising.",
         expected="New revision fully rolled out and stable.",
         evidence="Pod restart counter increasing in our dashboard.",
         ),
    dict(id="readiness-probe", priority=2, category="Workload troubleshooting", customer="Meridian Intelligence",
         severity="P1", inject=inj_readiness, checks=_meridian_core,
         symptoms="Our inference API is completely down after a minor release (v3.2.1). Pods are Running and their "
                  "logs look healthy, but every client request fails.",
         impact="Full outage of the paid inference API.",
         expected="API serving predictions.",
         evidence="Clients receive connection errors from http://inference-api.meridian-intelligence.",
         ),
    dict(id="missing-secret", priority=2, category="Workload troubleshooting", customer="Meridian Intelligence",
         severity="P2", inject=inj_missing_secret, checks=_meridian_core,
         symptoms="Our security team rotated API keys this quarter and we redeployed. The new pod never starts; "
                  "it's not crashing, it just never runs.",
         impact="Half capacity; key rotation compliance deadline today.",
         expected="New revision running with the rotated key.",
         evidence="Rollout stuck at 1 of 2 updated replicas.",
         ),
    dict(id="image-pull", priority=2, category="Workload troubleshooting", customer="Meridian Intelligence",
         severity="P3", inject=inj_image_pull, checks=_meridian_core,
         symptoms="Our base image bump (v3.2.3) won't roll out. One pod has been in a waiting state for a long time. "
                  "Is your registry access broken?",
         impact="Running on half capacity; release blocked.",
         expected="New revision rolled out.",
         evidence="Deployment shows 1/2 updated replicas available.",
         ),
    dict(id="service-selector", priority=3, category="Networking", customer="Vector Research", severity="P2",
         inject=inj_service_selector, checks=lambda s: [c.feature_store_reachable()] + _vector_core(s),
         symptoms="Our ETL pipeline started failing on every run. The feature-store pod is Running and Ready and "
                  "its logs look fine. We think your cluster networking is dropping traffic.",
         impact="Feature freshness SLA for our ML models breached.",
         expected="ETL runs succeed every 2 minutes.",
         evidence="Pipeline step 'connect' failing since the time above.",
         ),
    dict(id="netpol-dns", priority=3, category="Networking", customer="Vector Research", severity="P1",
         inject=inj_netpol_dns, cleanup=cleanup_netpol_dns, checks=_vector_core,
         symptoms="URGENT: DNS on your platform appears to be down for us. Our pipeline cannot resolve our own "
                  "feature-store service name. Please escalate to your network team immediately.",
         impact="All data pipelines down.",
         expected="Pipeline resolves service names and completes.",
         evidence="Pipeline log: step 'dns' FAILED name resolution.",
         ),
    dict(id="pvc-pending", priority=3, category="Storage", customer="Vector Research", severity="P2",
         inject=inj_pvc_pending, cleanup=cleanup_pvc_pending, checks=_vector_core,
         symptoms="We added persistent scratch storage to our ETL job so run manifests survive. Since then the "
                  "pipeline never starts; pods just wait.",
         impact="Pipeline backlog growing.",
         expected="Pipeline runs with persistent scratch space.",
         evidence="Job pods in Pending.",
         ),
    dict(id="rbac-serviceaccount", priority=5, category="Identity / RBAC", customer="Vector Research",
         severity="P2", inject=inj_rbac, checks=_vector_core,
         symptoms="Our pipeline started failing right after our security team's quarterly access cleanup. "
                  "They say they only removed unused permissions.",
         impact="Data pipelines down.",
         expected="Pipeline runs succeed.",
         evidence="Pipeline log shows a failure in its first step.",
         ),
]

SLA = {"P1": 30, "P2": 120, "P3": 480}
BY_ID = {s["id"]: s for s in SCENARIOS}
