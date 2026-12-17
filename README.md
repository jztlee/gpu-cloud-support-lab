# gpu-cloud-support-lab

A hands-on lab for GPU-cloud technical support, in two parts:

- **Part 1: Kubernetes fundamentals workshop.** Four guided exercises (StatefulSet, DaemonSet,
  pod storage, an OOMKilled ticket worked down to the node's kernel log) plus two break-fix tickets.
- **Part 2: GPU incident lab.** Realistic customer tickets on a cluster with simulated GPU nodes:
  GPU scheduling, node health, XID errors, networking, storage, RBAC. Timed and scored, with
  progressive hints and incident reports.

Both run from one launcher, locally for free or in your own AWS account.

**Who it's for:** a new support engineer, or anyone practising Kubernetes and Linux troubleshooting.
**Time:** about 45 minutes for Part 1; Part 2 has 29 tickets of 10 to 30 minutes each.

> GPUs, GPU nodes, drivers and GPU metrics in this lab are **simulated**. The Kubernetes and Linux
> parts are real. See [docs/lab-vs-production.md](docs/lab-vs-production.md) for what is and isn't faithful.

## Choose where to run it

| | Local (default) | AWS, your own account |
|---|---|---|
| Part 1 cluster | 1-node kind cluster `workshop` | 1-node EKS `k8s-workshop` (t3.medium), about $0.15/hour |
| Part 2 cluster | 3-node kind cluster `gpu-lab` + 4 simulated GPU nodes | EKS `gpu-lab` (2 x t3.large) + 4 simulated GPU nodes, about $0.30/hour, auto-deletes after a set number of hours |
| Cost | Free | Billed by the hour until you delete it |
| Setup time | Part 1: 1 minute. Part 2: about 10 minutes | Part 1: about 15 minutes. Part 2: about 25 minutes |
| You need | Docker Desktop, [kind](https://kind.sigs.k8s.io/), `kubectl`. About 2 GB free for Part 1, 4 GB for Part 2. Part 2 also needs `helm` and Python 3 | An AWS account, [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) signed in, [Terraform](https://developer.hashicorp.com/terraform/install) 1.9+, `kubectl`. Part 2 also needs `helm` and Python 3 |
| Node shell | `docker exec` into the node container | `kubectl debug node/...` + `chroot /host` |
| Default StorageClass | `standard` (local-path) | `gp3` (EBS) |

The exercises and tickets are the same on both. Run one part at a time: the launcher pauses the
other local cluster for you.

### AWS: create and delete

```bash
aws sts get-caller-identity     # confirm which account you're signed in to
```

Part 1:

```bash
workshop/aws/up.sh              # shows the account, region and cost, then asks you to type 'yes'
workshop/aws/down.sh            # delete everything when done; it then lists leftovers (should be none)
```

`up.sh` uses Terraform (`workshop/aws/main.tf`) to create a VPC with two public subnets (no NAT
gateway, no load balancer), an EKS cluster whose API only accepts your current IP, one worker node,
the EBS CSI driver, and a default `gp3` StorageClass. `down.sh` deletes the `workshop` namespace
first, so Kubernetes deletes the EBS disks behind the PVCs, then runs `terraform destroy`.

Part 2 refuses to run in the wrong account. Create `.lab-state/env` (not committed) first:

```bash
mkdir -p .lab-state
cat > .lab-state/env <<'EOF'
export LAB_AWS_ACCOUNT=123456789012   # your account ID
export LAB_AWS_PROFILE=default        # your AWS CLI profile
export LAB_AWS_REGION=us-east-1
EOF
echo aws > .lab-state/target
scripts/up.sh 10                      # build it; auto-deletes after 10 hours
scripts/down.sh                       # delete it sooner; prints an inventory that should be empty
```

The launcher's Part 2 options walk you through the same steps. **Both AWS clusters bill by the
hour until deleted.** If your IP changes (new Wi-Fi, VPN), run the `up` script again to update the
allowed IP.

## Quick start: the launcher

```bash
./start.sh
```

### What it does

1. Plays a one-second intro (pixel blocks drop in and spell GPU LAB). Turn it off with `NO_ANIMATION=1 ./start.sh`.
2. Asks where to run: locally (1) or on AWS (2). Skip the question with `./start.sh local` or `./start.sh aws`.
3. Checks the tools you need are installed (and on local, that Docker is running).
4. Shows the menu. A cluster is only created or resumed when you pick something that needs it.
   Locally, it offers to pause other clusters so they don't compete for CPU. Nothing is deleted.

### The menu

```
══════════════════════════════════════════════════════════════════════════════
                            GPU CLOUD SUPPORT LAB
                    Running: locally (kind in Docker, free)
══════════════════════════════════════════════════════════════════════════════

─── PART 1 · Kubernetes fundamentals workshop ────────────────────────────────
   a   Full workshop (exercises 1-4)        about 15 min
   1   StatefulSet                          stable names and storage
   2   DaemonSet                            node monitoring agent
   3   Pod storage                          emptyDir vs PVC
   4   OOMKilled                            runbook, Linux on the node
   Break-fix tickets (hints only, no walkthrough)
   5   PVC stuck Pending                    storage
   6   Pod stuck Pending                    scheduling

─── PART 2 · GPU incident lab ────────────────────────────────────────────────
   g   Next ticket, guided                  not scored, hints welcome
   n   Next ticket, pick the problem type   scored and timed
   l   Linux drills                         no cluster needed
   s   Your score by category

─── CLUSTER · Housekeeping ───────────────────────────────────────────────────
   p   Pause the cluster                    local only; saves CPU
   r   Restart the lab                      quick, clear scores, or full reset
   d   Delete the workshop cluster          on AWS this stops the charges
   q   Quit
──────────────────────────────────────────────────────────────────────────────
```

| Option | What it does |
|---|---|
| `a` | Runs exercises 1 to 4 back to back, with a pause between each. About 15 minutes. |
| `1` to `4` | Runs one guided exercise. Pick these to practise one topic. |
| `5`, `6` | Breaks something and gives you a ticket. No walkthrough: you investigate in another terminal. |
| `g` | Opens a random GPU-cloud customer ticket in guided mode: not scored, use hints freely. Builds the Part 2 cluster first if needed. |
| `n` | Asks for a problem type (GPU, workloads, networking, storage, nodes and Linux, RBAC, resource limits, observability, or any), then opens a scored, timed ticket. |
| `l` | Linux admin drills in a small Docker container. No cluster needed. |
| `s` | Your Part 2 results by category, and which categories you haven't tried. |
| `p` | Local: stops the workshop cluster's container. It uses no CPU while paused, and your work is kept. Not available on AWS: an EKS control plane bills while it exists. |
| `r` | Restart the lab. **1 Quick:** cleans the Part 1 exercises and closes any open Part 2 ticket; scores and clusters stay. **2:** quick reset and clears Part 2 scores, tickets and reports (a backup is kept in `.lab-state/backup-*`). **3 Full:** deletes the local `workshop` and `gpu-lab` clusters and clears scores; the next pick rebuilds them. 2 and 3 ask you to type `yes`. Same as `./start.sh reset`. |
| `d` | Deletes the Part 1 cluster. Your other clusters are not touched. On AWS it runs `workshop/aws/down.sh`. |
| `q` | Quits. Clusters keep running until you pause or delete them. On AWS it reminds you it's still billing. |

### Keys inside a Part 1 exercise

Each step prints a **Why** line and the exact command, then waits:

| Key | Does |
|---|---|
| `Enter` | Runs the command and shows a **Look at** line saying what to check in the output |
| `s` | Skips this step |
| `m` | Goes back to the menu |

### Keys inside a Part 1 break-fix ticket

| Key | Does |
|---|---|
| `c` | Checks your fix. Says "Fixed" or "Not fixed yet" |
| `h` | Shows the next hint (three per ticket, each more specific) |
| `g` | Gives up and shows the answer |
| `m` | Back to the menu (the broken resources stay, so you can keep going) |

To investigate, open a second terminal and run `kubectl config use-context kind-workshop`
(or `k8s-workshop-aws` on AWS) first.

### Keys inside a Part 2 ticket

| Key | Does |
|---|---|
| `t` | Shows the customer ticket again |
| `h` | Next hint, 1 to 4: which layer, what evidence, which command, likely cause |
| `v` | Runs the customer-facing checks (never reveals the cause) |
| `s` | Submits: checks the real environment is fixed and your incident report is filled in, records your time |
| `r` | Reveals the full explanation (recorded on the incident) |
| `x` | Abandons the ticket and restores the baseline |
| `m` | Back to the menu; the ticket stays open (`./lab ticket` shows it again) |

Investigate in a second terminal with context `kind-gpu-lab` (local) or `gpu-lab` (AWS).

### Shortcuts

```bash
./start.sh local all    # Part 1 exercises 1-4 locally, no menu
./start.sh aws 4        # one Part 1 exercise or ticket (1 to 6) on AWS
./start.sh reset        # restart the lab: quick, clear scores, or full reset
./lab next --guided     # Part 2 directly, once its cluster is up (./lab --help for all commands)
```

### Keep your laptop cool

- Run one part at a time. The launcher pauses the other local cluster when it starts one.
- When you're done, press `p` (pause) or `d` (delete), then quit Docker Desktop.
- Pause the Part 2 cluster by hand with `docker stop gpu-lab-control-plane gpu-lab-worker gpu-lab-worker2`.
  The launcher resumes it next time you pick a Part 2 option.

---

# Part 1: Kubernetes fundamentals workshop

Prefer to type everything yourself? The manual steps are below. Run them from the repo root.

## Setup (manual)

Local:

```bash
kind create cluster --config workshop/kind-workshop.yaml
kubectl config use-context kind-workshop
kubectl apply -f workshop/00-namespace.yaml
```

AWS: run `workshop/aws/up.sh` (it sets the context), then:

```bash
kubectl config use-context k8s-workshop-aws
kubectl apply -f workshop/00-namespace.yaml
```

**What you should see:** `kubectl get nodes` shows one `Ready` node: `workshop-control-plane`
locally, or `ip-10-77-...ec2.internal` on AWS.

The commands below use the local node name `workshop-control-plane` and `docker exec`. On AWS,
replace `docker exec workshop-control-plane <command>` with:

```bash
kubectl debug node/<node-name> -n workshop -it --profile=sysadmin --image=busybox:1.36 -- chroot /host <command>
```

This starts a pod on the node with the node's filesystem at `/host`. `chroot /host` runs the command
as if you'd logged in to the node. Delete the `node-debugger-...` pods afterwards
(`kubectl -n workshop get pods`). The launcher does this for you.

---

## Exercise 1: StatefulSet

A StatefulSet gives each pod a fixed name and its own disk. Databases and anything that needs
"I am replica 0" use it.

```bash
kubectl apply -f workshop/01-statefulset/statefulset.yaml
kubectl -n workshop rollout status statefulset/web
kubectl -n workshop get pods,pvc -l app=web
kubectl -n workshop exec web-0 -- cat /data/boot.log
kubectl -n workshop delete pod web-0
kubectl -n workshop wait --for=condition=Ready pod/web-0
kubectl -n workshop exec web-0 -- cat /data/boot.log
```

**What you should see:** pods `web-0` and `web-1`, PVCs `data-web-0` and `data-web-1` `Bound`.
After deleting `web-0`, it comes back with the same name and its log has two lines.

## Exercise 2: DaemonSet as a node monitoring agent

A DaemonSet runs one copy of a pod on every node. A GPU cloud runs several of these on every
node: GPU health checks, a DCGM metrics exporter, a log shipper, the device plugin. When a node
joins, it gets the agents automatically. `node-agent` is a tiny version: it reads the node's own
`/proc` (mounted read-only) and prints available memory and load every 15 seconds. It tolerates
every taint, so it also lands on tainted nodes like the control plane or GPU nodes.

```bash
kubectl apply -f workshop/02-daemonset/node-agent.yaml
kubectl -n workshop get daemonset node-agent
kubectl -n workshop get pods -l app=node-agent -o wide
kubectl -n workshop logs daemonset/node-agent --tail=3
```

**What you should see:** `DESIRED 1  READY 1` (one node, one agent), and lines like
`node=workshop-control-plane mem_available_mib=4070 load1=3.44`.

When supporting a customer, a DaemonSet with `READY` lower than `DESIRED` means some node is
missing its agent. `-o wide` shows which.

## Exercise 3: Pod storage, emptyDir vs PVC

Two pods do the same thing: append a timestamp to `/data/notes.txt` on start. One writes to an
`emptyDir`, the other to a PVC that uses the cluster's default StorageClass (`standard` on kind, `gp3` on AWS).

```bash
./workshop/03-pod-storage/demo.sh
```

The script creates both pods, shows the file, deletes both pods, recreates them, and shows
the file again.

**What you should see:** after the recreate, `writer-emptydir` has one line and `writer-pvc`
has two.

**Why:** an `emptyDir` is created when the pod is scheduled and deleted with the pod. It's
scratch space, fine for caches and temp files. A PVC is its own object with its own lifecycle:
the pod only borrows it. Delete the pod and the PVC, and the data on it, stays until someone
deletes the PVC. For model checkpoints or anything a customer can't lose, use a PVC.

## Exercise 4: OOMKilled ticket

**Ticket:** "Our inference pod keeps restarting. Nothing in our code changed."

### Setup: metrics-server (once per cluster)

`kubectl top` needs metrics-server. On kind it also needs `--kubelet-insecure-tls`, because
kind's kubelet certificate has no IP address in it. Use this flag on local labs only.

```bash
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
kubectl -n kube-system rollout status deployment/metrics-server
```

Wait about 30 seconds, then `kubectl top node` should print numbers.

### Break it

```bash
kubectl apply -f workshop/04-oomkilled/memory-hog.yaml
```

The app loads 150 MiB. Its memory limit is 64Mi.

### Runbook (in this order)

| # | Command | My first check is X because Y |
|---|---|---|
| 1 | `kubectl -n workshop get pods` | My first check is `get pods` because it shows status and restart count for every pod at once. |
| 2 | `kubectl -n workshop describe pod <pod>` | Next is `describe` because `Last State` says why the container died and `Limits` shows its memory cap. |
| 3 | `kubectl -n workshop logs <pod> --previous` | Then the previous logs, because they show what the crashed run printed before it died. |
| 4 | `kubectl top pod -n workshop` and `kubectl top node` | Then `top`, because it shows real usage against the limit and whether the node itself is short. |
| 5 | `docker exec workshop-control-plane free -h` | On the node, `free -h` first, because `available` tells me if the whole node is low on memory. |
| 6 | `docker exec workshop-control-plane cat /proc/meminfo` | Then `/proc/meminfo`, because it has the exact counters `free` is built from. |
| 7 | `docker exec workshop-control-plane top -b -n 1 -o %MEM` | Then `top`, because it shows which processes hold the most memory right now. |
| 8 | `docker exec workshop-control-plane df -h` | Then `df -h`, because a full disk causes evictions and crashes that look similar. |
| 9 | `docker exec workshop-control-plane journalctl -u kubelet --no-pager` | Then the kubelet log, because it records every restart and back-off it applied. |
| 10 | `docker exec workshop-control-plane sh -c "dmesg \| grep -i oom"` | Last, `dmesg`, because the kernel's OOM killer logs which process it killed and which limit it hit. |

On kind the node is a Docker container, so `docker exec` replaces SSH. On AWS, use the
`kubectl debug node/... -- chroot /host` form from [Setup](#setup-manual).

**What you should see:**

- `get pods`: `STATUS` flips between `OOMKilled` and `CrashLoopBackOff`, `RESTARTS` climbing.
- `describe`: `Last State: Terminated, Reason: OOMKilled, Exit Code: 137`, `Limits: memory: 64Mi`.
- `logs --previous`: `loading model weights: allocating 150 MiB` and no `loaded` line.
  On this kind version it sometimes says `unable to retrieve container logs`: the kubelet has
  already removed that run. Plain `kubectl logs <pod>` then shows the latest crash.
- `top pod`: `memory-hog` is often missing, because it dies before metrics-server samples it.
  `top node`: the node is far from full.
- `free -h`: several GiB `available`.
- `journalctl -u kubelet`: `CrashLoopBackOff: back-off ... restarting failed container=app`.
- `dmesg`: `Memory cgroup out of memory: Killed process ... (python)`.

### Fix it

```bash
diff workshop/04-oomkilled/memory-hog.yaml workshop/04-oomkilled/memory-hog-fixed.yaml
kubectl apply -f workshop/04-oomkilled/memory-hog-fixed.yaml
kubectl -n workshop rollout status deployment/memory-hog
```

Wait a minute, then confirm:

```bash
kubectl -n workshop get pods -l app=memory-hog
kubectl -n workshop logs deploy/memory-hog
kubectl top pod -n workshop -l app=memory-hog
```

**What you should see:** `1/1 Running`, `RESTARTS 0`, the log ends with `loaded, serving`,
and `top` shows about 153Mi used against the new 256Mi limit.

---

## Break-fix tickets (no walkthrough)

Run them from the launcher (options 5 and 6) to get a ticket, progressive hints and a
"check my fix" button. Or apply them yourself:

```bash
kubectl apply -f workshop/05-break-fix/pvc-wrong-class.yaml   # "scratch-writer has been Pending for 10 minutes"
kubectl apply -f workshop/05-break-fix/pod-too-big.yaml       # "big-job never starts"
```

Answers are in the answer key at the bottom.

## What went wrong?

| Symptom | How to diagnose |
|---|---|
| **PVC stuck `Pending`** | `kubectl -n workshop describe pvc <name>`, read `Events`. `storageclass "X" not found` means a typo or missing class: compare with `kubectl get storageclass`. On kind, `WaitForFirstConsumer` means the PVC stays `Pending` until a pod uses it, which is normal. |
| **Pod `Pending`** | `kubectl -n workshop describe pod <name>`, read `Events` at the bottom. `Insufficient memory` or `cpu`: the requests don't fit; compare with `kubectl describe node` under `Allocated resources`. `unbound PersistentVolumeClaims`: go fix the PVC first. `untolerated taint`: the pod needs a toleration. |
| **`CrashLoopBackOff`** | The container starts and exits. `describe pod` for `Last State` and `Exit Code` (137 = killed, often OOM; 1 = app error), then `logs --previous` for the app's own error. |
| **metrics-server not ready** (`Metrics API not available`) | `kubectl -n kube-system logs deploy/metrics-server`. `x509: cannot validate certificate ... doesn't contain any IP SANs` means it needs `--kubelet-insecure-tls` on kind. Right after install, wait 30 to 60 seconds for the first scrape. |
| **`unable to retrieve container logs`** with `--previous` | The kubelet already cleaned up that run. Use `kubectl logs <pod>` without `--previous`, or check `dmesg` and `describe` for the exit reason. |

# Part 2: GPU incident lab

You're on the support team of a GPU cloud. Three fictional customers run on the cluster:

| Customer | Namespace | Real workloads | Simulated |
|---|---|---|---|
| **Atlas AI** (training) | `atlas-ai` | checkpoint writer on a PVC | 4-GPU H100 training workers, 2-GPU A100 eval |
| **Meridian Intelligence** (inference) | `meridian-intelligence` | Python inference API (2 replicas), probes, metrics, traffic generator | — |
| **Vector Research** (pipelines) | `vector-research` | Redis feature store, ETL CronJob with its own ServiceAccount, NetworkPolicy isolation | — |

The cluster has real Linux workers plus four simulated GPU nodes (KWOK): two with 8 x "H100" and two
with 8 x "A100". A device-plugin simulator advertises `nvidia.com/gpu`, and a DCGM-style exporter
produces synthetic GPU metrics, including XID errors. Prometheus and Grafana run in `monitoring`.

### How a ticket works

1. `./lab next` (or `g` / `n` in the launcher) restores a healthy baseline, breaks one thing, and
   prints a customer ticket with org, cluster, namespace, priority and the customer's own words.
2. You investigate with `kubectl`, Grafana and the node shell, and fix it.
3. `./lab verify` runs the customer's own checks. `./lab submit` checks the fix is real and your
   incident report (`incident-reports/INC-xxxx.md`, template generated per ticket) is filled in.
4. `./lab reveal` shows the root cause, remediation, verification, and who owns the problem
   (customer, provider, or shared).

The 29 tickets cover GPU scheduling (insufficient GPUs, wrong GPU model, untolerated taint, quota),
GPU node management (device plugin down, cordoned nodes, node lifecycle), GPU hardware health (XID
errors), node NotReady, workloads (CrashLoopBackOff, OOMKilled, probes, missing Secret, image pull),
networking (Service selector, targetPort, NetworkPolicy blocking DNS, CoreDNS outage, load
balancing), storage (PVC Pending, volume affinity), RBAC and tenant isolation, resource limits, and
observability. `./lab list` shows them all.

**Don't open `simulator/scenarios/` or `simulator/answer-keys/`**: they contain the answers.

### Lab CLI

| Command | What it does |
|---|---|
| `./lab start` | Check the lab cluster and baseline health |
| `./lab next [--guided] [--category TEXT] [--id ID]` | Restore baseline, break one thing, print the ticket |
| `./lab ticket` / `./lab status` | Show the ticket again / time spent vs. SLA |
| `./lab hint` | Progressive hints 1 to 4 |
| `./lab verify` / `./lab submit` / `./lab reveal` | Customer checks / submit your fix and report / full explanation |
| `./lab reset` / `./lab redo` | Abandon the ticket / redo the last one solo |
| `./lab score` / `./lab list` | Results by category / all tickets |
| `./lab linux up\|list\|start ID\|hint\|check\|shell` | Linux admin drills in a Docker container |

### Setup (manual)

```bash
scripts/local-up.sh     # local: builds the kind cluster and platform (~10 min)
./lab start
```

AWS: see [AWS: create and delete](#aws-create-and-delete) above.

---

## Study material

- **[LINUX.md](LINUX.md):** Linux troubleshooting cheat sheet: memory, disk, processes, logs, networking, permissions.
- **[training/](training/):** support playbook, customer response templates, concept Q&A, GPU/HPC primer, command cheat sheets.
- **[docs/lab-vs-production.md](docs/lab-vs-production.md):** what the lab simulates and what it can't (InfiniBand, RDMA, DPUs).
- **[docs/cost-and-safety.md](docs/cost-and-safety.md)** and **[docs/eks-original.md](docs/eks-original.md):** the AWS setup in detail.

## Clean up

Local:

```bash
kubectl --context kind-workshop delete namespace workshop   # keep the Part 1 cluster, remove the exercises
kind delete cluster --name workshop                         # remove the Part 1 cluster
scripts/local-down.sh                                       # remove the Part 2 cluster
```

AWS (stops the charges):

```bash
workshop/aws/down.sh     # Part 1
scripts/down.sh          # Part 2
```

## Demo walkthrough (3 minutes)

| Time | Show | Say |
|---|---|---|
| 0:00 to 0:20 | This README, the launcher menu (`./start.sh`) | "A support lab a team can hand a new hire. One launcher, guided steps, local or AWS." |
| 0:20 to 0:40 | Exercise 3 result: emptyDir 1 line, PVC 2 lines | "emptyDir dies with the pod, a PVC outlives it. This is why checkpoints go on a PVC." |
| 0:40 to 0:55 | `get daemonset node-agent`, `logs` | "One agent per node, the same pattern as GPU health and DCGM exporters." |
| 0:55 to 2:05 | Exercise 4: `get pods`, `describe` (OOMKilled, 137), `top`, `free -h`, `dmesg`, then the fix | Say each "my first check is X because Y" line. The node has memory, so it's the container limit. |
| 2:05 to 2:45 | Part 2: `n`, pick GPU, show the ticket, `h` for a hint | "Real customer-style tickets on simulated GPU nodes, scored and timed." |
| 2:45 to 3:00 | [LINUX.md](LINUX.md), `s` for the score | "Cheat sheets and progress tracking for practice." |

Start exercise 4 about two minutes before recording so the crash loop is already visible. Don't
run both clusters at once while recording.

---

## Part 1 answer key

**Exercise 1.** `web-0` keeps its name and is reattached to `data-web-0`, so its boot log
survives the delete. A Deployment's pods get random names and would share or lose the volume.

**Exercise 2.** `DESIRED` equals the number of schedulable nodes the DaemonSet's tolerations
allow. With one node it's 1. Add a node and a new agent pod appears on it.

**Exercise 3.** `writer-emptydir` shows only the new timestamp. `writer-pvc` shows both the
old and new timestamps, because the PVC kept the file while no pod was using it.

**Exercise 4.** The container needs about 150 MiB and is limited to 64Mi. The kernel's OOM
killer stops it with SIGKILL (exit code 137 = 128 + 9). `dmesg` says `Memory cgroup out of
memory`, so this is the container's limit, not the node running out. The node had several GiB
available. Fix: raise the limit above real usage (256Mi here) in the manifest and re-apply.
Then confirm `RESTARTS 0` and usage under the limit for a few minutes.

**Break-fix: PVC stuck Pending.** `scratch-pvc` asks for StorageClass `fast-ssd`, which
doesn't exist (`kubectl get storageclass` shows `standard` on kind, `gp3` on AWS). A PVC's
class can't be changed in place: delete the pod and the PVC, set `storageClassName` to the
default class (or remove the line), and re-apply.

**Break-fix: Pod Pending.** `big-job` requests 64Gi of memory, the node has far less (about 8Gi on kind, 4Gi on the AWS t3.medium), so the
scheduler reports `Insufficient memory`. Requests can't be changed on a running pod: delete
it, lower `requests.memory` (for example `64Mi`), and re-apply.
