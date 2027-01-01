# Kubernetes GitOps Platform

A small API taken from code to a running Kubernetes deployment, automatically:
tested, scanned, packaged and deployed from Git.

![Argo CD showing the app synced and healthy](docs/images/argocd-app.png)

**Status:** runs on a local kind cluster. The Terraform code for AWS EKS is
validated by the pipeline but has not been deployed yet.

```mermaid
flowchart LR
  dev[Push to main] --> test[Lint, tests, optional SonarQube]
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
AWS CLI are needed only for step 6.

The commands are for Linux, macOS or WSL2. They also work in the Windows
Command Prompt if you put each multi-line command on one line without the `\`.
Windows versions are given below where the command itself is different.

## 1. Run the API

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest --cov
uvicorn app.main:app --reload
```

On Windows, replace the first line with `python -m venv .venv` and then
`.venv\Scripts\activate.bat`.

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

On Windows, get the password with:

```bat
powershell -Command "[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String((kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}')))"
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

Install this before you deploy the app, because `serviceMonitor.enabled` is
`true` in `values.yaml` and needs the ServiceMonitor type to exist. The API
publishes `http_requests_total` and `http_request_duration_seconds`.

```bash
kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80
```

Queries used in the Grafana dashboard:

```promql
# Requests per second
sum by (route) (rate(http_requests_total{namespace="subnet-api"}[5m]))

# 95th percentile response time
histogram_quantile(0.95, sum by (le, route) (rate(http_request_duration_seconds_bucket{namespace="subnet-api"}[5m])))

# Healthy pods
sum(up{namespace="subnet-api"})
```

![Grafana dashboard with request rate, latency and healthy pods](docs/images/grafana-dashboard.png)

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

Repeat steps 5 and 4, in that order, on the new cluster. When you finish, destroy everything on the
same day:

```bash
kubectl delete -f argocd/application.yaml      # from the repository root
terraform destroy                              # from terraform/
```

If you add a LoadBalancer Service or Ingress, delete it before you destroy the
cluster, or its load balancer can be left behind and keep costing money.

## Results

Measured on a local kind cluster and GitHub-hosted runners.

| Measure | Result |
|---|---|
| Pipeline: lint, tests, infrastructure checks, build, scan and publish | 1 min 20 s |
| High-severity Python package vulnerabilities with a fix | 5 before, 0 after |
| Test coverage | 100% of `app/`, 13 tests |
| 95th percentile response time for `/v1/network` | under 5 ms at about 1 request per second |
| Recovery after deleting all 3 pods | 7.4 s until every replacement was ready |
| Docker image size | 202 MB |

The response time is a light-load figure, not a load test result. The recovery
time is from one run, with the image already on the node.

![GitHub Actions run with all jobs passing](docs/images/github-actions.png)

## Problems I faced

### The pipeline blocked my first release

- **Problem:** Trivy found 5 high-severity vulnerabilities, in `msgpack`,
  `setuptools` and `urllib3`, and stopped the image from being published.
- **Cause:** the app does not use these packages. They are copies bundled
  inside `pip`, which was still in the final image.
- **Fix:** I removed `pip` from the image after installing the dependencies, and
  added the latest operating system updates. The next scan passed.

![Trivy blocking the first release](docs/images/trivy-failure.png)

### Prometheus returned no data

- **Problem:** the query was empty a few minutes after I turned monitoring on.
- **Cause:** Argo CD checks Git only every few minutes, so the ServiceMonitor had
  not been created yet.
- **Fix:** I refreshed the Argo CD application and waited for the next scrapes.

### My test traffic did not appear in the metrics

- **Problem:** `/healthz` and `/metrics` had data, but `/v1/network` did not.
- **Cause:** I was sending the requests to port 8443, which was forwarded to
  Argo CD and not to the API.
- **Fix:** I forwarded port 8080 to the API service and sent them there.

## Next steps

- Add an alert, release a broken version and measure the time to detect it and
  roll back.
- Turn on the SonarQube quality gate.
- Deploy to AWS EKS with the Terraform code.
