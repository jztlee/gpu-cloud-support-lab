# Concept Q&A: answer out loud (aim for 60–90 seconds each)

Cover the answer, say it out loud, then check. Each answer uses the same shape: **what it is → how it works → what breaks → how you'd troubleshoot.**

## Kubernetes architecture
**Q1. Walk me through what happens when you `kubectl apply` a Deployment.**
kubectl sends the object to the **API server**, which authenticates you, checks RBAC, runs admission (quota, LimitRange, policies) and stores the object in **etcd**. The **Deployment controller** (in the controller-manager) creates a **ReplicaSet**, and the ReplicaSet creates **Pods**. The **scheduler** picks a node for each Pod, filtering on requests, selectors/affinity, taints and volumes, then scoring what's left, and writes `nodeName`. That node's **kubelet** asks the container runtime (containerd) to pull the image and start the containers, calls the **CNI** for networking and the **CSI** driver for volumes, then reports status back.
*Troubleshoot by stage:* rejected at admission means `FailedCreate` events on the RS; unscheduled means `FailedScheduling` on the pod; on the node it's image pull, CNI/CSI, or probes.

**Q2. Control plane vs data plane? What does a managed service (EKS, GKE, managed GPU clouds) run for you?**
The control plane is the API server, etcd, scheduler and controller-manager. The data plane is the worker nodes: kubelet, kube-proxy, CNI, runtime. On a managed GPU cloud, the provider runs the control plane *and* manages the bare-metal nodes, drivers, GPU Operator and fabric. The customer owns workloads, namespaces, RBAC, policies and what they install with Helm.

**Q3. What does the kubelet do, and what happens if it stops?**
It's the node agent. It runs and monitors pods, runs probes, reports node status and renews the node's Lease. If it stops, the lease expires (~40s) and the node goes **NotReady**. After about 5 minutes (default `tolerationSeconds: 300`) pods are evicted and rescheduled. Pods that can't move (RWO volumes, node-local resources) stay stuck. *Fix:* `systemctl status kubelet`, `journalctl -u kubelet`.

**Q4. CNI vs CSI vs CRI?**
- **CNI** (network): gives each pod an IP and routes (VPC CNI, Calico, Cilium). It can also enforce NetworkPolicy.
- **CSI** (storage): provisions, attaches and mounts volumes (EBS CSI, local-path, vendor drivers).
- **CRI** (runtime): containerd or CRI-O runs the containers.
Failures look like: `ContainerCreating` stuck with network errors (CNI), `FailedAttachVolume`/`FailedMount` (CSI), and image or sandbox errors (CRI).

**Q5. Requests vs limits, and what is a LimitRange vs a ResourceQuota?**
**Requests** are what the scheduler reserves. **Limits** are the runtime ceiling: going over the CPU limit gets you throttled, going over the memory limit gets you OOMKilled. A **LimitRange** sets per-container defaults and min/max inside a namespace. A **ResourceQuota** caps the namespace's *total*. Quota/LimitRange violations show up as `FailedCreate` with no Pending pod.

**Q6. Liveness vs readiness vs startup probes?**
Liveness failing means the container gets **restarted**. Readiness failing means it's **removed from Service endpoints** (no traffic), with no restart. A startup probe delays the other two for slow starters. A wrong liveness probe causes a restart loop; a wrong readiness probe means zero endpoints, so the service is down while the pods are Running.

**Q7. Taints/tolerations vs nodeSelector/affinity?**
Taints *repel* pods, and a toleration lets a pod onto a tainted node. Selectors and affinity *attract* pods to labelled nodes. GPU nodes are usually tainted so only GPU workloads land there, and GPU pods select the GPU model they need.

**Q8. Cordon vs drain? When would you uncordon?**
Cordon only stops new scheduling. Drain cordons, then evicts pods (respecting PodDisruptionBudgets). Uncordon only after the node has been repaired *and* validated.

## Networking
**Q9. What happens when a pod calls `http://api.prod.svc.cluster.local`?**
The pod's `/etc/resolv.conf` points at the **kube-dns** Service, and **CoreDNS** answers with the Service's ClusterIP. The pod connects to the ClusterIP, where **kube-proxy** rules (iptables/IPVS) DNAT it to one ready endpoint pod IP. The CNI routes it to that pod, and **NetworkPolicy** may allow or drop it along the way.
Breakpoints: DNS (CoreDNS down, policy blocking UDP 53), no endpoints (selector/readiness), wrong targetPort, policy drop (timeout), app error.

**Q10. TCP vs UDP? Which does DNS use?**
TCP is connection-oriented (3-way handshake, ordered, retransmits). UDP is connectionless and fast with no delivery guarantee. DNS uses **UDP 53** normally and **TCP 53** for large responses or zone transfers, so policies must allow both.
"Connection refused" = a TCP RST, meaning the host was reachable but nothing listens on that port. "Timeout" = packets dropped (firewall/policy/routing).

**Q11. Explain the TLS handshake and common TLS failures.**
The client says hello, then the server sends its **certificate** chain. The client validates the chain against trusted CAs, the hostname (SAN) and the expiry date. The two sides agree keys (ECDHE) and encrypted traffic starts.
Failures: expired cert, hostname mismatch, missing intermediate, untrusted CA, clock skew, SNI not sent.
Tools: `openssl s_client -connect host:443 -servername host`, `curl -v`.

**Q12. How does load balancing work in Kubernetes, and how do you debug a "1 in 3 requests fail" ticket?**
A Service selects pods by label, and EndpointSlices list the ready pod IPs. kube-proxy spreads connections across them. A `LoadBalancer` Service adds a cloud/L4 LB in front, and Ingress/Gateway adds L7 routing (host/path, TLS).
For intermittent failures, suspect **one bad backend**: list the endpoints, check which pods match the selector, then curl each pod IP directly.

**Q13. AWS security groups vs NACLs vs Kubernetes NetworkPolicy?**
- **Security groups** are *stateful* allow-rules on ENIs (instances/pods). Return traffic is automatic.
- **NACLs** are *stateless* subnet rules with allow and deny, evaluated in order, so you need explicit return rules (ephemeral ports).
- **NetworkPolicy** is pod-level, label-based, and enforced by the CNI.
Typical ticket: nodes can't reach the control plane or a database because a security group doesn't allow the port or source. Check SG inbound rules, then NACLs, then route tables, then the policy.

**Q14. A customer says "your network is slow." What do you do?**
Scope it first: one pod, one node, or everyone? Intra-cluster or internet? Measure it: latency (`ping`/`mtr`), throughput (`iperf3`), retransmits (`ss -ti`), DNS time (`dig`). For GPU training, check whether NCCL is using InfiniBand or fell back to TCP (see the HPC primer).

## Storage
**Q15. PV, PVC, StorageClass, and access modes?**
A PVC is the request. The StorageClass dynamically provisions a PV, and the CSI driver attaches and mounts it. Access modes:
- **RWO**: one node.
- **ROX**: many nodes, read-only.
- **RWX**: many nodes, read-write (shared filesystems).
- **RWOP**: one pod.
`WaitForFirstConsumer` provisions the volume where the pod lands.
Failures: PVC Pending (no class, no capacity), Multi-Attach (RWO on two nodes), volume node/AZ affinity conflict, mount permission errors.

**Q15b. What storage does a typical GPU cloud offer, and which fits which job?**
- **Object storage** (S3 API): the source of truth across clusters and regions (datasets, checkpoints).
- **Object storage with a local NVMe cache** on the nodes: speeds up hot reads of the same data.
- **Distributed file storage** (POSIX, mounted through a CSI PVC): shared filesystem for training. Usually can't mount across clusters or regions, and it's poor for fsync-heavy apps (e.g. etcd).
- **Local NVMe**: the fastest scratch space, but **wiped on reboot**, so never use it for checkpoints.
Common tickets: PVC Pending, a PVC that won't delete (a finalizer is holding it: `kubectl get pvc -o yaml`, look for a pod still using it), bucket policies.

## Observability
**Q16. How do Prometheus and Grafana fit together, and how do you tell "no data" from "zero"?**
Prometheus *scrapes* `/metrics` targets (found via ServiceMonitors) and stores time series. Grafana queries Prometheus. "No data" usually means the **collection** broke: check Prometheus targets and the ServiceMonitor ports and labels. A real zero means the app reports zero. Alert on `absent()` or `up == 0` separately from traffic alerts.

## GPU cloud specifics and curveballs
**Q21. A training pod exited with 137. Or 139, or 143. What do they mean?**
Exit code = 128 + signal number.
- **137** = SIGKILL (9): OOMKilled (check `lastState.terminated.reason`), a liveness-probe kill, a node drain, or preemption with no grace time.
- **139** = SIGSEGV (11): segfault in the app or GPU driver. If it's always the *same GPU*, suspect hardware.
- **143** = SIGTERM (15): a graceful stop (preemption, scale-down, Slurm time limit, cancel).

**Q22. Name the networking components of a typical managed GPU Kubernetes cluster and what can go wrong.**
Common pieces:
- A **CNI** such as Cilium (eBPF) or Calico.
- **CoreDNS** in the managed control plane, plus a **node-local-dns** cache.
- **MetalLB** for `LoadBalancer` IPs. Its IP pool is finite, so a Service with a pending external IP may mean the pool is exhausted or the IP request wasn't allowed.
- **Multus** for the extra InfiniBand/RoCE interfaces.
- **konnectivity-agent** for control-plane-to-node traffic. If it's broken, `kubectl logs/exec` fail while pods themselves run fine.
Customer-installed networking (a VPN agent rewriting host routes from a DaemonSet) is a classic self-inflicted NotReady.

**Q23. A node pool won't scale down after the jobs finished. Or the autoscaler removed a node that was still working. Why?**
Scale-down only removes nodes it can drain. Blockers: pods without a controller, pods with local storage, PDBs that allow 0 disruptions, `safe-to-evict: false` annotations, and DaemonSet-only nodes misread as busy. The reverse case (a node removed under running work) is usually missing PDBs, or work that isn't marked as such (e.g. a bare pod treated as evictable). Fix: PDBs, controllers, and the right annotations.

**Q24. Multiprocessing vs multithreading?**
Processes have **separate memory**, so they're isolated, and one crash doesn't kill the others. They communicate via IPC. Threads share one process's memory, so they're lighter and can share data, but they need locks. In Python the GIL limits CPU-bound threads, so CPU-heavy work uses processes (e.g. PyTorch DataLoader workers). Tie-in: a DataLoader with too many workers can blow up RAM and get the container OOMKilled.

**Q25. "What command do you run the most?"**
Have a real answer: `kubectl describe` (the events explain most failures), or `journalctl -u <svc>` on Linux. Say *why* in one sentence.

## Level III / CX
**Q17. How do you decide whether to escalate?**
Escalate when the cause is provider-owned (hardware, fabric, control plane, managed add-ons), when the impact spans multiple tenants, when it's a security issue, or when you've hit the SLA or your own scope. Escalate *with evidence*: timeline, scope, what you ruled out, logs/events/metrics, and the customer impact.

**Q18. How would you explain an outage to a non-technical customer?**
1. What happened, in one sentence.
2. Impact window and scope.
3. What we did to fix it.
4. What you need to do, if anything.
5. What we're changing so it doesn't recur.
6. When you'll hear from us next.
No jargon, no blame, specific times.

**Q19. How do you review a teammate's ticket (QA)?**
Check that the root cause is supported by evidence, the steps are reproducible, the fix is safe and verified from the customer's point of view, and communication is timely and clear. Check whether it should become a KB article. Give feedback that's specific, actionable and kind, and coach with questions ("what told you it was the node?").

**Q20. How would you mentor a newer engineer?**
Pair on live tickets (they drive, I narrate my reasoning). Share a standard triage method (*get → describe → logs → node → events*). Turn repeated tickets into runbooks and KB articles. Run short scenario drills, just like this lab.
