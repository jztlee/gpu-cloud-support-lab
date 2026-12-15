#!/usr/bin/env python3
"""nvidia-device-plugin-sim  (SIMULATION — no real GPUs, no NVML)

On a real GPU node the NVIDIA device plugin (usually deployed by the GPU
Operator) talks to the driver through NVML, discovers GPUs, and registers the
extended resource `nvidia.com/gpu` with the kubelet, which then publishes it in
the Node's status.capacity / status.allocatable. If the plugin is not running
(or cannot initialise NVML), the kubelet stops advertising GPUs and new GPU
pods cannot schedule.

This simulator reproduces that contract at the API level for the KWOK nodes:
  * it "initialises NVML" by checking the driver/user-mode library versions
    from the nvidia-driver-config ConfigMap (env vars), exactly like the real
    failure mode `Failed to initialize NVML: Driver/library version mismatch`;
  * every RECONCILE_SECONDS it patches status.capacity/allocatable
    `nvidia.com/gpu` on each simulated node listed in the inventory.
"""
import json
import os
import ssl
import sys
import time
import urllib.request

API = "https://kubernetes.default.svc"
SA = "/var/run/secrets/kubernetes.io/serviceaccount"
INVENTORY = os.environ.get("INVENTORY_FILE", "/etc/gpu-sim/gpu-inventory.json")
RECONCILE = int(os.environ.get("RECONCILE_SECONDS", "15"))


def log(msg):
    print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), msg, flush=True)


def api(method, path, body=None, ctype="application/json"):
    token = open(f"{SA}/token").read()
    ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", ctype)
    with urllib.request.urlopen(req, context=ctx, timeout=10) as r:
        return json.loads(r.read() or b"{}")


def nvml_init():
    drv = os.environ.get("NVIDIA_DRIVER_VERSION", "")
    lib = os.environ.get("NVIDIA_NVML_LIBRARY_VERSION", "")
    log(f"I1201 nvidia-device-plugin-sim starting (driver={drv or 'unset'} nvml-lib={lib or 'unset'})")
    log("I1201 Loading NVML")
    if not drv or not lib:
        log("E1201 Failed to initialize NVML: could not load NVML library (libnvidia-ml.so.1 not found)")
        log("E1201 If this is a GPU node, did you install the NVIDIA driver and container toolkit?")
        return False
    if drv.split(".")[0] != lib.split(".")[0]:
        log(f"E1201 Failed to initialize NVML: Driver/library version mismatch")
        log(f"E1201 kernel module version {drv} does not match user-space NVML library {lib}")
        return False
    log("I1201 NVML initialized successfully")
    return True


def main():
    if not nvml_init():
        log("F1201 failed to start plugin: NVML init failed; exiting")
        sys.exit(1)
    inventory = json.load(open(INVENTORY))
    log(f"I1201 Discovered {sum(v['count'] for v in inventory.values())} devices across {len(inventory)} simulated nodes")
    log("I1201 Registered device plugin for 'nvidia.com/gpu' with Kubelet (simulated)")
    while True:
        for node, spec in inventory.items():
            count = str(spec["count"])
            patch = {"status": {"capacity": {"nvidia.com/gpu": count},
                                "allocatable": {"nvidia.com/gpu": count}}}
            try:
                api("PATCH", f"/api/v1/nodes/{node}/status", patch, "application/merge-patch+json")
            except Exception as e:  # node missing etc. — keep going like the real plugin
                log(f"W1201 could not update {node}: {e}")
        time.sleep(RECONCILE)


if __name__ == "__main__":
    main()
