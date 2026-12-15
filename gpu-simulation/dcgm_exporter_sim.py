#!/usr/bin/env python3
"""dcgm-exporter-sim  (SIMULATION — every metric here is synthetic)

Mimics the metric names of NVIDIA's dcgm-exporter so Prometheus/Grafana
queries look like the real thing, but values are generated:
  * a GPU is "busy" when the scheduler has allocated it to a Running pod on
    that simulated node (allocation is real Kubernetes state; utilisation is not);
  * faults and anomalies come from the `gpu-faults` ConfigMap in gpu-sim.
Every series carries simulated="true".
"""
import json
import math
import os
import random
import ssl
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://kubernetes.default.svc"
SA = "/var/run/secrets/kubernetes.io/serviceaccount"
INVENTORY = json.load(open(os.environ.get("INVENTORY_FILE", "/etc/gpu-sim/gpu-inventory.json")))
NS = os.environ.get("POD_NAMESPACE", "gpu-sim")


def api(path):
    token = open(f"{SA}/token").read()
    ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    req = urllib.request.Request(API + path)
    req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, context=ctx, timeout=5) as r:
        return json.loads(r.read())


def allocations():
    """{node: [(namespace, pod, gpus), ...]} for Running pods requesting GPUs."""
    out = {n: [] for n in INVENTORY}
    pods = api("/api/v1/pods?fieldSelector=status.phase=Running")["items"]
    for p in pods:
        node = p["spec"].get("nodeName")
        if node not in out:
            continue
        g = 0
        for c in p["spec"]["containers"]:
            g += int(c.get("resources", {}).get("limits", {}).get("nvidia.com/gpu", 0) or 0)
        if g:
            out[node].append((p["metadata"]["namespace"], p["metadata"]["name"], g))
    return out


def faults():
    try:
        cm = api(f"/api/v1/namespaces/{NS}/configmaps/gpu-faults")
        return json.loads(cm.get("data", {}).get("faults.json", "{}") or "{}")
    except Exception:
        return {}


def render():
    t = time.time()
    alloc = allocations()
    flt = faults()
    lines = []
    def m(name, help_, typ):
        lines.append(f"# HELP {name} {help_} (SIMULATED)")
        lines.append(f"# TYPE {name} {typ}")
    series = {k: [] for k in ["util", "fb_used", "fb_free", "temp", "power", "xid", "health", "alloc"]}
    for node, spec in INVENTORY.items():
        assigned = []
        for ns, pod, g in alloc[node]:
            assigned += [(ns, pod)] * g
        nf = flt.get(node, {})
        for gpu in range(spec["count"]):
            busy = gpu < len(assigned)
            ns, pod = assigned[gpu] if busy else ("", "")
            lbl = (f'gpu="{gpu}",UUID="GPU-sim-{node}-{gpu}",device="nvidia{gpu}",modelName="{spec["product"]}",'
                   f'Hostname="{node}",namespace="{ns}",pod="{pod}",simulated="true"')
            jitter = 3 * math.sin(t / 30 + gpu) + random.uniform(-1.5, 1.5)
            util = (92 + jitter) if busy else 0.0
            fb_used = (spec["memory_mib"] * 0.87 + 300 * math.sin(t / 60 + gpu)) if busy else 0.0
            temp = (71 + jitter) if busy else 34.0
            power = (640 + 20 * jitter) if busy else 70.0
            xid, health = 0, 1
            gf = nf.get(str(gpu)) or (flt.get("pods", {}).get(pod) if pod else None)
            if gf:
                xid = gf.get("xid", 0)
                health = 0 if gf.get("health") in ("degraded", "failed") else 1
                if gf.get("health") == "failed":
                    util, fb_used, power = 0.0, 0.0, 0.0
                if "util" in gf:          # utilisation anomaly injection
                    util = float(gf["util"])
                if "temp" in gf:
                    temp = float(gf["temp"])
            series["util"].append((lbl, util))
            series["fb_used"].append((lbl, max(fb_used, 0)))
            series["fb_free"].append((lbl, spec["memory_mib"] - max(fb_used, 0)))
            series["temp"].append((lbl, temp))
            series["power"].append((lbl, power))
            series["xid"].append((lbl, xid))
            series["health"].append((lbl, health))
            series["alloc"].append((lbl, 1 if busy else 0))
    meta = {
        "util": ("DCGM_FI_DEV_GPU_UTIL", "GPU utilization (in %).", "gauge"),
        "fb_used": ("DCGM_FI_DEV_FB_USED", "Framebuffer memory used (in MiB).", "gauge"),
        "fb_free": ("DCGM_FI_DEV_FB_FREE", "Framebuffer memory free (in MiB).", "gauge"),
        "temp": ("DCGM_FI_DEV_GPU_TEMP", "GPU temperature (in C).", "gauge"),
        "power": ("DCGM_FI_DEV_POWER_USAGE", "Power draw (in W).", "gauge"),
        "xid": ("DCGM_FI_DEV_XID_ERRORS", "Value of the last XID error encountered.", "gauge"),
        "health": ("lab_gpu_health", "1 = healthy, 0 = degraded/failed.", "gauge"),
        "alloc": ("lab_gpu_allocated", "1 if GPU is allocated to a running pod.", "gauge"),
    }
    for k, (name, h, typ) in meta.items():
        m(name, h, typ)
        lines += [f"{name}{{{l}}} {v:.2f}" for l, v in series[k]]
    return "\n".join(lines) + "\n"


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/metrics"):
            try:
                body, code = render().encode(), 200
            except Exception as e:
                body, code = f"error: {e}\n".encode(), 500
        elif self.path.startswith("/health"):
            body, code = b"ok\n", 200
        else:
            body, code = b"not found\n", 404
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("dcgm-exporter-sim listening on :9400 (SIMULATED METRICS)", flush=True)
    ThreadingHTTPServer(("", 9400), H).serve_forever()
