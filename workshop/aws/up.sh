#!/usr/bin/env bash
# Create the workshop cluster on AWS, in YOUR account. This costs money until you run down.sh.
#   workshop/aws/up.sh
# Needs: AWS CLI v2 signed in (aws sts get-caller-identity works), terraform >= 1.9, kubectl.
set -euo pipefail
cd "$(dirname "$0")"
CTX=k8s-workshop-aws

for t in aws terraform kubectl curl; do command -v $t >/dev/null || { echo "Missing: $t"; exit 1; }; done
ACCOUNT=$(aws sts get-caller-identity --query Account --output text) || { echo "AWS CLI is not signed in. Run 'aws configure' or 'aws sso login' first."; exit 1; }
REGION=${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}
MYIP=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')

cat <<MSG

This creates, in AWS account $ACCOUNT, region $REGION:
  - 1 EKS cluster "k8s-workshop" (API reachable only from $MYIP)
  - 1 t3.medium worker node, a VPC with 2 public subnets, 3 IAM roles
  - small EBS disks when the exercises create PVCs

Approximate cost while it exists: about \$0.15 per hour (about \$3.60 per day).
  EKS control plane \$0.10/h, t3.medium ~\$0.042/h, public IP \$0.005/h, disks a few cents.
  Check current prices for your region at https://aws.amazon.com/eks/pricing/.
It keeps charging until you run: workshop/aws/down.sh
Creating it takes about 15 minutes.

MSG
read -r -p "Type 'yes' to create it: " ok
[ "$ok" = yes ] || { echo "Nothing created."; exit 0; }

terraform init -input=false >/dev/null
terraform apply -input=false -auto-approve -var "region=$REGION" -var "admin_cidr=$MYIP/32"
aws eks update-kubeconfig --name k8s-workshop --region "$REGION" --alias "$CTX" >/dev/null
kubectl --context "$CTX" apply -f gp3-storageclass.yaml
kubectl --context "$CTX" wait --for=condition=Ready nodes --all --timeout=300s
echo
echo "Ready. kubectl context: $CTX"
echo "Start the workshop:  ./start.sh aws"
echo "Delete it when done: workshop/aws/down.sh"
