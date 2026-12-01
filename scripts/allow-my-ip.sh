#!/usr/bin/env bash
# Your public IP changed (Wi-Fi, VPN, ISP) and kubectl times out? Re-point the EKS API allowlist
# at your current IP. Only touches the lab cluster's endpoint access setting (~5-10 min to apply).
source "$(dirname "$0")/lib.sh"
check_aws
MYIP=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')
EXPIRES=$(cat "$STATE_DIR/expires-at")
log "allowing $MYIP/32 (expiry unchanged: $EXPIRES)"
tf apply -input=false -auto-approve -var "admin_cidrs=[\"$MYIP/32\"]" -var "expires_at=$EXPIRES"
