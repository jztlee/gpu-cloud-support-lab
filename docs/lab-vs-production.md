# This lab vs. a production GPU cloud: what is and isn't faithful

| Area | A typical managed GPU cloud | This lab |
|---|---|---|
| Nodes | Kubernetes on **bare-metal GPU nodes**; clean OS image every boot; validated before joining | Real Linux workers (kind containers locally, or EC2 VMs on AWS) + 4 KWOK API-only "GPU nodes" (simulated) |
| Control plane | Run by the provider (API server, etcd, scheduler) | kind's control plane locally, or AWS EKS. Similar support boundary |
| Isolation | Per-cluster networks; often DPUs (e.g. NVIDIA BlueField) on each node for isolation/offload | Kubernetes namespaces, RBAC and NetworkPolicy. No DPUs |
| GPU stack | Provider manages the NVIDIA GPU Operator and drivers; customers usually must **not** install their own; driver version may be chosen per node pool | Python simulator of the device plugin contract (advertise `nvidia.com/gpu`, NVML init errors). No drivers, no CUDA |
| GPU health | Provider detects faults, cordons, replaces hardware | Synthetic XID/health metrics; you do the cordon/drain/escalate workflow |
| Fabric | InfiniBand (non-blocking fat-tree, SHARP-capable) or RoCE; topology exposed as node labels | Not simulated (see below) |
| Shared responsibility | Provider: hardware, fabric, OS image, drivers, control plane, managed add-ons. Customer: workloads, images, namespaces/RBAC/policies, components they install, Services/NetworkPolicies/DNS they configure | Scenarios are tagged with the same split so you practise the "whose problem is this?" call |
| Observability | Provider dashboards with node logs and GPU utilisation; API server audit logs | kube-prometheus-stack + lab dashboard; GPU panels clearly marked SIMULATED |
| Scheduling | Select GPU type with `gpu.nvidia.com/class` / `gpu.nvidia.com/model` or `node.kubernetes.io/instance-type`; soft taints keep CPU pods off GPU nodes; don't tolerate the provider's triage/maintenance taints | Same scheduler mechanics. Simulated nodes carry instance-type, lifecycle-state and node-pool labels (`node.gpu-cloud.lab/*`, `compute.gpu-cloud.lab/node-pool`) plus GPU Feature Discovery labels (`nvidia.com/gpu.product`); drill-specific keys are `lab.gpu-cloud/*` |

## Concepts that cannot be simulated here (study separately)

**InfiniBand.** A lossless, credit-based HPC interconnect (separate from Ethernet) used for GPU-to-GPU
traffic across nodes during distributed training (NCCL all-reduce). Typical support symptoms: NCCL
timeouts, link flaps, degraded bandwidth on a subset of nodes, topology-unaware placement. Providers
often expose fabric topology as node labels so jobs can be placed close together.

**RDMA / GPUDirect RDMA.** Remote Direct Memory Access lets one host's NIC read/write another host's
memory without involving either CPU; GPUDirect RDMA lets the NIC access GPU memory directly. This is why
multi-node training scales. RoCE is RDMA over Converged Ethernet. Misconfiguration shows up as NCCL
falling back to TCP sockets (big slowdown) rather than hard failure — a good "it works but it's slow" ticket.

**SHARP.** In-network reduction on InfiniBand switches; offloads part of all-reduce to the fabric.
Often not enabled by default.

**DPU (e.g. BlueField).** A SmartNIC with its own Arm cores that runs network/security functions
(network isolation, firewalling, storage offload) outside the host OS. It lets a bare-metal tenant get
VPC-style isolation without a hypervisor. Support implication: some "networking" issues live below
the customer's OS and are provider-side.

**How to describe lab experience honestly:** "I haven't operated InfiniBand or DPUs. I understand their
role — NCCL traffic over RDMA for multi-node training, and DPU-enforced isolation on bare metal — and the
first thing I'd check for a slow multi-node job is whether NCCL is actually using the IB transport."
