# Cost estimate and safety controls

Prices: us-east-1 on-demand list prices (verify in the AWS Pricing Calculator; credits not visible
to the CLI identities available).

| Item | Qty | $/hour | Notes |
|---|---|---|---|
| EKS control plane (standard support) | 1 | 0.100 | extended support disabled via upgrade_policy |
| EC2 t3.large (2 vCPU / 8 GiB) on-demand | 2 | 0.166 | 0.0832 each; T3 Unlimited CPU credits can add a little under sustained load |
| Public IPv4 addresses (nodes) | 2 | 0.010 | $0.005 each/hour |
| EBS gp3 root volumes 30 GiB | 2 | 0.007 | $0.08/GB-month |
| EBS gp3 PVCs (3 × 2 GiB) | 3 | 0.001 | |
| EKS API endpoint public IPs / ENIs | – | ~0 | AWS-managed |
| Lambda + EventBridge Scheduler (reaper) | – | ~0 | 4 invokes/hour, free tier |
| CloudWatch logs (reaper only, 3-day retention) | – | ~0 | control-plane logs off by default |
| Data transfer (image pulls are inbound = free) | – | ~0.01 | |
| **Total** | | **≈ $0.30/h** | |

- 8-hour session: **≈ $2.40**. Left on for 24 h by mistake: **≈ $7.20**. Target was < $10.
- Not used, deliberately: NAT gateway (+$0.045/h + $0.045/GB), load balancers (+$0.0225/h each),
  control-plane logging, GPU instances.
- Optional real GPU (Stage 3, needs separate approval): g4dn.xlarge (T4 16 GB) ≈ $0.53/h or g5.xlarge
  (A10G 24 GB) ≈ $1.01/h on-demand, plus EKS GPU AMI. Requires "Running On-Demand G and VT instances"
  vCPU quota ≥ 4. One hour of g4dn practice ≈ $0.55.

## Guardrails
1. **Isolation**: own VPC (10.42.0.0/16), own IAM roles (`gpu-lab-*`), own local Terraform state, tags
   `Project=gpu-cloud-support-lab`, `ExpiresAt`, `Owner`, `Disposable=true` on everything (provider default_tags,
   EBS CSI extraVolumeTags).
2. **Access**: EKS API reachable only from the operator's /32; nodes have no inbound rules from the
   internet; no SSH keys (SSM only); Grafana/Prometheus ClusterIP + port-forward with a random admin password.
3. **Budget**: optional AWS Budget alerts (`budget_email` in gitignored terraform.tfvars). Budgets alert;
   they do not stop spend.
4. **Expiry reaper**: deletes node groups then the cluster after `ExpiresAt` (default up.sh +10 h),
   plus unattached lab-tagged EBS volumes. IAM-scoped to the one cluster ARN and lab-tagged volumes.
   Status: see "Validation log" below — not claimed working until tested.
5. **Teardown**: `scripts/down.sh` → PVC deletion → `terraform destroy` → `scripts/inventory.sh`.
6. **Secrets**: no AWS keys, tokens or kubeconfigs in git (`.gitignore`). The only in-repo "secret" is a
   fictional demo API key for the lab app.
7. **Simulator safety**: hard context + endpoint check before any kubectl action.

## Validation log (2026-12-01)
| Check | Result |
|---|---|
| Target account | personal dev account (ID redacted), us-east-1: no pre-existing VPCs, EKS, EC2, NAT, EIPs or LBs before deploy |
| Quotas | Standard vCPU 32 (lab uses 4), VPCs 5, EKS 100. **G/VT (GPU) vCPU quota = 0**: real GPU needs a quota increase |
| Credits | None visible (Nov credits $0). Existing account budget "My Monthly Cost Budget" $100; lab budget not created (no email set) |
| Terraform apply | 30 resources, EKS 1.35, 2 × t3.large Ready |
| Baseline (`lab start`) | 10/10 customer-facing checks pass |
| Scenario self-test (`simulator/validators/selftest.py`) | **17/17 pass**: inject → failure detected → reference fix → validator passes → reset restores baseline |
| SSM shell to real workers | Both instances Online in SSM; session opens with session-manager-plugin 1.2.896 |
| Monitoring | Prometheus scrapes kube-state-metrics, node-exporter, dcgm-exporter-sim (32 GPU series), inference-api. Grafana fixed after OOMKill at 256Mi |
| Expiry reaper | Dry run with forced expiry returns the correct plan (delete node group first). Scheduler ENABLED, rate 15 min. **Real deletion path not exercised yet**, so it is not claimed operational until the first real expiry or teardown |
| Teardown (`scripts/down.sh`) | Written; not yet run against this deployment |

### Compatibility issues found and fixed
- EKS rejects KWOK's FlowSchema (it references the `exempt` priority level). The vendored manifest drops it.
- EKS enables the `ExtendedResourceToleration` admission plugin, which auto-tolerates the `nvidia.com/gpu` taint for any pod requesting GPUs. The taint scenario uses a dedicated-pool taint instead.
- Prometheus tried to scrape kubelets on KWOK nodes, so those targets are dropped via relabeling.
