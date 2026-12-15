#!/usr/bin/env bash
# List every AWS resource that belongs to the lab (by tag + by name). Used to verify cleanup.
source "$(dirname "$0")/lib.sh"
check_aws
echo "== Tagged resources (Project=gpu-cloud-support-lab) in $AWS_REGION"
aws resourcegroupstaggingapi get-resources --tag-filters Key=Project,Values=gpu-cloud-support-lab \
  --query 'ResourceTagMappingList[].ResourceARN' --output text | tr '\t' '\n' | sed '/^$/d' || true
echo "== EKS cluster";       aws eks describe-cluster --name "$LAB_CLUSTER" --query 'cluster.status' --output text 2>/dev/null || echo "none"
echo "== EC2 instances";     aws ec2 describe-instances --filters "Name=tag:eks:cluster-name,Values=$LAB_CLUSTER" "Name=instance-state-name,Values=pending,running,stopping,stopped" --query 'Reservations[].Instances[].[InstanceId,InstanceType,State.Name]' --output text
echo "== EBS volumes";       aws ec2 describe-volumes --filters Name=tag:Project,Values=gpu-cloud-support-lab --query 'Volumes[].[VolumeId,Size,State]' --output text
echo "== EBS (k8s-created)"; aws ec2 describe-volumes --filters "Name=tag:kubernetes.io/cluster/$LAB_CLUSTER,Values=owned" --query 'Volumes[].[VolumeId,Size,State]' --output text
echo "== Load balancers";    aws elbv2 describe-load-balancers --query "LoadBalancers[?contains(LoadBalancerName, 'gpu-lab') || contains(LoadBalancerName, 'k8s-')].[LoadBalancerName,State.Code]" --output text
echo "== VPC";               aws ec2 describe-vpcs --filters Name=tag:Project,Values=gpu-cloud-support-lab --query 'Vpcs[].[VpcId,CidrBlock]' --output text
echo "== Elastic IPs (lab)"; aws ec2 describe-addresses --filters Name=tag:Project,Values=gpu-cloud-support-lab --query 'Addresses[].PublicIp' --output text
echo "== IAM roles gpu-lab-*"; aws iam list-roles --query "Roles[?starts_with(RoleName, 'gpu-lab-')].RoleName" --output text
