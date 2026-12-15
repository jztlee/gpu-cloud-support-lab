# gpu-cloud-support-lab: original AWS EKS setup

> **History.** The lab started on AWS EKS and later moved to a local kind cluster
> (`scripts/local-up.sh`). This page is the original README, kept for reference.
> The current README is [../README.md](../README.md).

A disposable AWS EKS environment for practising **GPU-cloud technical support**: customer tickets,
real Kubernetes/Linux/network/storage failures, simulated GPU scheduling and GPU health incidents,
and scored incident reports.

> **Honesty note.** This is a personal training lab for GPU-cloud technical support. It runs on
> Amazon EKS and does not reproduce any provider's proprietary infrastructure. GPU nodes, GPUs,
> drivers and GPU metrics are **simulated**. Nothing here is production experience.
> See [lab-vs-production.md](lab-vs-production.md).

## Architecture (Stage 1)

```
AWS account (us-east-1) — everything named gpu-lab-* and tagged Project=gpu-cloud-support-lab
└── VPC 10.42.0.0/16 (2 public subnets, IGW, NO NAT gateway, NO load balancers)
    └── EKS "gpu-lab" (API endpoint restricted to the operator's IP /32; auth via AWS SSO, no static keys)
        ├── REAL workers: 2 × t3.large AL2023 (managed node group) — shell via SSM Session Manager, no SSH
        │   ├── VPC CNI with NetworkPolicy enforcement, CoreDNS, kube-proxy, Pod Identity, EBS CSI (gp3)
        │   ├── monitoring: kube-prometheus-stack (Prometheus, Grafana, Alertmanager) — port-forward only
        │   ├── kwok-controller            (drives the simulated nodes)
        │   ├── gpu-sim/nvidia-device-plugin-sim  (advertises nvidia.com/gpu on simulated nodes; NVML checks)
        │   ├── gpu-sim/dcgm-exporter-sim         (synthetic DCGM-style GPU metrics, simulated="true")
        │   └── customer workloads that really execute (APIs, Redis, ETL jobs, checkpoint writer)
        └── SIMULATED GPU nodes (KWOK, API objects only — nothing executes on them)
            ├── gpu-h100-node-01/02   8 × "H100 80GB" each  (taints: nvidia.com/gpu, lab.gpu-cloud/simulated)
            └── gpu-a100-node-01/02   8 × "A100 80GB" each
Expiry reaper: EventBridge Scheduler → Lambda deletes node group + cluster after ExpiresAt.
```

| Customer | Namespace | Real | Simulated |
|---|---|---|---|
| **Atlas AI** (training) | `atlas-ai` | checkpoint writer on EBS PVC | 2×4-GPU H100 training workers, 2-GPU A100 eval |
| **Meridian Intelligence** (inference) | `meridian-intelligence` | Python inference API (2 replicas), probes, metrics, traffic generator | — |
| **Vector Research** (pipelines) | `vector-research` | Redis feature store on EBS, ETL CronJob with its own ServiceAccount, NetworkPolicy isolation | — |

## Quick start

```bash
aws sso login                                    # or aws configure; credentials stay in ~/.aws
scripts/up.sh 10                                 # provision; auto-expires in 10 h  (~20-25 min)
./lab start                                      # baseline health check
./lab next                                       # first customer ticket
```

### Access
- **kubectl**: `scripts/up.sh` creates context `gpu-lab` (exec auth through your AWS profile).
- **Grafana**: `kubectl -n monitoring port-forward svc/kps-grafana 3000:80` → http://localhost:3000,
  user `admin`, password: `kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d`
- **Prometheus**: `kubectl -n monitoring port-forward svc/kps-prometheus 9090`
- **Real worker shell (Linux exercises)**: needs the Session Manager plugin
  (`brew install --cask session-manager-plugin`), then
  `aws ssm start-session --target $(kubectl get node <node> -o jsonpath='{.spec.providerID}' | cut -d/ -f5)`
- **Node debug pod** (alternative while the kubelet works): `kubectl debug node/<node> -it --image=public.ecr.aws/docker/library/busybox:1.36`

## Training CLI

| Command | What it does |
|---|---|
| `lab start` | Verify the lab context and baseline health |
| `lab next [--id X] [--category gpu]` | Restore baseline, inject one incident, print the customer ticket |
| `lab ticket` / `lab status` | Re-print ticket / elapsed time vs SLA |
| `lab hint` | Progressive hints 1-4 (layer → evidence → command → likely cause) |
| `lab verify` | Customer-facing checks (never reveals the cause) |
| `lab submit` | Validates the real environment + your report, records time to resolution |
| `lab reveal` | Full explanation (recorded on the incident) |
| `lab reset` | Abandon current incident and restore baseline |
| `lab score` / `lab list` | Progress by category / scenario catalogue |
| `lab destroy` | Runs `scripts/down.sh` |

Every simulator action uses `--context gpu-lab` **and** refuses to run unless that context's API
server equals the endpoint recorded at deploy time — switching your current context can't redirect it.

Incident reports go in `incident-reports/INC-xxxx.md` (template generated per incident). See incident-reports/README.md
for the 100-point rubric (RCA 25, methodology 20, remediation 20, verification 15,
communication 10, documentation 10).

**Learners: don't open `simulator/scenarios/` or `simulator/answer-keys/`** — they are the answers.

## Scenarios (Stage 1: 17)

GPU scheduling & node management (P1): insufficient GPUs, wrong GPU model selector, untolerated GPU
taint, GPUs no longer advertised (device plugin), cordoned nodes, real node NotReady, GPU quota
exhaustion, simulated GPU XID/health fault.
Workloads (P2): CrashLoopBackOff, OOMKilled, failed readiness probe, missing Secret, ImagePullBackOff.
Networking & storage (P3): wrong Service selector, NetworkPolicy blocking DNS, PVC Pending.
Identity (P5): ServiceAccount RBAC failure.

## Cost & teardown
See [docs/cost-and-safety.md](cost-and-safety.md). Teardown: `scripts/down.sh` (deletes PVCs,
`terraform destroy`, then prints an inventory that must be empty). `scripts/inventory.sh` lists
everything the lab owns at any time.

## Layout
```
terraform/environments/lab   VPC, EKS, nodes, add-ons, budget        terraform/modules/expiry-reaper
kubernetes/platform          namespaces, gp3 class, probe, tenant RBAC
kubernetes/customers         the three customers                      kubernetes/workloads/apps  app code
gpu-simulation               KWOK nodes, device-plugin & DCGM simulators
observability                Helm values, alert rules, Grafana dashboard
simulator/{engine,scenarios,validators,answer-keys}   the lab CLI
scripts                      up / deploy-platform / down / inventory
docs  training  tickets  incident-reports
```
