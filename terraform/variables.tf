variable "name" {
  description = "Name used for the cluster and the network"
  type        = string
  default     = "gitops-platform"
}

variable "region" {
  description = "AWS region (ap-south-1 is Mumbai)"
  type        = string
  default     = "ap-south-1"
}

variable "kubernetes_version" {
  description = "EKS version; keep it in standard support, as extended support costs more"
  type        = string
  default     = "1.36"
}

variable "allowed_cidrs" {
  description = "Networks that may reach the Kubernetes API, such as [\"YOUR.PUBLIC.IP/32\"]"
  type        = list(string)

  validation {
    condition     = length(var.allowed_cidrs) > 0 && !contains(var.allowed_cidrs, "0.0.0.0/0")
    error_message = "List at least one network, and do not open the API to 0.0.0.0/0."
  }
}
