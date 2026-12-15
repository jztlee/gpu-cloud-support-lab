#!/usr/bin/env python3
"""Vector Research — feature ETL pipeline step (real, functioning).

1. Reads its run configuration from the `pipeline-config` ConfigMap through the
   Kubernetes API using its own ServiceAccount (pipeline-runner).
2. Connects to the feature-store (Redis) Service by DNS name and writes a batch
   of features + a run marker.
3. Writes a run manifest to its scratch volume.
Exit 0 = success. Any failure exits non-zero with a log line explaining the step.
"""
import json, os, socket, ssl, sys, time, urllib.request, urllib.error

SA = "/var/run/secrets/kubernetes.io/serviceaccount"
NS = open(f"{SA}/namespace").read().strip() if os.path.exists(f"{SA}/namespace") else "vector-research"

def log(step, msg, **kw):
    print(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "step": step, "msg": msg, **kw}), flush=True)

def fail(step, msg, **kw):
    log(step, "FAILED: " + msg, **kw); sys.exit(1)

# 1) config via the Kubernetes API
try:
    token = open(f"{SA}/token").read()
    req = urllib.request.Request(f"https://kubernetes.default.svc/api/v1/namespaces/{NS}/configmaps/pipeline-config",
                                 headers={"Authorization": f"Bearer {token}"})
    cfg = json.loads(urllib.request.urlopen(req, context=ssl.create_default_context(cafile=f"{SA}/ca.crt"), timeout=10).read())["data"]
    log("config", "loaded pipeline-config", keys=sorted(cfg))
except urllib.error.HTTPError as e:
    fail("config", f"Kubernetes API returned HTTP {e.code}", body=e.read().decode()[:300])
except Exception as e:
    fail("config", "could not read pipeline-config", error=str(e))

host, port = cfg.get("featureStoreHost", "feature-store"), int(cfg.get("featureStorePort", "6379"))
batch = int(cfg.get("batchSize", "100"))

# 2) feature store
try:
    addr = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)[0][4][0]
    log("dns", "resolved feature store", host=host, address=addr)
except Exception as e:
    fail("dns", "name resolution failed", host=host, error=str(e))

def resp(*args):
    return ("*%d\r\n" % len(args) + "".join("$%d\r\n%s\r\n" % (len(str(a).encode()), a) for a in args)).encode()

try:
    s = socket.create_connection((addr, port), timeout=8)
    run_id = time.strftime("%Y%m%d%H%M%S")
    payload = b"".join(resp("HSET", f"features:{run_id}", f"f{i}", i * 0.5) for i in range(batch))
    payload += resp("INCR", "pipeline:runs") + resp("SET", "pipeline:last_success", run_id)
    s.sendall(payload)
    time.sleep(0.5)
    data = s.recv(65536).decode(errors="replace")
    s.close()
    if "-ERR" in data or "-MISCONF" in data or "-READONLY" in data:
        fail("write", "feature store rejected writes", reply=data[:200])
    log("write", "wrote feature batch", run_id=run_id, features=batch)
except socket.timeout:
    fail("connect", "timed out connecting to feature store", host=host, address=addr, port=port)
except ConnectionRefusedError:
    fail("connect", "connection refused by feature store", host=host, address=addr, port=port)
except OSError as e:
    fail("connect", "network error talking to feature store", error=str(e))

# 3) scratch manifest
try:
    os.makedirs("/scratch/runs", exist_ok=True)
    with open(f"/scratch/runs/{run_id}.json", "w") as f:
        json.dump({"run_id": run_id, "features": batch}, f)
    log("manifest", "wrote run manifest", path=f"/scratch/runs/{run_id}.json")
except Exception as e:
    fail("manifest", "could not write run manifest", error=str(e))
log("done", "pipeline run succeeded", run_id=run_id)
