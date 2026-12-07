terraform {
  required_version = ">= 1.7.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

resource "aws_vpc" "ragdi" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = "ragdi-${var.environment}-vpc" }
}

resource "aws_s3_bucket" "documents" {
  bucket = "ragdi-${var.environment}-documents-${var.account_suffix}"
}

resource "aws_s3_bucket_public_access_block" "documents" {
  bucket                  = aws_s3_bucket.documents.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "documents" {
  bucket = aws_s3_bucket.documents.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "aws:kms"
    }
  }
}

resource "aws_secretsmanager_secret" "ragdi_app_secrets" {
  name                    = "ragdi/${var.environment}/app-secrets"
  recovery_window_in_days = 30
}

resource "aws_ecs_cluster" "ragdi" {
  name = "ragdi-${var.environment}"
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_cloudwatch_log_group" "ragdi_api" {
  name              = "/ecs/ragdi-${var.environment}-api"
  retention_in_days = 90
}
