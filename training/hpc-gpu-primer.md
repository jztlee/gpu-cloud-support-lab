# HPC / GPU primer for GPU cloud support

> These concepts can't be faithfully simulated in the lab. Learn them so you can **talk** about them accurately,
> and be honest that your hands-on GPU practice used simulated nodes.

## The GPU node stack (bottom → top)
| Layer | What it is | Who owns it on a managed GPU cloud |
|---|---|---|
| GPU hardware (H100/A100/GB200/GB300, NVLink, NVSwitch) | The chips; NVLink connects GPUs *inside* a node at very high bandwidth | The provider |
| NIC / InfiniBand HCA, BlueField DPU | Node-to-node fabric; DPU handles isolation/offload | The provider |
| Kernel driver + NVML | `nvidia.ko` plus the user-space library tools use to query GPUs | The provider (customer may pin the version per node pool) |
| GPU Operator / device plugin | Installs and manages the stack; advertises `nvidia.com/gpu` to Kubernetes | Provider-managed (**don't install your own**) |
| DCGM / dcgm-exporter | Health and telemetry; Grafana GPU metrics | The provider |
| CUDA runtime in the container | Comes with the customer's image (e.g. PyTorch) | Customer |
| Training code, NCCL settings, checkpointing | The workload | Customer |

## Tools to know
- `nvidia-smi`: GPUs, memory, utilisation, processes, driver/CUDA version. `nvidia-smi -q` gives details (ECC, retired pages). `nvidia-smi topo -m` shows the NVLink/PCIe/NIC topology.
- `dcgmi diag -r 3`: active hardware diagnostics. `dcgmi health`: health watches. dcgm-exporter feeds Prometheus with metrics like `DCGM_FI_DEV_GPU_UTIL`, `DCGM_FI_DEV_FB_USED` and `DCGM_FI_DEV_XID_ERRORS`.
- `dmesg | grep -i xid` / `journalctl -k`: where XID errors appear on the node.
- InfiniBand: `ibstat` / `ibv_devinfo` (port state Active, rate), `ib_write_bw` (perftest bandwidth).
- **nccl-tests** (`all_reduce_perf`): the standard multi-GPU / multi-node bandwidth sanity check.

## XID errors: who acts on a managed GPU cloud (typical provider classification)
| XID | Meaning | Typical classification | What happens / who acts |
|---|---|---|---|
| 13, 31, 43 | Graphics exception, GPU memory page fault, GPU stopped | Application | Customer debugs the code (`compute-sanitizer` for 31) |
| 45, 137 | Follow-on errors | Follow-on | Look for the EARLIER XID or the first crashed rank |
| 48 | Uncorrectable double-bit ECC | Hardware | Provider automation cordons and **reboots immediately** (non-interruptible pods are evicted too); not straight to RMA |
| 63, 160 | Row remap / channel retirement event | Hardware | **Pending** reboot: cordon, wait for non-interruptible work to finish |
| 64 | Row remap pending or failed | Depends on message | If the remap failed: cordon for hardware triage |
| 79 | GPU has fallen off the bus | Hardware | Node taken out of service automatically (triage, replacement) |
| 94 | Contained memory error | Workload impact | Restart the job; an isolated 94 needs no node reset |
| 95 | Uncontained memory error | Uncertain | Often unclean job teardown; the provider reboots the node |
| 109, 119 | Context-switch timeout, GSP RPC timeout | Platform | Diagnostics collected + reboot; repeats lead to triage |
| 145 | NVLink data-layer error | Uncertain | Often transient; ticket if it persists across nodes |
| 149 | NVLink link events | Hardware/firmware | Depends on subcode; ticket if jobs keep failing on one node |

Read XIDs on the node: `dmesg -T | grep -i xid` / `journalctl -k | grep -i xid`.
**Support move:** hardware XID → provider automation usually already acted (check the node's state label). Tell the customer what happened and to resume from checkpoint, and escalate if the automation didn't act or the code recurs. App XID → share the evidence and help the customer debug.

## Node lifecycle on a managed GPU cloud (lifecycle controller)
- Labels: `node.gpu-cloud.lab/state` (current) and `node.gpu-cloud.lab/pending-state` (where it's going). States include `production`, `production-reboot`, `production-collect-reboot`, `production-powercycle`, `production-powerreset`, `production-powerdrain`, `production-triage`, `triage`, and failure variants such as `production-reboot-fail`.
- **Immediate transitions** (XID 48 → reboot, XID 79 → triage, thermal): evict right away, including non-interruptible pods (default drain timeout 3 min for the reboot case).
- **Pending transitions** (XID 63, XID 160): the node is cordoned with annotation `node.gpu-cloud.lab/cordonReason=PendingExitProduction`, and the move waits until non-interruptible pods finish.
- Pod labels that control this:
  - `qos.gpu-cloud.lab/interruptable: "true"` (spelled that way): the pod may be interrupted without waiting.
  - `qos.gpu-cloud.lab/graceful-interruptible: "true"`: the drain starts, but the maintenance waits for the pod to terminate (up to `terminationGracePeriodSeconds`).
  - `qos.gpu-cloud.lab/explicit-eviction: "true"`: uses the Eviction API, honours PodDisruptionBudgets, retries if blocked.
- **Common trap:** a pod in **CrashLoopBackOff still has phase Running**, so it counts as active, non-interruptible work and can hold a node cordoned in a pending transition **indefinitely**. Fix: the customer deletes the pod or labels it interruptible.
- **Triage:** cordon + NoSchedule taint, then the node is replaced, with a 20–40 min gap unless **prefill** is on. A node that needs the full onboarding test suite can take ~48 h to return.
- Inspect: `kubectl describe node <n>` (labels, annotations, taints, conditions), `kubectl events --for=node/<n>`.

## HPC Verification vs Node Health Check (NHC)
- **HPC Verification:** at the top of each hour, on **idle** nodes only (no customer pod holding a GPU), it runs tests for silent data corruption, precision performance regressions and thermal soak. Trigger it manually: `cwic node verify <node>`. A busy node is skipped and retried the next hour. Don't put **NoExecute** taints on nodes, because verification pods don't tolerate them (NoSchedule/PreferNoSchedule are fine).
- **NHC** is a separate health-check mechanism. In Slurm on Kubernetes, its failures show up as Slurm drain reasons starting with `NHC:`.

## Distributed training and NCCL
- Data-parallel training: every GPU computes gradients, then an **all-reduce** (via NCCL) averages them. Every step waits for the **slowest rank**, so one bad GPU or link slows the whole job (lab `gpu-xid`).
- Inside a node, NCCL uses NVLink/NVSwitch. Across nodes it uses **InfiniBand with RDMA** (GPUDirect RDMA: the NIC reads and writes GPU memory directly, bypassing the CPU).
- Common NCCL tickets and what to check:
  - **Timeouts / hangs**: a dead rank, a network partition, or a mismatched world size (`--nnodes`). Check every pod is Running, look for XIDs, look at NCCL logs.
  - **Very slow multi-node**: NCCL fell back to TCP sockets instead of IB. Set `NCCL_DEBUG=INFO` and look for `NET/IB` vs `NET/Socket`. Check `NCCL_IB_HCA` and `NCCL_SOCKET_IFNAME`, and that the pod requests the RDMA/IB resources.
  - **`unhandled system error`**: often IB port down or a misconfigured HCA. Run `ibstat` on the node, which is provider-side.
- **SHARP**: in-network reduction on IB switches. It is often **not enabled by default**, and `NCCL_COLLNET_ENABLE` defaults to 0. Loading the plugin alone doesn't enable it.

### Typical NCCL configuration on a GPU cloud
- `NCCL_SOCKET_IFNAME=eth0` (front-end interface), `NCCL_IB_HCA` (the provider's IB device names), `NCCL_DEBUG=INFO` for diagnosis.
- `NCCL_IB_RETRY_CNT` maxes out at **7**: the field is 3 bits, so 8+ wraps to a tiny value. A classic misconfiguration.
- Leave `NCCL_NET_PLUGIN` unset on InfiniBand. All ranks must use matching settings.
- Pods must request the RDMA/InfiniBand device resource described in the provider's GPUDirect RDMA guide (often `rdma/ib`; confirm the exact name in the docs).
- NVL72 systems: keep the job inside one NVLink domain (node label `nvidia.com/gpu.clique`).

### Playbook: "multi-node training is slow"
1. Baseline with nccl-tests `all_reduce_perf` (bus bandwidth vs expected).
2. NCCL log says `NET/IB`? `NET/Socket` means TCP fallback, roughly 10× slower.
3. `ibstat` on the nodes: any port Down?
4. Check the RDMA resource request and the env vars above.
5. NVLink domain placement on NVL72.
6. Bisect nodes (run on halves) to find a bad HCA or straggler.

### Playbook: NCCL errors / hangs
- **NCCL error 6 (remote error):** a peer died. Find the **first** rank that failed; the others are collateral damage.
- **WorkNCCL watchdog timeout:** rule out dataloader or storage starvation first, then a crashed rank, and suspect the fabric last.
- Get per-rank logs, `dmesg` XIDs on each node, and confirm RDMA is in use.

## Slurm on Kubernetes (Slurm on Kubernetes)
- Each Slurm compute node is a **slurmd pod pinned 1:1 to a Kubernetes node**. Login nodes are SSH-reachable pods. A **Syncer** mirrors state both ways, so a not-ready pod shows as a drained Slurm node, and vice versa.
- Pods using the **Slurm-on-Kubernetes pod scheduler** are scheduled by Slurm. Pods on the default scheduler are invisible to Slurm.
- `topology.conf` is generated from IB/NVLink node labels.
- Commands: `sinfo` (partitions and node states), `sinfo -R` (**drain reasons**), `squeue` (jobs, with the reason column: `Resources`, `Priority`, `ReqNodeNotAvail`), `scontrol show node <n>`, `scontrol show job <id>`, `scontrol update nodename=<n> state=resume` (an admin action).
- Drain reasons you'll see: `NHC: ...` (e.g. `NHC: check_file_test: -e /dev/infiniband returned 1` = IB device missing), `prolog pre-hook failed`, `scheduler: k8s pod deletion timeout`, `batch job complete failure`, `k8s:*`. A node marked `slurm:verify-undrain` returns to service when HPC Verification passes.
- **Exit codes** (128 + signal number):
  - **137** = SIGKILL (9): OOMKilled, liveness kill, preemption with GraceTime 0, node drain. Check `lastState.terminated.reason`.
  - **139** = SIGSEGV (11): app crash or GPU driver issue. The *same GPU every time* points to hardware.
  - **143** = SIGTERM (15): graceful preemption, scale-down, time limit, cancel.

## InfiniBand vs Ethernet / RoCE
InfiniBand is lossless, credit-based and RDMA-native, with very low latency. Large GPU clouds typically build a non-blocking fat-tree. **RoCE** is RDMA over Converged Ethernet. Providers often expose fabric topology as **node labels**, so jobs can be placed close together.

## Scheduling at scale: Kueue
- **Kueue**: a Kubernetes-native job queue with quotas and ResourceFlavors (GPU types). It's usually installed from a Helm chart. Pending with no events may mean the job is waiting in Kueue: `kubectl get workloads`.

## GPU memory vs system memory
GPU memory (HBM, 80 GB on H100/A100 80GB) holds the model, activations and optimizer state. "CUDA out of memory" is an **application** error (reduce the batch size, use activation checkpointing). A container **OOMKilled** (exit 137) is **system RAM** hitting its cgroup limit. That's a different fix: raise the memory limit or reduce dataloader workers.

## Honest one-liner about lab experience
> "I haven't operated InfiniBand or physical H100s. I've studied how NCCL uses IB/RDMA and practised the support workflow on simulated GPU nodes. For a slow multi-node job, the first thing I'd check is whether NCCL is actually on the IB transport."

