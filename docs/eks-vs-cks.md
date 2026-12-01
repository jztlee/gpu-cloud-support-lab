# Amazon EKS lab vs. CoreWeave CKS — what is and isn't faithful

Sources: CoreWeave public docs (products/cks; support/what-coreweave-manages; CKS support articles
"Why is my pod stuck in Pending" and "Why are my pods not scheduling on GPU nodes"), read 2026-12-01.

| Area | CoreWeave CKS (public docs) | This lab |
|---|---|---|
| Nodes | Kubernetes directly on **bare-metal GPU nodes**; stateless, clean OS image every boot; validated before joining | 2 EC2 t3.large VMs (real) + 4 KWOK API-only "GPU nodes" (simulated) |
| Control plane | Managed by CoreWeave (API server, etcd, scheduler) | Managed by AWS (EKS) — similar support boundary |
| Isolation | Per-cluster VPC; **NVIDIA BlueField DPUs** on each node for isolation/offload; optional Kata VMs | One AWS VPC, security groups, Kubernetes NetworkPolicy. No DPUs |
| GPU stack | CoreWeave manages the NVIDIA GPU Operator and drivers; customers must **not** install the GPU Operator; customer picks driver version per node pool | Python simulator of the device plugin contract (advertise `nvidia.com/gpu`, NVML init errors). No drivers, no CUDA |
| GPU health | CoreWeave detects faults, cordons, replaces hardware (no customer RMAs) | Synthetic XID/health metrics; you do the cordon/drain/escalate workflow |
| Fabric | InfiniBand (non-blocking fat-tree, SHARP-capable), RoCE; topology exposed as node labels | Not simulated (see below) |
| Shared responsibility | CoreWeave: hardware, fabric, OS image, drivers, control plane, managed add-ons. Customer: workloads, images, namespaces/RBAC/policies, Helm-installed components, Services/NetworkPolicies/DNS they install | Scenarios are tagged with the same split so you practise the "whose problem is this?" call |
| Observability | CoreWeave Grafana with node logs and GPU utilisation; audit logs via API server | kube-prometheus-stack + lab dashboard; GPU panels clearly marked SIMULATED |
| Scheduling advice | Trust the scheduler over Grafana; use `node.kubernetes.io/instance-type` not deprecated `node.coreweave.cloud/class`; `is_gpu=true:PreferNoSchedule` is a soft taint; don't tolerate CoreWeave triage/maintenance taints | Same scheduler mechanics; label names are lab-specific (`nvidia.com/gpu.product`, `lab.gpu-cloud/*`) |

## Concepts that cannot be simulated here (study separately)

**InfiniBand.** A lossless, credit-based HPC interconnect (separate from Ethernet) used for GPU-to-GPU
traffic across nodes during distributed training (NCCL all-reduce). Typical support symptoms: NCCL
timeouts, link flaps, degraded bandwidth on a subset of nodes, topology-unaware placement. CoreWeave
exposes fabric topology as node labels so jobs can be placed close together.

**RDMA / GPUDirect RDMA.** Remote Direct Memory Access lets one host's NIC read/write another host's
memory without involving either CPU; GPUDirect RDMA lets the NIC access GPU memory directly. This is why
multi-node training scales. RoCE is RDMA over Converged Ethernet. Misconfiguration shows up as NCCL
falling back to TCP sockets (big slowdown) rather than hard failure — a good "it works but it's slow" ticket.

**SHARP.** In-network reduction on InfiniBand switches; offloads part of all-reduce to the fabric.
Not on by default at CoreWeave.

**BlueField DPU.** A SmartNIC with its own Arm cores that runs network/security functions (VPC
isolation, firewalling, storage offload) outside the host OS. It lets a bare-metal tenant get
VPC-style isolation without a hypervisor. Support implication: some "networking" issues live below
the customer's OS and are provider-side.

**What to say in an interview:** "I haven't operated InfiniBand or DPUs. I understand their role —
NCCL traffic over RDMA for multi-node training, and DPU-enforced isolation on bare metal — and the
first thing I'd check for a slow multi-node job is whether NCCL is actually using the IB transport."
