# OQ8THXHW Helm chart

Deploys the Nginx frontend, the Python backend with its HPA, and the load generator.

```bash
# from the root of the repository
./deploy.sh
```

The `files/` folder contains copies of `nginx/nginx.conf` and `nginx/index.html`, because a chart can only read files inside its own folder. `deploy.sh` refreshes them before every deployment, so edit the originals in `nginx/`.

The backend Deployment sets `replicas` only at installation. After that the HPA manages the replica count, so upgrades do not conflict with it.

| Value | Default | Description |
|---|---|---|
| `python.image.repository` | `patrikzold/python-homework` | Image of the backend and the load generator |
| `python.image.tag` | `"1.0"` | Image tag |
| `python.image.pullPolicy` | `IfNotPresent` | Image pull policy |
| `python.replicas` | `2` | Initial backend replicas |
| `python.service.port` | `8347` | Backend Service port (RandomPort-1) |
| `python.resources` | 100m / 500m, 128Mi / 256Mi | CPU and memory request / limit |
| `hpa.minReplicas` | `2` | Minimum replicas |
| `hpa.maxReplicas` | `5` | Maximum replicas |
| `hpa.targetCPUUtilizationPercentage` | `50` | CPU target |
| `nginx.image.repository` | `nginx` | Nginx image |
| `nginx.image.tag` | `"1.28"` | Nginx image tag |
| `nginx.replicas` | `1` | Nginx replicas |
| `nginx.service.type` | `NodePort` | Service type |
| `nginx.service.port` | `80` | Service port |
| `nginx.service.nodePort` | `31847` | External port (RandomPort-2) |
| `nginx.resources` | 50m / 250m, 64Mi / 128Mi | CPU and memory request / limit |
| `loadGenerator.replicas` | `1` | Load generator replicas |
| `loadGenerator.config.requestInterval` | `1` | Delay between batches in seconds |
| `loadGenerator.config.computeDuration` | `5` | Length of one calculation in seconds |
| `loadGenerator.config.concurrentRequests` | `3` | Parallel requests in one batch |
| `loadGenerator.resources` | 50m / 200m, 64Mi / 128Mi | CPU and memory request / limit |
