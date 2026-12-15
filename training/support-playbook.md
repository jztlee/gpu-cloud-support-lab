# GPU cloud support: triage playbook (learner reference)

This is a method, not a list of answers. Use it on every ticket.

## 1. Read the ticket like a senior engineer
- What does the customer *expect* to work, and what do they *observe*? Restate the impact in one sentence.
- What changed, and when? Customers usually mention a deploy, an upgrade, maintenance, or a policy change.
- Severity versus SLA: acknowledge first, then investigate. On a P1 the first update goes out within minutes.

## 1b. Ask for the right information first (ticket intake)
Every ticket: org, cluster, namespace, region; the exact error text; when it started; what changed recently; priority (**Low / Medium / High / Urgent**) and business impact.
- **Kubernetes:** `kubectl describe pod`, `kubectl events`, the Node Pool YAML.
- **Slurm on Kubernetes:** `squeue`, `scontrol show job <id>`, `sinfo` / `sinfo -R`.
- **Training:** XIDs from `dmesg`, per-rank logs, confirmation RDMA/IB is used (`NCCL_DEBUG=INFO` shows `NET/IB`).
- **Storage / networking:** PVC/bucket names, access policy, source and destination IPs and ports, the exact error.
Asking for exactly this, up front, saves a round trip and shows seniority.

## 2. Pick the layer, then gather evidence top-down
| Layer | Owner (Provider-style split) | First evidence |
|---|---|---|
| Customer app / config / image | Customer | pod state, `logs --previous`, events, ConfigMaps/Secrets |
| Kubernetes objects (Services, probes, quotas, RBAC, NetworkPolicy) | Customer | `describe`, EndpointSlices, `auth can-i`, quota usage |
| Scheduling (requests, selectors, affinity, taints) | Customer config, platform capacity | `FailedScheduling` events, node labels and taints, allocatable |
| Node health / OS / kubelet | Platform | node conditions, `journalctl -u kubelet`, `systemctl` |
| GPU device management (driver, device plugin, operator) | Platform | allocatable `nvidia.com/gpu`, device plugin pods and logs |
| GPU hardware | Platform | DCGM metrics (XID, health), dmesg on real nodes |
| Fabric / storage backends / control plane | Platform | provider status, cross-tenant blast radius |

The scheduler is the source of truth for placement. A dashboard is not.

## 3. Prove it before you fix it
- Find one piece of evidence that explains **every** symptom in the ticket.
- Before any remediation, ask: what else does this change affect? Who owns this object? Can I roll it back?

## 4. Verify like the customer
- Check the outcome the customer cares about (requests succeed, the job runs, the pipeline completes), not just "the pod restarted".
- Then check that you didn't break anything else.

## 5. Communicate
Use this shape for the customer update: what happened → impact window → cause (no blame, plain words) → what we did →
what you (the customer) should do, if anything → prevention → whether we will follow up.
State clearly whether the problem was on the provider side or the customer side, and escalate with evidence when it belongs to the provider.

## Command reference
```
kubectl get pods -A -o wide | kubectl describe pod X -n NS | kubectl logs X -n NS [--previous]
kubectl events -n NS --for pod/X        | kubectl get events -A --sort-by=.lastTimestamp
kubectl get nodes -L nvidia.com/gpu.product -L lab.gpu-cloud/node-kind
kubectl get nodes -o custom-columns=NAME:.metadata.name,GPU:.status.allocatable.nvidia\.com/gpu
kubectl describe node N | kubectl cordon|uncordon N | kubectl drain N --ignore-daemonsets --delete-emptydir-data
kubectl top nodes|pods                  | kubectl get endpointslices -n NS
kubectl describe resourcequota -n NS    | kubectl auth can-i VERB RES -n NS --as=system:serviceaccount:NS:SA
kubectl debug node/N -it --image=public.ecr.aws/docker/library/busybox:1.36
aws ssm start-session --target i-...    (then: systemctl, journalctl, ps, top, free, df, du, ss, ip addr, dmesg)
```
On simulated GPU nodes nothing executes: `logs`, `exec` and `debug` against their pods will not work. That's expected, so use events, node objects and metrics instead.
