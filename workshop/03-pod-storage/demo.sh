#!/usr/bin/env bash
# emptyDir vs PVC: write a file, delete both pods, recreate them, see which file survived.
# Run from the repo root: workshop/03-pod-storage/demo.sh
set -euo pipefail
cd "$(dirname "$0")"
NS=workshop

step() { echo; echo "== $*"; }

step "1. Create the PVC and both pods"
kubectl apply -f pvc.yaml -f pod-emptydir.yaml -f pod-pvc.yaml
kubectl -n $NS wait --for=condition=Ready pod/writer-emptydir pod/writer-pvc --timeout=120s

step "2. Each pod wrote one line"
for p in writer-emptydir writer-pvc; do echo "--- $p"; kubectl -n $NS exec $p -- cat /data/notes.txt; done

step "3. Delete both pods (the PVC stays)"
kubectl -n $NS delete pod writer-emptydir writer-pvc
kubectl -n $NS get pvc notes-pvc

step "4. Recreate both pods"
kubectl apply -f pod-emptydir.yaml -f pod-pvc.yaml
kubectl -n $NS wait --for=condition=Ready pod/writer-emptydir pod/writer-pvc --timeout=120s

step "5. emptyDir starts over with 1 line; the PVC pod has 2"
for p in writer-emptydir writer-pvc; do echo "--- $p"; kubectl -n $NS exec $p -- cat /data/notes.txt; done
