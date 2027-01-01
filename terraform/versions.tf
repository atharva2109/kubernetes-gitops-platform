terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # State is kept on your computer to begin with. To store it in S3, create
  # a bucket, uncomment this block and run: terraform init -migrate-state
  # backend "s3" {
  #   bucket       = "YOUR-UNIQUE-BUCKET-NAME"
  #   key          = "kubernetes-gitops-platform/terraform.tfstate"
  #   region       = "ap-south-1"
  #   use_lockfile = true
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = var.name
      ManagedBy = "terraform"
    }
  }
}
