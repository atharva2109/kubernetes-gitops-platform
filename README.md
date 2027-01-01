# Kubernetes GitOps Platform

A small API taken from code to a running Kubernetes deployment, automatically:
tested, scanned, packaged and deployed from Git.

```mermaid
flowchart LR
  dev[Push to main] --> test[Tests and SonarQube]
  dev --> infra[Helm and Terraform checks]
  test --> image[Build image and scan with Trivy]
  infra --> image
  image --> registry[GitHub Container Registry]
  image --> git[Update image tag in Git]
  git --> argo[Argo CD]
  argo --> k8s[Kubernetes: kind or EKS]
  registry --> k8s
```

| Folder | Contents |
|---|---|
| `app/`, `tests/` | Subnet API (FastAPI) and its tests |
| `helm/subnet-api/` | Kubernetes packaging |
| `.github/workflows/` | CI pipeline |
| `argocd/` | Tells Argo CD what to deploy |
| `terraform/` | AWS network and EKS cluster |

You need Git, Python 3.13, Docker, kubectl, kind and Helm. Terraform and the
AWS CLI are needed only for step 6. On Windows, use WSL2.

## 1. Run the API

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest --cov
uvicorn app.main:app --reload
```

Open http://localhost:8000/docs and try `/v1/split` with `10.0.0.0/16` and `20`.

## 2. Run it on a local Kubernetes cluster

```bash
docker build -t subnet-api:local .
kind create cluster --name platform
kind load docker-image subnet-api:local --name platform
helm install subnet-api helm/subnet-api -n subnet-api --create-namespace \
  --set image.repository=subnet-api --set image.tag=local
kubectl -n subnet-api rollout status deployment/subnet-api
kubectl -n subnet-api port-forward svc/subnet-api 8080:80
```

In a second terminal: `curl "localhost:8080/v1/network?cidr=10.0.1.0/24"`

Remove this release before step 4, because Argo CD will manage it from then on:
`helm uninstall subnet-api -n subnet-api`

## 3. Turn on the pipeline

1. Create an empty public GitHub repository named `kubernetes-gitops-platform`
   and push this code to `main`.
2. Open the **Actions** tab. The pipeline tests the code, scans the image,
   pushes it and commits the new image tag to `values.yaml`.
3. Under your GitHub profile's **Packages**, open the package settings and make
   it public, so the cluster can pull the image without a password.
4. Optional: create the project in SonarQube Cloud, turn off its automatic
   analysis, correct `sonar-project.properties`, and add the token as a
   repository secret named `SONAR_TOKEN`.

Run `git pull` before your next change, because the pipeline commits to `main`.
If you protect `main`, the pipeline needs permission to push to it.

## 4. Deploy with Argo CD

```bash
kubectl create namespace argocd
kubectl apply -n argocd --server-side --force-conflicts \
  -f https://raw.githubusercontent.com/argoproj/argo-cd/v3.6.7/manifests/install.yaml
kubectl -n argocd rollout status deployment/argocd-server
kubectl apply -f argocd/application.yaml
kubectl -n argocd get application subnet-api -w
```

To open the dashboard, run this and visit https://localhost:8443 as `admin`:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d; echo
kubectl -n argocd port-forward svc/argocd-server 8443:443
```

Try these:

- Change `replicaCount` in `values.yaml`, push it, and watch Argo CD apply it.
- Run `kubectl -n subnet-api scale deployment/subnet-api --replicas=5` and watch
  Argo CD undo it.

## 5. Add monitoring

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install monitoring prometheus-community/kube-prometheus-stack \
  -n monitoring --create-namespace
```

Set `serviceMonitor.enabled` to `true` in `values.yaml` and push. The API
publishes `http_requests_total` and `http_request_duration_seconds`.

## 6. Create the AWS cluster (costs money)

The EKS control plane, NAT gateway and nodes are billed for as long as they
exist, even when idle. Set an AWS budget alert first.

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # then put in your public IP
terraform init
terraform plan
terraform apply
terraform output -raw configure_kubectl        # run the command it prints
```

Repeat step 4 on the new cluster. When you finish, destroy everything on the
same day:

```bash
kubectl delete -f argocd/application.yaml      # from the repository root
terraform destroy                              # from terraform/
```

If you add a LoadBalancer Service or Ingress, delete it before you destroy the
cluster, or its load balancer can be left behind and keep costing money.

## Results

Fill this in with your own measurements.

| Measure | Before | After |
|---|---|---|
| Time from push to running in the cluster | | |
| Image size | | |
| High and critical vulnerabilities | | |
| Time to recover from a bad release | | |

## Problems I faced

Write down each problem, its cause and how you fixed it.
