"""kubectl / AWS wrappers with a hard guard against touching any other cluster.

Every call passes --context gpu-lab explicitly AND, before the first call,
verifies that context's API server equals the endpoint recorded by
scripts/up.sh (.lab-state/cluster-endpoint). Changing your current context
therefore can never redirect the simulator to another cluster.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".lab-state"
# Target: "aws" (EKS via scripts/up.sh) or "local" (kind via scripts/local-up.sh).
TARGET = (STATE / "target").read_text().strip() if (STATE / "target").exists() else "aws"
CONTEXT = "kind-gpu-lab" if TARGET == "local" else "gpu-lab"
CLUSTER_NAME = "gpu-lab"
_verified = False


class GuardError(SystemExit):
    pass


def _raw(args, input_=None, check=True, timeout=120):
    p = subprocess.run(args, input=input_, capture_output=True, text=True, timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:6])}... failed: {p.stderr.strip()[:500]}")
    return p


def verify_context():
    global _verified
    if _verified:
        return
    endpoint_file = STATE / "cluster-endpoint"
    if not endpoint_file.exists():
        raise GuardError("Lab cluster endpoint not recorded (.lab-state/cluster-endpoint). Has scripts/up.sh run?")
    expected = endpoint_file.read_text().strip()
    cfg = json.loads(_raw(["kubectl", "config", "view", "-o", "json"]).stdout)
    ctx = next((c for c in cfg.get("contexts", []) if c["name"] == CONTEXT), None)
    if not ctx:
        raise GuardError(f"kube context '{CONTEXT}' not found. Refusing to run.")
    cluster = next((c for c in cfg.get("clusters", []) if c["name"] == ctx["context"]["cluster"]), None)
    server = cluster["cluster"]["server"] if cluster else ""
    cluster_ok = (ctx["context"]["cluster"] == "kind-gpu-lab" if TARGET == "local"
                  else ctx["context"]["cluster"].endswith(f"cluster/{CLUSTER_NAME}"))
    if server != expected or not cluster_ok:
        raise GuardError(f"Context '{CONTEXT}' points at {server} ({ctx['context']['cluster']}), "
                         f"not the lab cluster {expected}. Refusing to run.")
    _verified = True


def kubectl(*args, input_=None, check=True, timeout=120):
    verify_context()
    return _raw(["kubectl", "--context", CONTEXT, *args], input_=input_, check=check, timeout=timeout)


def kjson(*args, check=True):
    p = kubectl(*args, "-o", "json", check=check)
    if p.returncode != 0:
        return None
    return json.loads(p.stdout)


def get(kind, name, ns=None):
    a = ["get", kind, name] + (["-n", ns] if ns else [])
    return kjson(*a, check=False)


def apply_obj(obj):
    return kubectl("apply", "-f", "-", input_=json.dumps(obj))


_MANIFEST_CACHE = {}


def load_manifest(path):
    """Render a YAML manifest file to a list of objects (kubectl does the YAML parsing)."""
    if path in _MANIFEST_CACHE:
        return json.loads(json.dumps(_MANIFEST_CACHE[path]))
    for attempt in range(3):
        p = kubectl("create", "--dry-run=client", "-o", "json", "-f", str(ROOT / path), check=attempt == 2)
        if p.returncode == 0 and p.stdout.strip():
            break
    # multi-document files come back as concatenated JSON objects
    objs, dec, i, txt = [], json.JSONDecoder(), 0, p.stdout
    while i < len(txt):
        while i < len(txt) and txt[i].isspace():
            i += 1
        if i >= len(txt):
            break
        o, i = dec.raw_decode(txt, i)
        objs.extend(o["items"] if o.get("kind") == "List" else [o])
    _MANIFEST_CACHE[path] = objs
    return json.loads(json.dumps(objs))


def manifest_obj(path, kind, name):
    for o in load_manifest(path):
        if o["kind"] == kind and o["metadata"]["name"] == name:
            for k in ("creationTimestamp",):
                o["metadata"].pop(k, None)
            o.pop("status", None)
            return o
    raise KeyError(f"{kind}/{name} not in {path}")


def aws(*args, check=True, timeout=120):
    env = dict(os.environ)
    env.setdefault("AWS_PROFILE", os.environ.get("LAB_AWS_PROFILE", "default"))
    env.setdefault("AWS_REGION", "us-east-1")
    p = subprocess.run(["aws", *args, "--output", "json"], capture_output=True, text=True, env=env, timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(f"aws {' '.join(args[:3])} failed: {p.stderr.strip()[:400]}")
    return json.loads(p.stdout) if p.stdout.strip() else {}


def node_exec(node_name, commands):
    """Run root shell commands on a REAL worker: `docker exec` for kind, SSM for EC2."""
    node = get("node", node_name)
    pid = node["spec"].get("providerID", "")
    if pid.startswith("kind://"):
        out = []
        for c in commands:
            p = _raw(["docker", "exec", node_name, "sh", "-c", c], check=True)
            out.append(p.stdout)
        return "".join(out)
    return ssm_run(instance_id_for_node(node_name), commands)


def instance_id_for_node(node_name):
    node = get("node", node_name)
    pid = node["spec"].get("providerID", "")  # aws:///us-east-1a/i-0123
    if not pid.startswith("aws://"):
        raise RuntimeError(f"{node_name} is not an EC2-backed node")
    return pid.rsplit("/", 1)[-1]


def ssm_run(instance_id, commands, wait=True):
    """Run shell commands on a REAL worker via SSM (used only for injecting/resetting Linux faults)."""
    r = aws("ssm", "send-command", "--instance-ids", instance_id, "--document-name", "AWS-RunShellScript",
            "--comment", "gpu-lab simulator", "--parameters", json.dumps({"commands": commands}))
    cid = r["Command"]["CommandId"]
    if not wait:
        return cid
    import time
    for _ in range(40):
        time.sleep(3)
        inv = aws("ssm", "get-command-invocation", "--command-id", cid, "--instance-id", instance_id, check=False)
        if inv and inv.get("Status") in ("Success", "Failed", "Cancelled", "TimedOut"):
            if inv["Status"] != "Success":
                raise RuntimeError(f"SSM command {inv['Status']}: {inv.get('StandardErrorContent', '')[:300]}")
            return inv.get("StandardOutputContent", "")
    raise RuntimeError("SSM command did not finish in time")
