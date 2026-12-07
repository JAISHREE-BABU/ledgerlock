#!/usr/bin/env bash
# Run the policy rules against the real project files.
set -euo pipefail

CONFTEST_IMAGE="${CONFTEST_IMAGE:-openpolicyagent/conftest:v0.67.0}"
run() { docker run --rm -v "$PWD":/project -w /project "$CONFTEST_IMAGE" "$@"; }

echo "== Dockerfile =="
run test Dockerfile --parser dockerfile --policy policy --namespace dockerfile

echo "== docker-compose.yml =="
run test docker-compose.yml --policy policy --namespace compose

echo "== Kubernetes manifests =="
run test k8s/*.yaml --policy policy --namespace k8s

echo "All policy checks passed."