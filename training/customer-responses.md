# Customer responses: INC-0010 to INC-0020

_Customer-facing update for each guided incident, to practise out loud. Full reports are in `incident-reports/`._

**Pattern:** status now → what was wrong (plain words) → platform fault or not → what we changed → what the customer should change → how to avoid it next time.

## INC-0010 (Atlas AI, P1)

> Hi Atlas AI team, your training workers are running again as of 02:52 EST: both
> `llm-pretrain-workers` pods are Running on H100 nodes. The cause was the node selector in the
> migrated manifest. It asked for GPUs labelled `NVIDIA-H100-SXM5-80GB`, the naming your previous
> provider used, while our H100 nodes are labelled `NVIDIA-H100-80GB-HBM3`, so no node matched and
> the pods stayed Pending. There was no platform fault and H100 capacity was available throughout.
> We updated the selector in the Deployment; please make the same change in your source manifests
> or Helm values so the next deploy doesn't revert it. Before future migrations you can check our
> label values with `kubectl get nodes -L nvidia.com/gpu.product`. We'll keep this ticket open for
> 24 hours in case anything else comes up.

## INC-0011 (Atlas AI, P1)

> Hi Atlas AI team, your training workers are running again on your reserved H100 nodes as of
> 03:27 EST. The H100 nodes were healthy throughout. Your reserved nodes carry a taint
> (`gpu-cloud.lab/reserved-for=atlas-ai`) so that only your workloads land on them, and the 2.4.0
> chart no longer included the matching toleration in the worker pod spec, so the scheduler had
> nowhere to place the pods. We added the toleration back to the running Deployment; please add it
> to your chart values as well so the next `helm upgrade` doesn't remove it again. We're happy to
> review the chart diff with you before your next upgrade.

## INC-0012 (Atlas AI (internal), P3)

> Hi Atlas AI team, one of your reserved H100 nodes (`gpu-h100-node-02`) needed a scheduled GPU
> memory repair (a row remap). Our automation pauses new work on the node and waits for running
> jobs to finish before rebooting, and jobs marked interruptible are moved automatically. A
> notebook pod, `debug-notebook-7f9c` (owner label `ml-research`), wasn't marked interruptible and
> never exits, so the repair had been waiting since Dec 10. With your team's OK we removed it; the
> repair can now proceed and the node will return to your pool afterwards. To avoid this in
> future, please add `qos.gpu-cloud.lab/interruptable: "true"` to dev and debug pods. We'll
> confirm here once the node is back in service.

## INC-0013 (Meridian Intelligence, P2)

> Hi Meridian team, inference-api is back at full capacity (2/2 replicas) on sentiment v3 as of
> 04:10 EST. The v4 pods were crashing at startup because the config points to
> `/models/sentiment-v4.json`, but that file isn't in the `model-artifacts` ConfigMap (only v3 is).
> The app logs `model artifact not found` and exits, so the rollout couldn't complete. To restore
> service we pointed the config back to v3 and restarted the deployment. To launch v4, please
> publish `sentiment-v4.json` first, then roll out the config change. We're happy to watch the
> rollout with you.

## INC-0014 (Vector Research, P1)

> Hi Vector Research team, DNS resolution is restored as of 11:54 EST. This was a platform-side
> issue, not your configuration: the cluster's DNS service (CoreDNS) was scaled down to zero
> instances at about 11:05 EST, so service names stopped resolving for all tenants on the cluster.
> We restored it to its normal two instances and confirmed your pipelines resolve names again. We're
> investigating how the change happened and will share a post-incident summary with preventive
> actions. No action is needed on your side; please rerun any pipeline steps that failed.

## INC-0015 (Atlas AI (internal alert), P2)

> Hi Atlas AI team, our monitoring showed that from about 11:58 EST the 4 H100 GPUs used by
> training worker `llm-pretrain-workers-84b9dc479d-4xkzf` dropped to near 0% utilisation while the
> pod stayed Running, while your other worker stayed busy. This points to a hung training process
> rather than a hardware fault: we found no GPU errors on the node. With your OK we restarted that
> worker, and it's running again on the same node; the job resumes from your last checkpoint. To
> catch this sooner, we suggest a progress-based liveness check and NCCL timeouts so a hung rank
> restarts on its own. Happy to help set those up.

## INC-0016 (Meridian Intelligence, P1)

> Hi Meridian team, the inference-api restarts have stopped as of 13:05 EST and the pods are
> stable. Your app was healthy: the cause was the liveness probe in the v3.2.4 Deployment, which
> checks `/health`, while the app's health endpoint is `/healthz`. Each check got a 404, so after
> three failures (about 30 seconds) Kubernetes restarted the container, which dropped connections.
> We updated the probe path to `/healthz` in the running Deployment; please make the same change in
> your manifests or Helm values so the next release keeps it. A quick `curl` of the probe paths
> before each release will catch this in future.

## INC-0017 (Meridian Intelligence, P2)

> Hi Meridian team, inference-api v3.4.0 is now fully rolled out and stable, with both pods running
> and no restarts since 14:35 EST. When the CPU and memory settings were removed, your namespace's
> default limits applied, which cap memory at 64Mi per container. The API loads a 64 MB model cache
> at startup, so it ran out of memory and was restarted about a second after each start. We set
> explicit memory values again (128Mi request, 192Mi limit, the same as v3) on the running
> Deployment. Please add the same values back to your manifests or Helm chart so the next deploy
> keeps them. Platform defaults are a safety net, so we recommend always sizing containers
> explicitly from observed usage.

## INC-0018 (Meridian Intelligence, P1)

> Hi Meridian team, the inference API is serving again as of 15:17 EST, with both pods Ready and
> receiving traffic. Your app was healthy, which is why the logs looked fine: in v3.2.1 the readiness
> probe checks `/ready`, but the app's readiness endpoint is `/readyz`. Every check returned 404, so
> Kubernetes never marked the new pods Ready and never sent them traffic. We corrected the probe path
> to `/readyz` on the running Deployment; please make the same change in your manifests or Helm
> values so the next release keeps it. A quick `curl` of the probe paths before each release will
> catch this in future.

## INC-0019 (Vector Research, P1)

> Hi Vector Research team, the feature store is running again as of 21:20 EST and your pipelines can
> resume. The cause was the new 96Mi per-container memory maximum from yesterday's governance review.
> The feature store's pod is set to 128Mi, which exceeds that maximum, so Kubernetes refused to create
> the pod. We removed the maximum to restore service. Please review the rule with your platform team
> and set a maximum that fits your workloads, or lower the feature store's limit if that's the policy
> you want. Before applying future policy changes, a server-side dry run will show which existing
> workloads would be rejected.

## INC-0020 (Meridian Intelligence, P2)

> Hi Meridian team, the rotation rollout is unblocked as of 16:40 EST and both API replicas are
> serving. Your new release refers to a Secret named `inference-api-key-2026q4`, which doesn't exist in
> your namespace, so the new pod could not start and the rollout timed out. The old pod kept serving,
> which is why you saw half capacity. Please create that Secret with the rotated value (through your
> usual secure channel) or update the reference to the Secret you intend to use, then redeploy. We
> recommend creating the Secret before rolling out the Deployment, and checking every reference in CI.
