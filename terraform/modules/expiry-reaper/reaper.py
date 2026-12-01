"""Expiry reaper for the gpu-cloud-support-lab EKS cluster.

Invoked every 15 minutes. Does nothing until EXPIRES_AT has passed.
Test hooks in the invoke event: {"force_expired": true} pretends expiry has
passed but is ONLY honoured together with a dry run, so an invoke can preview
the teardown plan without deleting anything early.
"""
import datetime as dt
import json
import os

import boto3

eks = boto3.client("eks")
ec2 = boto3.client("ec2")

CLUSTER = os.environ["CLUSTER_NAME"]
EXPIRES_AT = os.environ["EXPIRES_AT"]
ENV_DRY_RUN = os.environ.get("DRY_RUN", "false") == "true"


def handler(event, _ctx):
    event = event or {}
    dry_run = ENV_DRY_RUN or bool(event.get("dry_run", False))
    now = dt.datetime.now(dt.timezone.utc)
    expires = dt.datetime.strptime(EXPIRES_AT, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    expired = now >= expires or (dry_run and bool(event.get("force_expired", False)))
    report = {"cluster": CLUSTER, "now": now.isoformat(), "expires_at": EXPIRES_AT,
              "expired": expired, "dry_run": dry_run, "actions": []}
    if not expired:
        report["actions"].append("not expired; nothing to do")
        print(json.dumps(report))
        return report

    # 1) node groups
    try:
        ngs = eks.list_nodegroups(clusterName=CLUSTER)["nodegroups"]
    except eks.exceptions.ResourceNotFoundException:
        ngs = None
        report["actions"].append("cluster already gone")

    if ngs:
        for ng in ngs:
            status = eks.describe_nodegroup(clusterName=CLUSTER, nodegroupName=ng)["nodegroup"]["status"]
            if status == "DELETING":
                report["actions"].append(f"nodegroup {ng} already deleting")
                continue
            report["actions"].append(f"delete nodegroup {ng} (was {status})")
            if not dry_run:
                eks.delete_nodegroup(clusterName=CLUSTER, nodegroupName=ng)
    elif ngs is not None:
        # 2) cluster, once no node groups remain
        status = eks.describe_cluster(name=CLUSTER)["cluster"]["status"]
        if status != "DELETING":
            report["actions"].append(f"delete cluster {CLUSTER} (was {status})")
            if not dry_run:
                eks.delete_cluster(name=CLUSTER)
        else:
            report["actions"].append("cluster already deleting")

    # 3) orphaned lab EBS volumes (PVC-provisioned), only if unattached
    vols = ec2.describe_volumes(Filters=[
        {"Name": "tag:Project", "Values": ["gpu-cloud-support-lab"]},
        {"Name": "status", "Values": ["available"]},
    ])["Volumes"]
    for v in vols:
        report["actions"].append(f"delete volume {v['VolumeId']}")
        if not dry_run:
            ec2.delete_volume(VolumeId=v["VolumeId"])

    print(json.dumps(report))
    return report
