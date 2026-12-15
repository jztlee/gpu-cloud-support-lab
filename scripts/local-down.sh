#!/usr/bin/env bash
# Delete the local kind lab (only the cluster named gpu-lab). Costs nothing either way.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
kind delete cluster --name gpu-lab
rm -f "$ROOT/.lab-state/cluster-endpoint"
