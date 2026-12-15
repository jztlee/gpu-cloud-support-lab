#!/usr/bin/env python3
"""Meridian Intelligence — sentiment inference API (CPU, real, functioning).

Endpoints: POST/GET /v1/predict  (header X-API-Key)   /healthz   /readyz   /metrics
Config (env): MODEL_NAME, MODEL_PATH (JSON artifact), MODEL_CACHE_MB, API_KEY, PORT
"""
import json, os, sys, time, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

MODEL_PATH = os.environ.get("MODEL_PATH", "")
MODEL_NAME = os.environ.get("MODEL_NAME", "unknown")
API_KEY = os.environ.get("API_KEY", "")
PORT = int(os.environ.get("PORT", "8080"))
CACHE_MB = int(os.environ.get("MODEL_CACHE_MB", "64"))

def log(level, msg, **kw):
    print(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "level": level,
                      "service": "inference-api", "model": MODEL_NAME, "msg": msg, **kw}), flush=True)

log("info", "starting inference-api", port=PORT, model_path=MODEL_PATH)
if not API_KEY:
    log("fatal", "API_KEY is not set; refusing to start unauthenticated")
    sys.exit(2)
try:
    model = json.load(open(MODEL_PATH))
except FileNotFoundError:
    log("fatal", "model artifact not found", path=MODEL_PATH)
    sys.exit(1)
except Exception as e:
    log("fatal", "could not load model artifact", path=MODEL_PATH, error=str(e))
    sys.exit(1)

# "Warm" the model: allocate and touch an embedding cache (real memory pressure).
log("info", "warming embedding cache", cache_mb=CACHE_MB)
CACHE = bytearray(CACHE_MB * 1024 * 1024)
for i in range(0, len(CACHE), 4096):
    CACHE[i] = 1
READY = {"ok": False}
def warmup():
    time.sleep(3)
    READY["ok"] = True
    log("info", "model ready", labels=list(model["weights"].keys()))
threading.Thread(target=warmup, daemon=True).start()

LOCK = threading.Lock()
STATS = {"req": {}, "lat_sum": 0.0, "lat_count": 0, "buckets": {0.005: 0, 0.01: 0, 0.025: 0, 0.05: 0, 0.1: 0, 0.25: 0, float("inf"): 0}}

def predict(text):
    score = 0.0
    for w in text.lower().split():
        score += model["weights"].get("positive", {}).get(w, 0) - model["weights"].get("negative", {}).get(w, 0)
    label = "positive" if score > 0 else "negative" if score < 0 else "neutral"
    return {"model": MODEL_NAME, "label": label, "score": round(score, 3)}

class H(BaseHTTPRequestHandler):
    def _send(self, code, obj, ctype="application/json"):
        body = obj if isinstance(obj, bytes) else (json.dumps(obj) + "\n").encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.end_headers(); self.wfile.write(body)

    def _record(self, code, t0):
        dt = time.time() - t0
        with LOCK:
            STATS["req"][code] = STATS["req"].get(code, 0) + 1
            STATS["lat_sum"] += dt; STATS["lat_count"] += 1
            for b in STATS["buckets"]:
                if dt <= b: STATS["buckets"][b] += 1

    def handle_predict(self, text):
        t0 = time.time()
        if self.headers.get("X-API-Key") != API_KEY:
            self._send(401, {"error": "invalid or missing API key"}); self._record(401, t0); return
        if not READY["ok"]:
            self._send(503, {"error": "model warming up"}); self._record(503, t0); return
        self._send(200, predict(text)); self._record(200, t0)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/healthz":
            self._send(200, {"status": "alive"})
        elif u.path == "/readyz":
            self._send(200 if READY["ok"] else 503, {"ready": READY["ok"]})
        elif u.path == "/v1/predict":
            self.handle_predict(parse_qs(u.query).get("text", [""])[0])
        elif u.path == "/metrics":
            with LOCK:
                out = ["# TYPE inference_requests_total counter"]
                out += [f'inference_requests_total{{code="{c}"}} {n}' for c, n in STATS["req"].items()]
                out.append("# TYPE inference_request_duration_seconds histogram")
                cum = 0
                for b, n in sorted(STATS["buckets"].items()):
                    le = "+Inf" if b == float("inf") else str(b)
                    out.append(f'inference_request_duration_seconds_bucket{{le="{le}"}} {n}')
                out.append(f"inference_request_duration_seconds_sum {STATS['lat_sum']}")
                out.append(f"inference_request_duration_seconds_count {STATS['lat_count']}")
                out.append(f"inference_model_ready {1 if READY['ok'] else 0}")
            self._send(200, ("\n".join(out) + "\n").encode(), "text/plain; version=0.0.4")
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if urlparse(self.path).path != "/v1/predict":
            return self._send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length", 0) or 0)
        try:
            text = json.loads(self.rfile.read(n) or b"{}").get("text", "")
        except Exception:
            return self._send(400, {"error": "body must be JSON {\"text\": ...}"})
        self.handle_predict(text)

    def log_message(self, fmt, *a):
        if "/healthz" in self.path or "/readyz" in self.path or "/metrics" in self.path:
            return
        log("info", "request", path=self.path.split("?")[0], client=self.client_address[0])

ThreadingHTTPServer(("", PORT), H).serve_forever()
