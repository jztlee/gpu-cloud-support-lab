#!/usr/bin/env bash
# Destroy the lab completely and prove it with an inventory.
#  1. delete PVCs (so EBS volumes are released by the CSI driver, not orphaned)
#  2. terraform destroy (only resources in THIS directory's state)
#  3. inventory
source "$(dirname "$0")/lib.sh"
check_aws
if [ "${1:-}" != "--yes" ]; then
  read -r -p "Destroy the gpu-lab environment in account $EXPECTED_ACCOUNT? Type 'destroy gpu-lab': " ans
  [ "$ans" = "destroy gpu-lab" ] || die "aborted"
fi
if kubectl config get-contexts "$LAB_CONTEXT" >/dev/null 2>&1 && check_context 2>/dev/null; then
  log "deleting customer PVCs so EBS volumes are released"
  for ns in atlas-ai meridian-intelligence vector-research; do
    k -n "$ns" delete deployment,statefulset,cronjob,job --all --wait=false 2>/dev/null || true
    k -n "$ns" delete pvc --all --timeout=180s 2>/dev/null || true
  done
fi
EXPIRES=$(cat "$STATE_DIR/expires-at" 2>/dev/null || date -u +%Y-%m-%dT%H:%M:%SZ)
MYIP=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')
tf destroy -input=false -auto-approve -var "admin_cidrs=[\"$MYIP/32\"]" -var "expires_at=$EXPIRES"
kubectl config delete-context "$LAB_CONTEXT" >/dev/null 2>&1 || true
rm -f "$STATE_DIR/cluster-endpoint"
log "post-destroy inventory (everything below should be empty):"
"$LAB_ROOT/scripts/inventory.sh"
