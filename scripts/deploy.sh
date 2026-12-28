#!/usr/bin/env bash
# Puts Wisecow on the cluster that kubectl points to.
# Usage: scripts/deploy.sh IMAGE
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1 # Git Bash on Windows: do not change /paths

IMAGE="${1:?Usage: scripts/deploy.sh IMAGE}"
HOST=wisecow.localhost

kubectl apply -f k8s/namespace.yaml

# Make a self-signed certificate if the cluster has none yet.
# The private key goes into a Kubernetes secret and is then deleted here.
if ! kubectl -n wisecow get secret wisecow-tls >/dev/null 2>&1; then
  trap 'rm -f wisecow.key' EXIT
  openssl req -x509 -newkey rsa:2048 -nodes -days 90 \
    -subj "/CN=$HOST" -addext "subjectAltName=DNS:$HOST" \
    -keyout wisecow.key -out wisecow.crt 2>/dev/null
  kubectl -n wisecow create secret tls wisecow-tls \
    --cert=wisecow.crt --key=wisecow.key
fi

kubectl apply -f k8s/service.yaml -f k8s/retry.yaml -f k8s/ingress.yaml \
  -f k8s/network-policy.yaml

# Use the given image instead of the one written in deployment.yaml
kubectl set image --local -f k8s/deployment.yaml wisecow="$IMAGE" -o yaml \
  | kubectl apply -f -

kubectl -n wisecow rollout status deployment/wisecow --timeout=180s

# Save the public certificate, so that a client can check the HTTPS connection
kubectl -n wisecow get secret wisecow-tls -o jsonpath='{.data.tls\.crt}' \
  | base64 -d > wisecow.crt
echo "Deployed $IMAGE"
