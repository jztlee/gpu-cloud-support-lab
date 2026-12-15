# Shared helpers for lab scripts. Source, don't execute.
set -euo pipefail
LAB_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$LAB_ROOT/terraform/environments/lab"
STATE_DIR="$LAB_ROOT/.lab-state"
[ -f "$STATE_DIR/env" ] && source "$STATE_DIR/env"
export AWS_PROFILE="${LAB_AWS_PROFILE:-default}"
export AWS_REGION="${LAB_AWS_REGION:-us-east-1}"
LAB_TARGET="$(cat "$STATE_DIR/target" 2>/dev/null || echo aws)"
if [ "$LAB_TARGET" = local ]; then LAB_CONTEXT="kind-gpu-lab"; else LAB_CONTEXT="gpu-lab"; fi
LAB_CLUSTER="gpu-lab"
EXPECTED_ACCOUNT="${LAB_AWS_ACCOUNT:-}"   # set in .lab-state/env after the operator confirms it
mkdir -p "$STATE_DIR"

tf() { command terraform -chdir="$TF_DIR" "$@"; }
log() { printf '\033[1;36m[lab]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[lab] ERROR:\033[0m %s\n' "$*" >&2; exit 1; }

check_aws() {
  local acct
  acct=$(aws sts get-caller-identity --query Account --output text 2>/dev/null) \
    || die "AWS credentials for profile '$AWS_PROFILE' are not valid. Sign in first (aws sso login, or aws configure)"
  [ -n "$EXPECTED_ACCOUNT" ] || die "LAB_AWS_ACCOUNT not set in $STATE_DIR/env (confirm the target account first)"
  [ "$acct" = "$EXPECTED_ACCOUNT" ] || die "Profile $AWS_PROFILE is in account $acct, expected $EXPECTED_ACCOUNT. Refusing."
}

# Every kubectl/helm call in lab scripts goes through these: explicit --context, and the
# context must point at the lab cluster's endpoint recorded at deploy time.
check_context() {
  local server expected
  server=$(kubectl config view -o jsonpath="{.clusters[?(@.name=='$(kubectl config view -o jsonpath="{.contexts[?(@.name=='$LAB_CONTEXT')].context.cluster}")')].cluster.server}" 2>/dev/null || true)
  expected=$(cat "$STATE_DIR/cluster-endpoint" 2>/dev/null || true)
  [ -n "$server" ] || die "kube context '$LAB_CONTEXT' not found"
  [ -n "$expected" ] && [ "$server" = "$expected" ] || die "context '$LAB_CONTEXT' points to $server, not the lab cluster ($expected). Refusing."
}
k() { kubectl --context "$LAB_CONTEXT" "$@"; }
h() { helm --kube-context "$LAB_CONTEXT" "$@"; }
