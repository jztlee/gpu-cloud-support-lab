#!/usr/bin/env bash
# FREE local lab: kind cluster in Docker Desktop + the same platform, customers and scenarios.
# Usage: scripts/local-up.sh        (re-run safe)    Tear down: scripts/local-down.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/.lab-state"
command -v kind >/dev/null || { echo "kind not installed: brew install kind"; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is not running: open Docker Desktop"; exit 1; }
if ! kind get clusters 2>/dev/null | grep -qx gpu-lab; then
  kind create cluster --config "$ROOT/local/kind-config.yaml" --wait 180s
fi
echo local > "$ROOT/.lab-state/target"
kubectl config view -o jsonpath='{.clusters[?(@.name=="kind-gpu-lab")].cluster.server}' > "$ROOT/.lab-state/cluster-endpoint"
kubectl config use-context kind-gpu-lab >/dev/null
"$ROOT/scripts/deploy-platform.sh"
echo "Local lab ready. Run: ./lab start"
