#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

RELEASE="webapp"
NAMESPACE="${NAMESPACE:-oq8thx}"
CHART="./helm/webapp"

if ! command -v helm >/dev/null 2>&1; then
  echo "ERROR: Helm is not installed: https://helm.sh/docs/intro/install/" >&2
  exit 1
fi

# The chart can only read files inside its own folder
mkdir -p "$CHART/files"
cp nginx/nginx.conf nginx/index.html "$CHART/files/"

# Installs the release if it does not exist, upgrades it otherwise.
# Extra arguments are passed to Helm, e.g. ./deploy.sh --set python.image.tag=2.0
helm upgrade --install "$RELEASE" "$CHART" \
  --namespace "$NAMESPACE" \
  --create-namespace \
  --wait --timeout 3m \
  "$@"

helm status "$RELEASE" --namespace "$NAMESPACE"
