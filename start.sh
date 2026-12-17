#!/usr/bin/env bash
# GPU cloud support lab: one guided, menu-driven entry point.
#   Part 1  Kubernetes fundamentals workshop (small 1-node cluster)
#   Part 2  GPU incident lab: customer tickets on a cluster with simulated GPU nodes
# Runs locally (kind in Docker, free) or in your own AWS account (EKS, billed by the hour).
#   ./start.sh                 asks local or AWS, then opens the menu
#   ./start.sh local           local
#   ./start.sh aws             AWS
#   ./start.sh local all       Part 1 exercises 1-4 in order
#   ./start.sh aws 4           jump to one Part 1 exercise (1-6)
# Each step shows the command, says why you run it, and waits for Enter before running it.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/workshop"
LAB="$ROOT/lab"

CLUSTER=workshop
NS=workshop
TARGET=
CTX=
NODE=
NX=   # how to run a command on the node: docker exec (local) or kubectl debug (AWS)
METRICS_URL=https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml

# Every kubectl call in this script goes to the workshop cluster, whatever your current context is.
kubectl() { command kubectl --context "$CTX" "$@"; }

if [ -t 1 ]; then B=$'\e[1m'; DIM=$'\e[2m'; CY=$'\e[36m'; GR=$'\e[32m'; YE=$'\e[33m'; RE=$'\e[31m'; N=$'\e[0m'
else B= DIM= CY= GR= YE= RE= N=; fi

# ---------- Screen layout ----------
# Width: the terminal's, capped at 78 so lines don't wrap on wide screens.
W=$(tput cols 2>/dev/null || echo 78); [ "$W" -gt 78 ] 2>/dev/null && W=78; [ "$W" -lt 40 ] 2>/dev/null && W=40
if [ "$(locale charmap 2>/dev/null)" = UTF-8 ]; then H1='═'; H2='─'; DOT='·'; else H1='='; H2='-'; DOT='-'; fi
line()    { local c=${1:-$H2} out=""; local i; for ((i=0; i<W; i++)); do out+=$c; done; echo "$out"; }
# banner "Title" "subtitle": heavy lines above and below, title centred.
banner()  {
  local t=$1 pad=$(( (W - ${#1}) / 2 )); [ $pad -lt 0 ] && pad=0
  echo; echo "${CY}$(line "$H1")${N}"
  printf "%*s${B}%s${N}\n" $pad "" "$t"
  [ -n "${2:-}" ] && { local p2=$(( (W - ${#2}) / 2 )); [ $p2 -lt 0 ] && p2=0; printf "%*s${DIM}%s${N}\n" $p2 "" "$2"; }
  echo "${CY}$(line "$H1")${N}"
}
# section "PART 1" "Kubernetes fundamentals": a labelled rule across the screen.
section() {
  local label=" $1 ${DOT} $2 " rest=$(( W - ${#1} - ${#2} - 8 )); [ $rest -lt 3 ] && rest=3
  local tail="" i; for ((i=0; i<rest; i++)); do tail+=$H2; done
  echo; echo "${CY}${H2}${H2}${H2}${N}${B}${label}${N}${CY}${tail}${N}"
}
# opt key "label" "note": one aligned menu line.
opt() { printf "   ${B}${CY}%-3s${N} %-36s ${DIM}%s${N}\n" "$1" "$2" "${3:-}"; }
title() {
  local t=" $* " rest=$(( W - ${#*} - 5 )); [ $rest -lt 3 ] && rest=3
  local tail="" i; for ((i=0; i<rest; i++)); do tail+=$H2; done
  echo; echo "${CY}${H2}${H2}${H2}${N}${B}${t}${N}${CY}${tail}${N}"
}
say()   { echo "$*"; }
ok()    { echo "${GR}$*${N}"; }
warn()  { echo "${YE}$*${N}"; }
pause() { read -r -p "${DIM}Press Enter to continue${N} " _; }

# step "why you run it" "command" ["what to look at"]
# Enter runs the command, s skips it, m goes back to the menu.
step() {
  local why=$1 cmd=$2 look=${3:-}
  echo
  echo "${DIM}Why:${N} $why"
  echo "${CY}\$ $cmd${N}"
  local a; echo "  ${B}Enter${N} run   ${B}s${N} skip   ${B}m${N} menu"; read -r -p "  > " a
  case $a in s|S) return 0 ;; m|M) return 1 ;; esac
  eval "$cmd"
  [ -n "$look" ] && echo "${YE}Look at:${N} $look"
  return 0
}

need() { command -v "$1" >/dev/null 2>&1 || { echo "${RE}Missing: $1.${N} $2"; exit 1; }; }

choose_target() {
  case ${1:-} in
    local|aws) TARGET=$1; return ;;
  esac
  banner "GPU CLOUD SUPPORT LAB" "Kubernetes fundamentals ${DOT} GPU incident tickets"
  section "WHERE" "Where do you want to run it?"
  opt 1 "Locally on this computer" "kind in Docker, free"
  opt 2 "On AWS, in your own account" "EKS, billed by the hour"
  echo "${DIM}$(line)${N}"
  local c; read -r -p "  Choose [1]: " c
  case $c in 2) TARGET=aws ;; *) TARGET=local ;; esac
}

ensure_workshop_aws() {
  if ! command kubectl config get-contexts "$CTX" >/dev/null 2>&1; then
    warn "No AWS workshop cluster yet (no kubectl context '$CTX')."
    say "workshop/aws/up.sh creates one in your AWS account. It shows the cost and asks before creating anything."
    local a; read -r -p "Run it now? [y/N] " a
    case $a in y|Y) ./aws/up.sh || return 1 ;; *) return 1 ;; esac
  fi
  if ! kubectl get nodes >/dev/null 2>&1; then
    echo "${RE}Can't reach the AWS cluster.${N} Check that the AWS CLI is signed in (aws sts get-caller-identity)."
    echo "The API only accepts your IP from when you ran up.sh. If your IP changed, run workshop/aws/up.sh again to update it."
    return 1
  fi
  NODE=$(kubectl get nodes -o jsonpath='{.items[0].metadata.name}')
  # kubectl debug starts a pod on the node with the host filesystem at /host; chroot runs the command as if on the node.
  NX="kubectl debug node/$NODE -n $NS -q --profile=sysadmin --image=busybox:1.36 -i -- chroot /host"
  kubectl apply -f 00-namespace.yaml >/dev/null
  warn "Reminder: the AWS cluster costs money until you delete it (menu option d, or workshop/aws/down.sh)."
}

# Checks tools only. Clusters are created or resumed when you pick something that needs them.
preflight() {
  need kubectl "Install kubectl: https://kubernetes.io/docs/tasks/tools/"
  mkdir -p "$ROOT/.lab-state"
  if [ "$TARGET" = aws ]; then
    CTX=k8s-workshop-aws
    need aws "Install the AWS CLI v2: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html"
    need terraform "Install Terraform: https://developer.hashicorp.com/terraform/install"
    return
  fi
  CTX=kind-$CLUSTER
  NODE=$CLUSTER-control-plane
  NX="docker exec $NODE"
  need docker "Install Docker Desktop and start it."
  need kind   "Install kind: https://kind.sigs.k8s.io/docs/user/quick-start/#installation"
  docker info >/dev/null 2>&1 || { echo "${RE}Docker is not running.${N} Start Docker Desktop, then run this again."; exit 1; }
}

WS_READY=
# Part 1 cluster: create or resume it the first time a Part 1 option is picked.
ensure_workshop() {
  [ -n "$WS_READY" ] && return 0
  if [ "$TARGET" = aws ]; then ensure_workshop_aws || return 1; WS_READY=1; return 0; fi
  if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
    warn "The '$CLUSTER' cluster doesn't exist yet. Creating it takes about a minute."
    local a; read -r -p "Create it now? [Y/n] " a
    case $a in n|N) return 1 ;; esac
    kind create cluster --config kind-workshop.yaml || return 1
  elif [ "$(docker inspect -f '{{.State.Running}}' "$NODE" 2>/dev/null)" != true ]; then
    say "The '$CLUSTER' cluster is paused. Starting it..."
    docker start "$NODE" >/dev/null || return 1
  fi
  # Other running kind clusters compete for CPU and memory. Offer to pause them.
  local others; others=$(docker ps --filter label=io.x-k8s.kind.cluster --format '{{.Names}}' | grep -v "^$CLUSTER-" || true)
  if [ -n "$others" ]; then
    warn "Other kind clusters are running and will slow this one down: $(echo $others)"
    local p; read -r -p "Pause them for now? Nothing is deleted; 'docker start <name>' resumes them. [Y/n] " p
    case $p in n|N) ;; *) docker stop $others >/dev/null && ok "Paused." ;; esac
  fi
  kubectl wait --for=condition=Ready node/"$NODE" --timeout=120s >/dev/null
  kubectl apply -f 00-namespace.yaml >/dev/null
  WS_READY=1
}

# ---------- Exercise 1: StatefulSet ----------
ex1() {
  title "Exercise 1: StatefulSet (stable names, one disk per pod)"
  say "A StatefulSet gives each pod a fixed name (web-0, web-1) and its own PVC."
  say "Delete a pod and it comes back with the same name and the same disk."
  step "Create the headless Service and the StatefulSet." \
       "kubectl apply -f 01-statefulset/statefulset.yaml && kubectl -n $NS rollout status statefulset/web --timeout=180s" || return
  step "Each pod got its own PVC, named data-<pod>." \
       "kubectl -n $NS get pods,pvc -l app=web" \
       "pods web-0 and web-1 Running; PVCs data-web-0 and data-web-1 Bound" || return
  step "web-0 wrote one boot line to its disk." \
       "kubectl -n $NS exec web-0 -- cat /data/boot.log" || return
  step "Delete web-0 and wait for it to come back." \
       "kubectl -n $NS delete pod web-0 && kubectl -n $NS wait --for=condition=Ready pod/web-0 --timeout=120s" || return
  step "Same name, same disk: there are now two boot lines." \
       "kubectl -n $NS exec web-0 -- cat /data/boot.log" \
       "two lines, both 'started on web-0'" || return
  ok "Done: a StatefulSet pod keeps its name and its PVC across restarts."
}

# ---------- Exercise 2: DaemonSet ----------
ex2() {
  title "Exercise 2: DaemonSet as a node monitoring agent"
  say "A DaemonSet runs one copy of a pod on every node. GPU clouds use this for GPU health"
  say "checks, DCGM metrics exporters and log shippers. This one reads the node's /proc."
  step "Deploy the agent." \
       "kubectl apply -f 02-daemonset/node-agent.yaml && kubectl -n $NS rollout status daemonset/node-agent --timeout=120s" || return
  step "DESIRED should equal the number of nodes (1 here)." \
       "kubectl -n $NS get daemonset node-agent && kubectl -n $NS get pods -l app=node-agent -o wide" \
       "DESIRED 1, READY 1; the NODE column shows which node each agent watches" || return
  say "The agent prints one line every 15 seconds. Waiting 16 seconds for fresh lines..."
  sleep 16
  step "Read what the agent reports about its node." \
       "kubectl -n $NS logs daemonset/node-agent --tail=3" \
       "node=..., mem_available_mib, load1" || return
  ok "Done: one agent per node. Add a node and the DaemonSet adds an agent to it."
}

# ---------- Exercise 3: emptyDir vs PVC ----------
ex3() {
  title "Exercise 3: Pod storage, emptyDir vs PVC"
  say "emptyDir lives and dies with the pod. A PVC outlives it."
  step "Run the storage demo: write, delete both pods, recreate, compare." \
       "./03-pod-storage/demo.sh" \
       "writer-emptydir has 1 line, writer-pvc has 2" || return
  ok "Done: only the PVC pod kept its file."
}

# ---------- Exercise 4: OOMKilled ----------
ensure_metrics() {
  if kubectl top node >/dev/null 2>&1; then return 0; fi
  warn "metrics-server isn't working yet, so 'kubectl top' won't. Installing it into the cluster."
  step "Install metrics-server (from the official release)." \
       "kubectl apply -f $METRICS_URL" || return 1
  if [ "$TARGET" = local ]; then
    step "kind's kubelet certificate has no IP SAN, so metrics-server must skip TLS checks. Local labs only; EKS doesn't need this." \
         "kubectl -n kube-system patch deployment metrics-server --type=json -p='[{\"op\":\"add\",\"path\":\"/spec/template/spec/containers/0/args/-\",\"value\":\"--kubelet-insecure-tls\"}]'" || return 1
  fi
  kubectl -n kube-system rollout status deployment/metrics-server --timeout=180s
  say "Waiting for the first metrics (up to 90 seconds)..."
  for _ in $(seq 1 18); do kubectl top node >/dev/null 2>&1 && break; sleep 5; done
}

clean_debug_pods() {
  [ "$TARGET" = aws ] || return 0
  local pods; pods=$(kubectl -n $NS get pods -o name | grep node-debugger || true)
  [ -n "$pods" ] && kubectl -n $NS delete $pods --wait=false >/dev/null && say "(Removed the kubectl debug pods.)"
  return 0
}

ex4() {
  title "Exercise 4: OOMKilled troubleshooting"
  say "A customer says: 'my inference pod keeps restarting'. The deployment has a 64Mi"
  say "memory limit, but the app loads 150 MiB. Work it like a ticket."
  ensure_metrics || return
  kubectl apply -f 04-oomkilled/memory-hog.yaml >/dev/null
  say "Deployed memory-hog. Waiting 40 seconds so it can crash a few times..."
  sleep 40
  POD=$(kubectl -n $NS get pod -l app=memory-hog -o jsonpath='{.items[0].metadata.name}')

  step "My first check is kubectl get pods because it shows status and restart count for every pod at once." \
       "kubectl -n $NS get pods -l app=memory-hog" \
       "STATUS flips between OOMKilled and CrashLoopBackOff; RESTARTS keeps climbing" || return
  step "Next is describe because Last State tells me why the container died." \
       "kubectl -n $NS describe pod $POD | sed -n '/State:/,/Ready:/p;/Limits:/,/Requests:/p'" \
       "Reason: OOMKilled, Exit Code: 137 (128 + signal 9, SIGKILL), Limits memory: 64Mi" || return
  step "Then logs --previous because it shows what the crashed run printed before it died." \
       "kubectl -n $NS logs $POD --previous || kubectl -n $NS logs $POD" \
       "'allocating 150 MiB' and no 'loaded' line: it died while loading. If --previous says 'unable to retrieve', the kubelet already removed that run; plain logs shows the latest crash" || return
  step "Then kubectl top because it shows real usage against the limit." \
       "kubectl top pod -n $NS; kubectl top node" \
       "memory-hog is often missing: it dies before metrics-server can sample it. The node has plenty of free memory, so this is the pod's limit, not the node" || return

  say ""
  if [ "$TARGET" = local ]; then
    say "Now the node. On kind the node is a Docker container, so we use docker exec."
    say "On a real cluster this is SSH, SSM, or a node debug pod."
  else
    say "Now the node ($NODE). We use kubectl debug: it starts a pod on the node with the"
    say "node's filesystem at /host, and chroot runs each command as if we were on the node."
  fi
  step "free -h because it shows the node's total, used and available memory." \
       "$NX free -h" \
       "'available' is the number that matters; plenty left means node memory pressure is not the cause" || return
  step "/proc/meminfo because it has the raw numbers free is built from." \
       "$NX grep -E 'MemTotal|MemAvailable|Committed_AS' /proc/meminfo" || return
  step "top because it shows which processes hold the most memory right now." \
       "$NX top -b -n 1 -o %MEM | head -12" || return
  step "df -h because a full disk causes evictions and crashes that look similar." \
       "$NX df -h / /var" \
       "Use% well under 85%" || return
  step "journalctl -u kubelet because the kubelet logs every restart and back-off it applies." \
       "$NX sh -c \"journalctl -u kubelet --no-pager --since '-10min' | grep memory-hog | tail -3\"" \
       "'CrashLoopBackOff: back-off ... restarting failed container'" || return
  step "dmesg because the kernel's OOM killer writes the process it killed and the cgroup limit it hit." \
       "$NX sh -c \"dmesg | grep -i 'killed process' | tail -3\"" \
       "'Memory cgroup out of memory: Killed process ... (python)'. 'Memory cgroup' means a container limit, not the whole node" || return
  clean_debug_pods

  say ""
  say "Root cause: the container needs ~150 MiB and is limited to 64Mi. Fix: raise the limit."
  step "Apply the fixed manifest (limit 256Mi)." \
       "diff 04-oomkilled/memory-hog.yaml 04-oomkilled/memory-hog-fixed.yaml; kubectl apply -f 04-oomkilled/memory-hog-fixed.yaml && kubectl -n $NS rollout status deployment/memory-hog --timeout=120s" || return
  say "Waiting 60 seconds to confirm it stays up..."
  sleep 60
  step "Confirm it's stable: Running, 0 restarts, and memory under the new limit." \
       "kubectl -n $NS get pods -l app=memory-hog; kubectl -n $NS logs deploy/memory-hog; kubectl top pod -n $NS -l app=memory-hog" \
       "1/1 Running, RESTARTS 0, 'loaded, serving', about 153Mi used of 256Mi" || return
  ok "Done: OOMKilled found, explained and fixed."
}

# ---------- Break-fix tickets (no walkthrough) ----------
# breakfix "title" "ticket text" file check-command hint1 hint2 hint3
breakfix() {
  local name=$1 ticket=$2 file=$3 check=$4; shift 4
  title "Break-fix: $name"
  kubectl apply -f "$file" >/dev/null
  say "${B}Ticket:${N} $ticket"
  say "Investigate in another terminal with: kubectl config use-context $CTX"
  say "(Manifest: workshop/$file. Fix it and re-apply, or fix it live.)"
  local i=0 a
  while true; do
    echo
    echo "  ${B}c${N} check my fix   ${B}h${N} hint   ${B}g${N} give up (show answer)   ${B}m${N} menu"; read -r -p "  > " a
    case $a in
      c|C) if eval "$check" >/dev/null 2>&1; then ok "Fixed. Nice work."; return; else warn "Not fixed yet."; fi ;;
      h|H) if [ $i -lt $(($# - 1)) ]; then i=$((i+1)); eval "echo \"Hint $i: \${$i}\""; else say "No more hints. Try [g]."; fi ;;
      g|G) eval "echo \"Answer: \${$#}\""; return ;;
      m|M) return ;;
    esac
  done
}

ex5() {
  breakfix "PVC stuck Pending" \
    "Our scratch-writer pod in namespace workshop has been Pending for 10 minutes." \
    05-break-fix/pvc-wrong-class.yaml \
    "kubectl -n $NS wait --for=condition=Ready pod/scratch-writer --timeout=5s" \
    "Start with: kubectl -n $NS get pods,pvc" \
    "The pod waits on its PVC. Run: kubectl -n $NS describe pvc scratch-pvc and read Events." \
    "Compare the PVC's StorageClass with: kubectl get storageclass" \
    "The PVC asks for StorageClass 'fast-ssd', which doesn't exist. storageClassName can't be changed on an existing PVC: delete the pod and PVC, set storageClassName to the default class (standard on kind, gp3 on AWS) or remove the line, re-apply."
}

ex6() {
  breakfix "Pod Pending" \
    "Our big-job pod in namespace workshop never starts." \
    05-break-fix/pod-too-big.yaml \
    "kubectl -n $NS wait --for=condition=Ready pod/big-job --timeout=5s" \
    "Start with: kubectl -n $NS describe pod big-job and read Events at the bottom." \
    "FailedScheduling says why no node fits. Compare with: kubectl describe node | grep -A 8 'Allocated resources'" \
    "Look at the pod's resources.requests.memory against the node's allocatable memory." \
    "It requests 64Gi and the node has far less (about 8Gi on kind, 4Gi on an AWS t3.medium). Requests can't change on a running pod: delete it, lower requests.memory (e.g. 64Mi), re-apply."
}

pause_cluster() {
  if [ "$TARGET" = aws ]; then
    warn "An EKS cluster can't be paused for free: the control plane bills while it exists. Use d to delete it."
    return
  fi
  title "Pause the workshop cluster"
  say "Stops the cluster's container so it uses no CPU. Your work is kept."
  say "Running ./start.sh again resumes it."
  step "Stop the node container." "docker stop $NODE" || return
  exit 0
}

delete_cluster() {
  if [ "$TARGET" = aws ]; then
    title "Delete the AWS workshop cluster"
    step "Deletes the workshop namespace (and its EBS disks), then everything up.sh created, then checks for leftovers." \
         "./aws/down.sh" || return
    exit 0
  fi
  title "Delete the workshop cluster"
  step "Removes the whole '$CLUSTER' kind cluster. Your other clusters are not touched." \
       "kind delete cluster --name $CLUSTER" || return
  exit 0
}

# ---------- Part 2: GPU incident lab ----------
# The incident lab runs on its own, bigger cluster (3 nodes + simulated GPU nodes + monitoring),
# driven by the ./lab CLI. These helpers make sure it's up, then hand over to ./lab.
LAB_CTX_LOCAL=kind-gpu-lab
LAB_NODES="gpu-lab-control-plane gpu-lab-worker gpu-lab-worker2"

incident_ready_local() {
  if kind get clusters 2>/dev/null | grep -qx gpu-lab; then
    local stopped=""
    for n in $LAB_NODES; do [ "$(docker inspect -f '{{.State.Running}}' $n 2>/dev/null)" = true ] || stopped="$stopped $n"; done
    if [ -n "$stopped" ]; then
      say "The incident lab cluster is paused. Starting it (it needs a few minutes to settle)..."
      docker start $stopped >/dev/null || return 1
      command kubectl --context $LAB_CTX_LOCAL wait --for=condition=Ready node --all --timeout=300s >/dev/null || return 1
    fi
    echo local > "$ROOT/.lab-state/target"
    return 0
  fi
  warn "The incident lab cluster doesn't exist yet."
  say "It's bigger than the workshop cluster: 3 nodes, 4 simulated GPU nodes, Prometheus and Grafana."
  say "Building it takes about 10 minutes and needs about 4 GB of memory for Docker."
  local a; read -r -p "Build it now? [y/N] " a
  case $a in y|Y) ;; *) return 1 ;; esac
  if [ "$(docker inspect -f '{{.State.Running}}' "$CLUSTER-control-plane" 2>/dev/null)" = true ]; then
    say "Pausing the workshop cluster to free CPU and memory (start.sh resumes it later)."
    docker stop "$CLUSTER-control-plane" >/dev/null
  fi
  "$ROOT/scripts/local-up.sh"
}

incident_ready_aws() {
  mkdir -p "$ROOT/.lab-state"
  if [ "$(cat "$ROOT/.lab-state/target" 2>/dev/null)" = aws ] && command kubectl config get-contexts gpu-lab >/dev/null 2>&1 \
     && command kubectl --context gpu-lab get nodes >/dev/null 2>&1; then
    return 0
  fi
  warn "No AWS incident lab cluster yet."
  cat <<EOF
It's a separate EKS cluster (2 x t3.large + simulated GPU nodes + monitoring), about \$0.30/hour.
It deletes itself after the number of hours you choose (default 10), and scripts/down.sh deletes it sooner.
It runs in the account named in .lab-state/env, which guards against using the wrong account:
  export LAB_AWS_ACCOUNT=<your 12-digit account id>
  export LAB_AWS_PROFILE=<your AWS CLI profile>
  export LAB_AWS_REGION=us-east-1
EOF
  if [ ! -f "$ROOT/.lab-state/env" ]; then
    say "Create .lab-state/env with those three lines first, then choose this option again."
    return 1
  fi
  local a; read -r -p "Create the AWS incident lab now (about 25 minutes, billed until deleted)? Type 'yes': " a
  [ "$a" = yes ] || return 1
  echo aws > "$ROOT/.lab-state/target"
  "$ROOT/scripts/up.sh"
}

incident_ready() { if [ "$TARGET" = aws ]; then incident_ready_aws; else incident_ready_local; fi; }

# While a ticket is open: the usual ./lab commands, one key each.
ticket_loop() {
  say "Investigate in another terminal: kubectl config use-context $([ "$TARGET" = aws ] && echo gpu-lab || echo $LAB_CTX_LOCAL)"
  local a
  while true; do
    echo; echo "${DIM}$(line)${N}"
    echo "  ${B}t${N} ticket   ${B}h${N} hint   ${B}v${N} verify   ${B}s${N} submit   ${B}r${N} reveal   ${B}x${N} abandon   ${B}m${N} menu"
    read -r -p "  > " a
    case $a in
      t|T) "$LAB" ticket ;;
      h|H) "$LAB" hint ;;
      v|V) "$LAB" verify ;;
      s|S) "$LAB" submit && return ;;
      r|R) "$LAB" reveal; return ;;
      x|X) "$LAB" reset; return ;;
      m|M) return ;;
    esac
  done
}

incident_next() {
  local mode=$1
  title "GPU incident lab: next customer ticket"
  incident_ready || return
  "$LAB" start || return
  if [ "$mode" = pick ]; then
    section "PICK" "What kind of problem?"
    opt 1 "GPU" "scheduling, node management, hardware health"
    opt 2 "Workloads" "crash loops, probes, secrets, images"
    opt 3 "Networking" "Services, DNS, NetworkPolicy, load balancing"
    opt 4 "Storage"
    opt 5 "Nodes and Linux" "NotReady, node lifecycle"
    opt 6 "Identity / RBAC"
    opt 7 "Resource limits and quotas"
    opt 8 "Observability"
    opt 9 "Any"
    echo "${DIM}$(line)${N}"
    local c cat; read -r -p "  Problem type: " c
    case $c in 1) cat=GPU ;; 2) cat=Workload ;; 3) cat=Networking ;; 4) cat=Storage ;; 5) cat=Node ;;
      6) cat=Identity ;; 7) cat=Resource ;; 8) cat=Observability ;; *) cat= ;; esac
    if [ -n "$cat" ]; then "$LAB" next --category "$cat" || return; else "$LAB" next || return; fi
  else
    "$LAB" next --guided || return
    say "Guided mode: not scored. Use [h] for hints as you go."
  fi
  ticket_loop
}

linux_drills() {
  title "Linux drills (a small Docker container; no cluster needed)"
  step "Build and start the drill box, then list the drills." "\"$LAB\" linux up && \"$LAB\" linux list" || return
  local id; read -r -p "Drill ID to start (Enter to go back): " id
  [ -n "$id" ] || return
  "$LAB" linux start "$id" || return
  say "Work in the box with: ./lab linux shell"
  local a
  while true; do
    echo "  ${B}t${N} task   ${B}h${N} hint   ${B}c${N} check   ${B}r${N} reveal   ${B}m${N} menu"; read -r -p "  > " a
    case $a in t|T) "$LAB" linux task ;; h|H) "$LAB" linux hint ;; c|C) "$LAB" linux check ;;
      r|R) "$LAB" linux reveal; return ;; m|M) return ;; esac
  done
}

run_all() { ex1 && pause && ex2 && pause && ex3 && pause && ex4; }

menu() {
  while true; do
    banner "GPU CLOUD SUPPORT LAB" "Running: $([ "$TARGET" = aws ] && echo "AWS (your account, billed hourly)" || echo "locally (kind in Docker, free)")"
    section "PART 1" "Kubernetes fundamentals workshop"
    opt a "Full workshop (exercises 1-4)" "about 15 min"
    opt 1 "StatefulSet" "stable names and storage"
    opt 2 "DaemonSet" "node monitoring agent"
    opt 3 "Pod storage" "emptyDir vs PVC"
    opt 4 "OOMKilled" "runbook, Linux on the node"
    echo "   ${DIM}Break-fix tickets (hints only, no walkthrough)${N}"
    opt 5 "PVC stuck Pending" "storage"
    opt 6 "Pod stuck Pending" "scheduling"
    section "PART 2" "GPU incident lab"
    opt g "Next ticket, guided" "not scored, hints welcome"
    opt n "Next ticket, pick the problem type" "scored and timed"
    opt l "Linux drills" "no cluster needed"
    opt s "Your score by category"
    section "CLUSTER" "Housekeeping"
    opt p "Pause the cluster" "local only; saves CPU"
    opt r "Restart the lab" "quick, clear scores, or full reset"
    opt d "Delete the workshop cluster" "on AWS this stops the charges"
    opt q "Quit"
    echo "${DIM}$(line)${N}"
    local c; read -r -p "  Choose: " c
    case $c in
      g|G) incident_next guided ;; n|N) incident_next pick ;; l|L) linux_drills ;; s|S) "$LAB" score ;;
      a|A) ensure_workshop && run_all ;; [1-6]) ensure_workshop && "ex$c" ;;
      p|P) pause_cluster ;; r|R) restart_lab ;; d|D) delete_cluster ;;
      q|Q) if [ "$TARGET" = aws ]; then
             command kubectl config get-contexts k8s-workshop-aws >/dev/null 2>&1 && warn "The Part 1 AWS cluster is still billing. Delete it with: workshop/aws/down.sh"
             [ "$(cat "$ROOT/.lab-state/target" 2>/dev/null)" = aws ] && command kubectl config get-contexts gpu-lab >/dev/null 2>&1 && warn "The Part 2 AWS cluster is still billing. Delete it with: scripts/down.sh"
           fi; exit 0 ;;
      *) warn "Pick one of the letters or numbers above." ;;
    esac
  done
}

# ---------- Restart the lab ----------
# 1 quick: clean Part 1 exercises and close any open Part 2 ticket. Scores and clusters stay.
# 2 scores: also clear Part 2 scores, tickets and reports (a backup copy is kept).
# 3 full: also delete the local clusters; the next pick rebuilds them.
running() { [ "$(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null)" = true ]; }

backup_scores() {
  local dir="$ROOT/.lab-state/backup-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$dir"
  [ -f "$ROOT/.lab-state/progress.json" ] && mv "$ROOT/.lab-state/progress.json" "$dir/"
  local f; for f in "$ROOT"/tickets/INC-*.md "$ROOT"/incident-reports/INC-*.md; do
    [ -e "$f" ] && { mkdir -p "$dir/$(basename "$(dirname "$f")")"; mv "$f" "$dir/$(basename "$(dirname "$f")")/"; }
  done
  ok "Scores, tickets and reports cleared. Backup: ${dir#$ROOT/}"
}

quick_reset() {
  if [ "$TARGET" = aws ]; then
    command kubectl --context k8s-workshop-aws get ns >/dev/null 2>&1 && CTX=k8s-workshop-aws && reset_part1
  elif running "$CLUSTER-control-plane"; then
    CTX=kind-$CLUSTER; reset_part1
  else
    say "Part 1: workshop cluster isn't running, nothing to clean."
  fi
  local lab_ctx; [ "$(cat "$ROOT/.lab-state/target" 2>/dev/null)" = aws ] && lab_ctx=gpu-lab || lab_ctx=$LAB_CTX_LOCAL
  if command kubectl --context "$lab_ctx" get nodes >/dev/null 2>&1; then
    say "Part 2: closing any open ticket and restoring the healthy baseline..."
    "$LAB" reset
  else
    say "Part 2: incident lab cluster isn't running, so no ticket to close."
  fi
}

reset_part1() {
  say "Part 1: deleting the workshop namespace and creating it again..."
  kubectl delete namespace "$NS" --wait=true --ignore-not-found >/dev/null && kubectl apply -f 00-namespace.yaml >/dev/null && ok "Part 1 is clean."
}

confirm_yes() { local a; read -r -p "  Type 'yes' to continue: " a; [ "$a" = yes ] || { say "Cancelled. Nothing changed."; return 1; }; }

restart_lab() {
  section "RESTART" "How much do you want to reset?"
  opt 1 "Quick reset" "clean exercises, close open ticket"
  opt 2 "Quick reset + clear Part 2 scores" "backup copy is kept"
  opt 3 "Full reset" "delete local clusters and scores"
  opt m "Back to the menu"
  echo "${DIM}$(line)${N}"
  local c; read -r -p "  Choose: " c
  case $c in
    1) quick_reset ;;
    2) warn "This clears your Part 2 scores, tickets and reports (moved to a backup folder in .lab-state/)."
       confirm_yes || return 0
       quick_reset; backup_scores ;;
    3) if [ "$TARGET" = aws ]; then
         warn "On AWS, a full reset means deleting the clusters: workshop/aws/down.sh (Part 1) and scripts/down.sh (Part 2)."
         return 0
       fi
       warn "This deletes the local kind clusters '$CLUSTER' and 'gpu-lab' and clears your Part 2 scores (backup kept)."
       say "Your other clusters are not touched. The next pick rebuilds what it needs (Part 2 takes about 10 minutes)."
       confirm_yes || return 0
       kind get clusters 2>/dev/null | grep -qx "$CLUSTER" && kind delete cluster --name "$CLUSTER"
       kind get clusters 2>/dev/null | grep -qx gpu-lab && "$ROOT/scripts/local-down.sh"
       WS_READY=; backup_scores; ok "Full reset done." ;;
    *) return 0 ;;
  esac
}

# ---------- Intro: pixel blocks drop in and stack into "GPU LAB" ----------
# About one second. Skipped when output isn't a terminal, the screen is narrow,
# or you set NO_ANIMATION=1 (for example: NO_ANIMATION=1 ./start.sh).
intro() {
  [ -t 1 ] && [ -t 0 ] && [ -z "${NO_ANIMATION:-}" ] && [ "$W" -ge 70 ] || return 0
  [ "$H1" = '═' ] || return 0
  local G=(".###" "#..." "#.##" "#..#" ".###") P=("###." "#..#" "###." "#..." "#...") U=("#..#" "#..#" "#..#" "#..#" ".##.")
  local L=("#..." "#..." "#..." "#..." "####") A=(".##." "#..#" "####" "#..#" "#..#") Bb=("###." "#..#" "###." "#..#" "###.")
  local colors=(36 34 35 33 32 31) gaps=("  " "  " "      " "  " "  " "")
  # cells[i*5+r] = letter i, row r, drawn as two-character pixels in that letter's colour
  local cells=() i r c row out
  for i in 0 1 2 3 4 5; do
    for r in 0 1 2 3 4; do
      case $i in 0) row=${G[$r]};; 1) row=${P[$r]};; 2) row=${U[$r]};; 3) row=${L[$r]};; 4) row=${A[$r]};; 5) row=${Bb[$r]};; esac
      out=$'\e['"${colors[$i]}m"
      for ((c=0; c<4; c++)); do [ "${row:$c:1}" = "#" ] && out+="██" || out+="  "; done
      cells[$((i*5+r))]="$out"$'\e[0m'"${gaps[$i]}"
    done
  done
  local pad; pad=$(printf "%*s" $(( (W - 62) / 2 )) "")
  local blank="        " f y off src line frames=23
  clear 2>/dev/null; echo; echo
  for ((y=0; y<5; y++)); do echo; done
  tput civis 2>/dev/null
  for ((f=0; f<frames; f++)); do
    printf '\e[5A'
    for ((y=0; y<5; y++)); do
      line="$pad"
      for i in 0 1 2 3 4 5; do
        # each letter starts 3 frames after the one before it and falls for 6 frames
        off=$(( 6 - (f - i*3) )); [ $off -lt 0 ] && off=0
        src=$(( y + off ))   # rows still above the screen are not drawn
        if [ $(( f - i*3 )) -lt 0 ] || [ $src -lt 0 ] || [ $src -gt 4 ]; then line+="$blank${gaps[$i]}"
        else line+="${cells[$((i*5+src))]}"; fi
      done
      printf '%s\e[K\n' "$line"
    done
    sleep 0.05
  done
  tput cnorm 2>/dev/null
}

trap 'tput cnorm 2>/dev/null' EXIT
intro
case ${1:-} in local|aws) choose_target "$1"; shift ;; *) choose_target ;; esac
preflight
case ${1:-} in
  all) ensure_workshop && run_all ;;
  [1-6]) ensure_workshop && "ex$1" ;;
  reset) restart_lab ;;
  "") menu ;;
  *) echo "Usage: $0 [local|aws] [all|1-6|reset]"; exit 1 ;;
esac
