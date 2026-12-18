# Kubernetes homework: two-tier web application

**Neptun code:** OQ8THX

Contents: [1. Application overview](#1-application-overview) · [2. Architecture](#2-architecture) · [3. Docker image creation](#3-docker-image-creation) · [4. Kubernetes deployment](#4-kubernetes-deployment) · [5. Load generation](#5-load-generation) · [6. Resource management](#6-resource-management) · [7. HPA](#7-hpa) · [8. Fault tolerance](#8-fault-tolerance) · [9. Helm](#9-helm) · [10. Test results](#10-test-results)

## 1. Application overview

The application has three components. All of them run in the `oq8thx` namespace.

| Component | Deployment | Role |
|---|---|---|
| Nginx frontend | `nginx-frontend` | Serves the HTML page and forwards `/api/...` and `/health` to the backend |
| Python backend | `python-backend` | Flask application with the HTTP API, scaled by the HPA between 2 and 5 replicas |
| Load generator | `python-load-generator` | Sends CPU-intensive requests to the backend Service |

The backend and the load generator use the same Docker image. The `APP_MODE` environment variable selects the mode (`server` or `load-generator`).

| Endpoint | Description |
|---|---|
| `/api/message` | Returns a JSON message |
| `/api/info` | Returns the hostname of the Pod and the application version |
| `/api/compute?seconds=N` | Searches for prime numbers for N seconds (default 5, maximum 15) |
| `/health` | Returns HTTP 200, used by the readiness and liveness probes |

**Ports.** RandomPort-1 (backend Service) is `8347`, RandomPort-2 (NodePort) is `31847`.

**Namespace.** Kubernetes only allows lowercase namespace names, so the Neptun code is written as `oq8thx`. The assignment mentions both `webapp` and the Neptun code as the namespace. This solution uses the Neptun code everywhere, as required in section 10.3, and `webapp` is the name of the Helm release.

**Environments.**

| | Department cluster (final results) | Local development |
|---|---|---|
| Cluster | 1 control plane + 4 worker nodes, Kubernetes v1.30.14 | minikube v1.39.0, Kubernetes v1.37.0, Docker driver on WSL 2 |
| Helm | v4.3.0 | v3.22.2 |
| Image | `patrikzold/python-homework` from Docker Hub | the same image |

The application was developed and first tested on minikube, then deployed to the department cluster as requested. All screenshots in this README are from the department cluster, except the local image build and the plain manifests.

```
kubernetes-homework/
├── python-app/        application source, Dockerfile
├── nginx/             HTML page and Nginx configuration
├── k8s/               plain Kubernetes manifests
├── helm/webapp/       Helm chart
├── docs/              screenshots and the HPA log
├── deploy.sh          install or upgrade with Helm
└── README.md
```

## 2. Architecture

```mermaid
flowchart TD
    B["Browser / HTTP client"] -->|"NodePort 31847"| NS["Service nginx-frontend"]
    NS --> N["Nginx frontend, 1 replica"]
    NC["ConfigMap nginx-config"] -.->|"mounted files"| N
    N -->|"http://python-backend:8347"| PS["Service python-backend, ClusterIP"]
    LC["ConfigMap load-generator-config"] -.->|"envFrom"| L["Load generator, 1 replica"]
    L -->|"http://python-backend:8347"| PS
    PS --> P["Python backend, 2-5 replicas, port 5000"]
    H["HPA python-hpa, CPU target 50%"] -.->|"sets replica count"| P
```

Nginx and the load generator reach the backend through the DNS name of its Service. No Pod IP address is used anywhere. The load generator does not go through Nginx.

## 3. Docker image creation

The image is built locally and pushed to Docker Hub, so every node of the cluster can pull it:

```bash
docker build -t python-homework:1.0 python-app
docker tag python-homework:1.0 patrikzold/python-homework:1.0
docker push patrikzold/python-homework:1.0
```

Version 2.0, used for the rolling update, was built and pushed the same way.

Local test of the image without Kubernetes:

```bash
docker run -d --rm --name hw-test -p 5000:5000 python-homework:1.0
curl "localhost:5000/api/compute?seconds=2"
docker stop hw-test
```

## 4. Kubernetes deployment

### Department cluster

The cluster is reached through a jump server with the shared SSH key. The project is copied to a personal work folder and deployed there:

```bash
# on the local machine
tar czf /tmp/oq8thx.tgz --exclude=.git --exclude=docs .
scp -i ~/kulcs.pem /tmp/oq8thx.tgz kube@130.127.132.205:work/oq8thx/

# on the jump server
cd ~/work/oq8thx && tar xzf oq8thx.tgz && rm oq8thx.tgz
./deploy.sh
```

The NodePort is available on the internal address of any node, for example `http://10.254.0.141:31847`. That network is not reachable from outside, so the page was opened in a local browser through an SSH tunnel:

```bash
ssh -i ~/kulcs.pem -N -L 8080:10.254.0.141:31847 kube@130.127.132.205
# then open http://localhost:8080
```

### Plain manifests

The `k8s/` folder contains the same resources as plain YAML files. They were used on minikube before the Helm chart was created:

```bash
kubectl create namespace oq8thx
kubectl apply -f k8s/
kubectl get all -n oq8thx
```

`k8s/nginx-configmap.yaml` is generated from the files in `nginx/`:

```bash
kubectl create configmap nginx-config -n oq8thx \
  --from-file=nginx/nginx.conf --from-file=nginx/index.html \
  --dry-run=client -o yaml > k8s/nginx-configmap.yaml
```

The plain manifests and the Helm chart create the same resources, so only one of them can be used at a time. Delete the namespace before switching to Helm (`kubectl delete namespace oq8thx`).

## 5. Load generation

The load generator sends a batch of parallel requests to `/api/compute`, waits, and repeats this indefinitely. The result or the error of every request is written to the log. All parameters come from the `load-generator-config` ConfigMap through `envFrom`.

| ConfigMap key | Helm value | Initial value | Meaning |
|---|---|---|---|
| `BACKEND_URL` | built from `python.service.port` | `http://python-backend:8347` | Address of the backend Service |
| `REQUEST_INTERVAL` | `loadGenerator.config.requestInterval` | 1 | Delay between batches in seconds |
| `COMPUTE_DURATION` | `loadGenerator.config.computeDuration` | 5 | Length of one calculation in seconds |
| `CONCURRENT_REQUESTS` | `loadGenerator.config.concurrentRequests` | 3 | Parallel requests in one batch |

### Experiments on the department cluster

| Load | Interval | Duration | Parallel requests | Measured CPU utilization | Replicas |
|---|---|---|---|---|---|
| Low | 20 s | 1 s | 1 | 1–20% | 2 |
| Medium (initial values) | 1 s | 5 s | 3 | 308% with 5 replicas | 5 |
| High | 1 s | 10 s | 10 | 361–461% with 5 replicas | 5 |

The medium load already reaches the maximum replica count. The CPU request is only 100m, so the 50% target means 50m per Pod, and a single running calculation uses far more than that.

Environment variables are read when the container starts, so a changed ConfigMap only takes effect after a restart. The Helm chart does this automatically (see [section 9](#9-helm)).

## 6. Resource management

| Component | CPU request | CPU limit | Memory request | Memory limit |
|---|---|---|---|---|
| Python backend | 100m | 500m | 128Mi | 256Mi |
| Nginx frontend | 50m | 250m | 64Mi | 128Mi |
| Load generator | 50m | 200m | 64Mi | 128Mi |

**1. What is the difference between CPU requests and CPU limits?**
The request is the amount reserved for the container. The scheduler only places the Pod on a node that has this much unreserved CPU. The limit is the maximum the container may use, even if the node has free capacity.

**2. What happens when a container tries to consume more CPU than its limit?**
It is throttled: the kernel lets it run for only a part of each scheduling period. It becomes slower but it is not stopped. In the high-load experiment the busiest backend Pods used 441m and 456m, close to the 500m limit.

**3. What happens when a container exceeds its memory limit?**
Memory cannot be throttled, so the kernel kills the process (`OOMKilled`). The kubelet then restarts the container according to the restart policy of the Pod.

**4. Why are CPU requests important for HPA?**
The HPA calculates utilization as a percentage of the request. Without a CPU request it cannot calculate utilization and does not scale on it.

**5. Which component should consume most of the CPU during the high-load experiment?**
The Python backend, because it runs the calculation. This was confirmed by the measurement: the backend Pods used up to 456m each, while Nginx used 1m and the load generator 3m, as it mostly waits for responses.

## 7. HPA

The HPA (`python-hpa`, `autoscaling/v2`) keeps the backend between 2 and 5 replicas with a CPU target of 50%.

```
utilization      = average CPU usage of the Pods / CPU request
desired replicas = ceil(current replicas × current utilization / target utilization)
```

With a request of 100m, the 50% target corresponds to an average usage of 50m per Pod. Two steps from the scale-up experiment:

- 2 replicas at 240%: ceil(2 × 240 / 50) = 10, limited by the maximum to **5 replicas** (the HPA reached it in two steps, through 4)
- 5 replicas at 461%: ceil(5 × 461 / 50) = 47, still **5 replicas**

### Experiment A: minimum replica count

With low load the utilization stayed between 1% and 20%, and the backend ran with 2 replicas.

### Experiment B: scale up

After switching to high load, the HPA increased the replica count from 2 to 4 and then to 5, within about a minute. Utilization was still above 400%, but the count did not exceed 5. `kubectl describe hpa` shows this as `ScalingLimited: TooManyReplicas`.

![HPA log during scale-up](docs/13-hpa-scale-up-watch.png)

![HPA events and conditions](docs/14-hpa-scale-up-describe.png)

The `FailedGetResourceMetric` warnings are from the first minute after installation, when the metrics-server had no data about the new Pods yet.

### Experiment C: scale down

After reducing the load, utilization dropped below 10%, and the replica count returned from 5 to 2 in two steps: to 3 about three minutes later, and to 2 about four minutes after that. The delay is the default 300-second stabilization window: when scaling down, the HPA applies the highest recommendation of the last five minutes, so a short pause in the load does not remove Pods. The intermediate step to 3 was most likely caused by the Pod deleted in the fault tolerance experiment, which was running at the same time: its replacement had no metrics yet, and the HPA handles such Pods conservatively when it scales down.

![Scaling back to two replicas](docs/12-hpa-scale-down.png)

The complete log of both experiments is in [docs/hpa-watch.txt](docs/hpa-watch.txt).

## 8. Fault tolerance

### Python backend

Pod `64g96` was deleted. The replacement `9dwcx` was running 12 seconds later, the replica count did not change, and all six requests sent through Nginx were answered, one of them already by the new Pod.

![Python Pod recovery](docs/11-python-recovery.png)

### Nginx frontend

Pod `mgqsd` was deleted and `svl47` was created in its place. After the rollout finished, the page returned `HTTP 200`. Nginx has only one replica, so the page is unavailable for a few seconds while the new Pod starts.

![Nginx Pod recovery](docs/10-nginx-recovery.png)

### Explanation

**What is the role of a Deployment?**
It describes the desired state of the application: image, replica count and update strategy. It creates and manages ReplicaSets, and it performs rolling updates and rollbacks.

**What is the role of a ReplicaSet?**
It keeps the given number of identical Pods running. If there are fewer Pods than required, it creates new ones.

**What is the role of a Service?**
It provides a stable DNS name and IP address for a changing group of Pods, and distributes the connections among the ready ones.

**Why does deleting a Pod not permanently break the application?**
The ReplicaSet notices the missing Pod and creates a new one. The Service removes the deleted Pod from its endpoints and adds the new one when its readiness probe succeeds. Clients use the Service, so they do not have to know about the change.

**What happens to the HPA replica count when a Python Pod is deleted?**
It does not change. The HPA sets the desired count based on CPU utilization, while replacing the missing Pod is the task of the ReplicaSet.

## 9. Helm

The chart is in `helm/webapp`, and its name is `OQ8THXHW`. All settings are in `values.yaml`. They are listed in the [README of the chart](helm/webapp/README.md).

### Install or upgrade

```bash
./deploy.sh
```

The script checks that Helm is installed, copies the Nginx files into the chart, runs `helm upgrade --install`, and prints the status of the release. The namespace is created by `--create-namespace`.

A setting can be changed in `values.yaml`, or given as an argument:

```bash
./deploy.sh --set python.image.tag=2.0
```

The Pod templates of Nginx and the load generator contain the checksum of their ConfigMap. When the ConfigMap changes, the checksum changes too, so the upgrade restarts the affected Pods automatically.

### Replica count and the HPA

The first upgrade on the department cluster failed with a conflict on `.spec.replicas`:

![Helm 4 conflict](docs/08-helm4-replicas-conflict.png)

Helm 4 applies resources with server-side apply. The chart set `replicas: 2`, while the HPA had already changed the same field, so Kubernetes refused to let Helm overwrite it. Helm 3, used on minikube, overwrote the field instead, and the HPA corrected it again a few seconds later.

The fix: the Deployment template sets the replica count only when the release is installed. After that, the HPA alone manages it.

```yaml
spec:
  {{- if .Release.IsInstall }}
  replicas: {{ .Values.python.replicas }}
  {{- end }}
```

This works with both Helm versions, and upgrades no longer interfere with the HPA. In the later experiments the backend stayed at 5 replicas during every upgrade.

### Validate and inspect

```bash
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace oq8thx
helm list -n oq8thx
helm status webapp -n oq8thx
helm get values webapp -n oq8thx
```

### Application updates

- **HTML page:** after editing `nginx/index.html`, `./deploy.sh` updates the ConfigMap and restarts Nginx. No image has to be built.
- **Python application:** version 2.0 has a changed message. It was deployed with `./deploy.sh --set python.image.tag=2.0`, and Kubernetes performed a rolling update: the new Pods (`7c9bf9fb4b-...`) started before the old ones (`76d94d47b7-...`) were stopped.

After the experiments the page was restored to version 1, and the repository contains the initial values of the assignment.

### Uninstall

```bash
helm uninstall webapp -n oq8thx
```

This removes every resource created by the chart: the three Deployments with their Pods, the two Services, the two ConfigMaps and the HPA. The `oq8thx` namespace remains, because it is not part of the chart. It can be deleted with `kubectl delete namespace oq8thx`. The application was installed again with `./deploy.sh`, and it is still running on the department cluster.

## 10. Test results

| No. | Test | Result | Evidence |
|---|---|---|---|
| 1 | Access the frontend | Nginx returns the HTML page | [06](docs/06-frontend-pod-1.png) |
| 2 | Call `/api/message` | JSON response | [05](docs/05-deploy-and-initial-load.png) |
| 3 | Call `/api/info` repeatedly | Three different hostnames | [05](docs/05-deploy-and-initial-load.png), [06](docs/06-frontend-pod-1.png), [07](docs/07-frontend-pod-2.png) |
| 4 | Call `/api/compute` | Calculation runs for the given time | [01](docs/01-docker-build-and-test.png) |
| 5 | Inspect backend replicas | Two Pods after installation, spread over the nodes | [05](docs/05-deploy-and-initial-load.png), [19](docs/19-helm-reinstall.png) |
| 6 | Inspect resource consumption | Node and Pod metrics are available | [19](docs/19-helm-reinstall.png) |
| 7 | Increase the load | CPU utilization rises from 2% to 461% | [13](docs/13-hpa-scale-up-watch.png) |
| 8 | Observe the HPA | Replicas increase from 2 to 5 | [13](docs/13-hpa-scale-up-watch.png), [14](docs/14-hpa-scale-up-describe.png) |
| 9 | Reduce the load | Replicas return from 5 to 2 | [12](docs/12-hpa-scale-down.png) |
| 10 | Delete a Python Pod | Replacement Pod is created | [11](docs/11-python-recovery.png) |
| 11 | Delete the Nginx Pod | Replacement Pod is created | [10](docs/10-nginx-recovery.png) |
| 12 | Change a ConfigMap | New load values and new HTML page are used | [09](docs/09-helm-upgrade-low-load.png), [15](docs/15-nginx-page-update.png) |
| 13 | Upgrade the Python image | Rolling update to 2.0 | [16](docs/16-rolling-update-result.png), [17](docs/17-rolling-update-pods.png) |
| 14 | Deploy using Helm | All resources are installed | [05](docs/05-deploy-and-initial-load.png) |
| 15 | Upgrade using Helm | Configuration change is applied | [09](docs/09-helm-upgrade-low-load.png) |
| 16 | Uninstall using Helm | Release is removed, reinstall works | [18](docs/18-helm-uninstall.png), [19](docs/19-helm-reinstall.png) |

### Image and cluster

Building and testing the image locally:

![Docker build and test](docs/01-docker-build-and-test.png)

Pushing both versions to Docker Hub:

![Docker Hub push](docs/02-docker-hub-push.png)

The department cluster:

![Department cluster nodes and Helm version](docs/03-department-cluster.png)

Validating the chart:

![helm lint and helm template](docs/04-helm-lint-template.png)

### Installation

The Pods are spread over the four worker nodes, the image comes from Docker Hub, and requests through the NodePort are answered by several backend Pods. The initial load had already scaled the backend to 5 replicas in the first 80 seconds:

![Deployment on the department cluster](docs/05-deploy-and-initial-load.png)

### Frontend

The same page in the browser, answered by two different backend Pods:

![Response from the first Pod](docs/06-frontend-pod-1.png)

![Response from the second Pod](docs/07-frontend-pod-2.png)

### Helm upgrade with new load-generator values

![Helm upgrade](docs/09-helm-upgrade-low-load.png)

### HTML page update and rolling update to version 2.0

![HTML page update](docs/15-nginx-page-update.png)

![Rolling update result](docs/16-rolling-update-result.png)

![Rolling update Pod changes](docs/17-rolling-update-pods.png)

### Uninstall and reinstall

The history shows all revisions, including the failed upgrade described in [section 9](#replica-count-and-the-hpa):

![Helm uninstall](docs/18-helm-uninstall.png)

![Helm reinstall and resource metrics](docs/19-helm-reinstall.png)

The node metrics include the load of other users of the shared cluster.

### Plain manifests on minikube

![Deployment with plain manifests](docs/20-plain-manifests-minikube.png)
