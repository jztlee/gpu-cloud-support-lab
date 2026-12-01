# Reference: CoreWeave — Technical Support Engineer III (Cloud)

> **Source & limitation.** Retrieved 2026-12-01 from the Greenhouse job-board API
> (`boards-api.greenhouse.io/v1/boards/coreweave/jobs/4568136006`), which backs the official
> posting at https://www.coreweave.com/careers/job?gh_jid=4568136006 (that page renders the
> description client-side, so it could not be read directly). This is a **paraphrased summary**
> for personal interview preparation, not a verbatim copy. Always re-read the live posting.

| Field | Value |
|---|---|
| Title | Technical Support Engineer III (Req 1033) |
| Org | Customer Experience (CX) — Technical Support Engineering, Field Engineering |
| Locations | Livingston NJ, Manhattan NY, San Francisco CA, Sunnyvale CA, Bellevue WA; remote/hybrid depending on location |
| Compensation | $122,000 – $163,000 base + discretionary bonus, equity, benefits |
| Schedule | 24/7/365 team, ranked shift preference, on-call rotation, occasional after-hours & holiday coverage |
| Travel | Up to 10% (~25 days/yr), listed as preferred |
| Posting updated | 2026-11-20 |

## About the role
Hands-on front-line support for Kubernetes-based HPC cloud infrastructure: working with customer
engineers and researchers on customer-impacting issues affecting mission-critical applications and
AI training workloads. The team keeps customer AI workloads reliable across data centers, hardware
and customer workloads, and feeds field insight back into the product roadmap.

## Responsibilities (paraphrased)
1. Mentor team members on technical and troubleshooting skills across supported disciplines.
2. Give real-time coaching, review tickets, run quality assurance.
3. Build and deliver training to raise team proficiency.
4. Investigate, debug and resolve customer-impacting issues with a root-cause focus.
5. Keep customer satisfaction high with fast, accurate, empathetic communication.
6. Help design troubleshooting best practices.
7. Refine processes, workflows and playbooks for complex cases.
8. Act as technical escalation point for high-priority / complex cases.
9. Lead creation of knowledge resources (docs, tutorials, how-tos).
10. Continuously grow team knowledge of CoreWeave products.
11. Shift work with on-call rotation; occasional after-hours and holiday coverage.

## Required ("Who you are")
- Bachelor's in a technical field **or equivalent experience**.
- 5+ years in cloud support, systems administration, or related technical support.
- Proven hands-on Kubernetes experience.
- Networking, load balancing, storage volumes, observability, node management, HPC, Linux sysadmin.
- Proven ability to mentor and grow team members.
- Observability tools such as Grafana.
- Strong troubleshooting of complex customer issues; QA via ticket reviews.
- Cross-functional collaboration to improve workflows/tools.
- Excellent written/verbal communication; strong technical presentation skills.

## Preferred
- CKA certification.
- Training / coaching / onboarding material experience.
- Fast-paced global 24/7 support environment; working across time zones.
- Up to 10% travel.

## How this lab maps to the posting
| Posting requirement | Lab coverage |
|---|---|
| Hands-on Kubernetes, node management | Real EKS cluster, cordon/drain, NotReady nodes, scheduling incidents |
| HPC / GPU | Simulated H100/A100 nodes (KWOK), simulated device plugin & DCGM metrics — **simulated** |
| Linux sysadmin | Real EC2 worker access over SSM: systemctl, journalctl, ps, df, ss |
| Networking / load balancing | Services, EndpointSlices, NetworkPolicy (VPC CNI enforcement), CoreDNS |
| Storage volumes | EBS CSI, PVC/StorageClass incidents |
| Observability / Grafana | kube-prometheus-stack + GPU lab dashboard |
| Customer communication, root cause, escalation | Every incident = ticket + incident report + provider-vs-customer call |
| Knowledge base / mentoring / ticket QA | Incident reports written as KB-ready articles; graded with a rubric |
