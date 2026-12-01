###############################################################################
# expiry-reaper — safety net if the operator forgets `scripts/down.sh`.
#
# Every 15 min an EventBridge Scheduler invokes a Lambda. Once ExpiresAt has
# passed it: (1) deletes the cluster's managed node groups (stops EC2 cost),
# (2) deletes the EKS cluster once no node groups remain (stops $0.10/h),
# (3) deletes *available* EBS volumes tagged Project=gpu-cloud-support-lab.
# It is scoped by IAM to this one cluster ARN and to lab-tagged volumes.
# Free leftovers (VPC, subnets, IAM roles, the Lambda itself) still need
# `terraform destroy`.
###############################################################################
terraform {
  required_providers {
    aws     = { source = "hashicorp/aws" }
    archive = { source = "hashicorp/archive" }
  }
}

variable "name" { type = string }
variable "cluster_name" { type = string }
variable "cluster_arn" { type = string }
variable "expires_at" { type = string }
variable "dry_run" { type = bool }

data "archive_file" "zip" {
  type        = "zip"
  source_file = "${path.module}/reaper.py"
  output_path = "${path.module}/.build/reaper.zip"
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${var.name}-reaper-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "lambda" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.this.arn}:*"]
  }
  statement {
    sid     = "ThisClusterOnly"
    actions = ["eks:DescribeCluster", "eks:DeleteCluster", "eks:ListNodegroups"]
    resources = [var.cluster_arn]
  }
  statement {
    sid       = "ThisClustersNodegroups"
    actions   = ["eks:DescribeNodegroup", "eks:DeleteNodegroup"]
    resources = [replace("${var.cluster_arn}/*/*", ":cluster/", ":nodegroup/")]
  }
  statement {
    sid       = "DescribeVolumes"
    actions   = ["ec2:DescribeVolumes"]
    resources = ["*"]
  }
  statement {
    sid       = "DeleteLabVolumesOnly"
    actions   = ["ec2:DeleteVolume"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/Project"
      values   = ["gpu-cloud-support-lab"]
    }
  }
}

resource "aws_iam_role_policy" "lambda" {
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/aws/lambda/${var.name}-reaper"
  retention_in_days = 3
}

resource "aws_lambda_function" "this" {
  function_name    = "${var.name}-reaper"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = "reaper.handler"
  filename         = data.archive_file.zip.output_path
  source_code_hash = data.archive_file.zip.output_base64sha256
  timeout          = 60
  environment {
    variables = {
      CLUSTER_NAME = var.cluster_name
      EXPIRES_AT   = var.expires_at
      DRY_RUN      = var.dry_run ? "true" : "false"
    }
  }
  depends_on = [aws_cloudwatch_log_group.this]
}

data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.name}-reaper-scheduler-role"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

resource "aws_iam_role_policy" "scheduler" {
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = aws_lambda_function.this.arn
    }]
  })
}

resource "aws_scheduler_schedule" "this" {
  name                = "${var.name}-reaper"
  schedule_expression = "rate(15 minutes)"
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_lambda_function.this.arn
    role_arn = aws_iam_role.scheduler.arn
  }
}

output "function_name" { value = aws_lambda_function.this.function_name }
