#!/usr/bin/env bash
# Install everything inside the cluster. Idempotent: safe to re-run.
source "$(dirname "$0")/lib.sh"
check_context
KWOK_VERSION=v0.8.0
KPS_VERSION=94.2.2

log "waiting for real worker nodes"
k wait --for=condition=Ready node -l lab.gpu-cloud/node-kind=real-cpu-worker --timeout=600s

log "namespaces, storage class, probe, tenant RBAC"
k apply -f "$LAB_ROOT/kubernetes/platform/"
if [ "$LAB_TARGET" = local ]; then
  k apply -f "$LAB_ROOT/kubernetes/storage/local-gp3.yaml"
  k annotate storageclass standard storageclass.kubernetes.io/is-default-class=false --overwrite 2>/dev/null || true
  KPS_EXTRA=(-f "$LAB_ROOT/observability/local-overrides.yaml")
  MS_EXTRA=(--set "args={--kubelet-insecure-tls}")
else
  k apply -f "$LAB_ROOT/kubernetes/storage/aws-gp3.yaml"
  # EKS ships a non-encrypted gp2 class; make sure only gp3 is default
  k annotate storageclass gp2 storageclass.kubernetes.io/is-default-class=false --overwrite 2>/dev/null || true
  KPS_EXTRA=(); MS_EXTRA=()
fi

log "monitoring (kube-prometheus-stack $KPS_VERSION)"
if ! k -n monitoring get secret grafana-admin >/dev/null 2>&1; then
  k -n monitoring create secret generic grafana-admin \
    --from-literal=admin-user=admin --from-literal=admin-password="$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)"
fi
h repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
h repo update prometheus-community >/dev/null
h upgrade --install kps prometheus-community/kube-prometheus-stack --version "$KPS_VERSION" \
  -n monitoring -f "$LAB_ROOT/observability/kube-prometheus-stack-values.yaml" ${KPS_EXTRA[@]+"${KPS_EXTRA[@]}"} --wait --timeout 10m
k apply -f "$LAB_ROOT/observability/lab-alert-rules.yaml"
k apply -f "$LAB_ROOT/observability/dashboards/gpu-lab-dashboard-configmap.json"

log "metrics-server (kubectl top)"
h repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/ >/dev/null 2>&1 || true
h upgrade --install metrics-server metrics-server/metrics-server -n kube-system --version 3.13.1 \
  --set nodeSelector."lab\.gpu-cloud/node-kind"=real-cpu-worker ${MS_EXTRA[@]+"${MS_EXTRA[@]}"} --wait --timeout 5m

log "KWOK $KWOK_VERSION + simulated GPU nodes"
k apply -f "$LAB_ROOT/gpu-simulation/vendor/kwok-$KWOK_VERSION.yaml"
k apply -f "$LAB_ROOT/gpu-simulation/vendor/kwok-stage-fast-$KWOK_VERSION.yaml"
k -n kube-system patch deployment kwok-controller --type merge \
  -p '{"spec":{"template":{"spec":{"nodeSelector":{"lab.gpu-cloud/node-kind":"real-cpu-worker"}}}}}'
# Give simulated nodes the host's IP, not the KWOK pod IP. With a pod IP, kindnet on the other
# real nodes can't route to it and crash-loops ("Maximum retries reconciling node routes").
k -n kube-system patch deployment kwok-controller --type json \
  -p '[{"op":"replace","path":"/spec/template/spec/containers/0/args/1","value":"--node-ip=$(HOST_IP)"}]'
k -n kube-system rollout status deployment kwok-controller --timeout=180s
k apply -f "$LAB_ROOT/gpu-simulation/fake-gpu-nodes.yaml"

log "simulated GPU platform components"
k -n gpu-sim create configmap gpu-sim-code \
  --from-file="$LAB_ROOT/gpu-simulation/device_plugin_sim.py" \
  --from-file="$LAB_ROOT/gpu-simulation/dcgm_exporter_sim.py" --dry-run=client -o yaml | k apply -f -
k -n gpu-sim create configmap gpu-inventory \
  --from-file="$LAB_ROOT/gpu-simulation/gpu-inventory.json" --dry-run=client -o yaml | k apply -f -
k apply -f "$LAB_ROOT/gpu-simulation/gpu-sim-components.yaml"
k -n gpu-sim rollout status deployment nvidia-device-plugin-sim --timeout=180s
k -n gpu-sim rollout status deployment dcgm-exporter-sim --timeout=180s

log "customer application code"
APPS="$LAB_ROOT/kubernetes/workloads/apps"
k -n meridian-intelligence create configmap inference-api-code --from-file="$APPS/inference_api.py" --dry-run=client -o yaml | k apply -f -
k -n meridian-intelligence create configmap model-artifacts --from-file="$APPS/sentiment-v3.json" --dry-run=client -o yaml | k apply -f -
k -n vector-research create configmap etl-code --from-file="$APPS/etl_pipeline.py" --dry-run=client -o yaml | k apply -f -

log "customer workloads"
k apply -f "$LAB_ROOT/kubernetes/customers/"
for d in atlas-ai/llm-pretrain-workers atlas-ai/eval-harness atlas-ai/checkpoint-sync \
         meridian-intelligence/inference-api meridian-intelligence/api-traffic vector-research/feature-store; do
  k -n "${d%/*}" rollout status deployment "${d#*/}" --timeout=300s
done
log "platform deployed. Run: ./lab start"
