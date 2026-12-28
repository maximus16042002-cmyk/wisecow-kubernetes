#!/usr/bin/env bash
# Starts a small Kubernetes cluster (k3s) inside one Docker container.
# Nothing is installed on the computer. To remove it again:
#   docker rm -f -v wisecow-k3s
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1 # Git Bash on Windows: do not change /paths

NAME=wisecow-k3s
K3S_IMAGE=rancher/k3s:v1.37.4-k3s1

# 6443 = Kubernetes itself (for kubectl), 8443 = HTTPS, 8088 = plain HTTP
docker run -d --name "$NAME" --privileged \
  -p 127.0.0.1:6443:6443 -p 127.0.0.1:8443:443 -p 127.0.0.1:8088:80 \
  "$K3S_IMAGE" server --disable metrics-server

echo "Waiting for Kubernetes and Traefik (one or two minutes, longer if the internet is slow)..."
for _ in $(seq 300); do
  docker exec "$NAME" kubectl -n kube-system get deployment traefik >/dev/null 2>&1 && break
  sleep 2
done

# The login file for kubectl. It is in .gitignore.
docker exec "$NAME" cat /etc/rancher/k3s/k3s.yaml > kubeconfig.yaml
export KUBECONFIG=kubeconfig.yaml
kubectl -n kube-system rollout status deployment/traefik --timeout=600s
kubectl get nodes

echo "Ready. Next: export KUBECONFIG=kubeconfig.yaml"
