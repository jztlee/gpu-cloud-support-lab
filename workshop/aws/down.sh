#!/usr/bin/env bash
# Delete everything up.sh created on AWS, then check nothing billable is left.
#   workshop/aws/down.sh
set -euo pipefail
cd "$(dirname "$0")"
CTX=k8s-workshop-aws
REGION=$(terraform output -raw region 2>/dev/null || echo "${AWS_REGION:-us-east-1}")

# Delete the exercises first so the EBS disks behind their PVCs are deleted by Kubernetes.
# (terraform destroy doesn't know about those disks.)
if kubectl --context "$CTX" get ns workshop >/dev/null 2>&1; then
  echo "Deleting the workshop namespace and its PVC disks..."
  kubectl --context "$CTX" delete namespace workshop --wait=true --timeout=300s || true
fi

terraform destroy -input=false -auto-approve -var "region=$REGION" -var "admin_cidr=0.0.0.0/32"
kubectl config delete-context "$CTX" >/dev/null 2>&1 || true

echo
echo "Leftover check (both lists should be empty):"
echo "EKS clusters named k8s-workshop:"
aws eks list-clusters --region "$REGION" --query "clusters[?@=='k8s-workshop']" --output text
echo "EBS volumes tagged Project=k8s-workshop:"
aws ec2 describe-volumes --region "$REGION" --filters Name=tag:Project,Values=k8s-workshop \
  --query 'Volumes[].[VolumeId,State,Size]' --output text
echo "If a volume is listed, delete it: aws ec2 delete-volume --region $REGION --volume-id <id>"
