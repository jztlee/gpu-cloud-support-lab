#!/usr/bin/env bash
# Provision the lab: Terraform (VPC, EKS, nodes, reaper, budget) -> kubeconfig -> platform.
# Usage: scripts/up.sh [hours-until-expiry (default 10)]
source "$(dirname "$0")/lib.sh"
HOURS="${1:-10}"
check_aws
MYIP=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')
EXPIRES=$(date -u -v+"${HOURS}"H +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -d "+${HOURS} hours" +%Y-%m-%dT%H:%M:%SZ)
log "account $EXPECTED_ACCOUNT  profile $AWS_PROFILE  admin IP $MYIP/32  expires $EXPIRES"
tf init -input=false >/dev/null
tf apply -input=false -auto-approve \
  -var "admin_cidrs=[\"$MYIP/32\"]" -var "expires_at=$EXPIRES"
echo "$EXPIRES" > "$STATE_DIR/expires-at"
aws eks update-kubeconfig --name "$LAB_CLUSTER" --region "$AWS_REGION" --alias "$LAB_CONTEXT" >/dev/null
tf output -raw cluster_endpoint > "$STATE_DIR/cluster-endpoint"
log "kube context '$LAB_CONTEXT' configured (exec auth via AWS profile, no static credentials)"
"$LAB_ROOT/scripts/deploy-platform.sh"
