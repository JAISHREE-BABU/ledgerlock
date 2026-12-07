#!/usr/bin/env bash
# Proves the policies REJECT bad files. If a rule is broken, this fails.
set -uo pipefail

CONFTEST_IMAGE="${CONFTEST_IMAGE:-openpolicyagent/conftest:v0.67.0}"
run() { docker run --rm -v "$PWD":/project -w /project "$CONFTEST_IMAGE" "$@"; }
out="$(mktemp)"
status=0

expect_reject() {  # args: file namespace minimum_violations [extra conftest flags]
  local file="$1" ns="$2" min="$3"
  shift 3
  if run test "$file" --policy policy --namespace "$ns" "$@" >"$out" 2>&1; then
    echo "NOT OK: $file was accepted but should be rejected"
    status=1
    return
  fi
  local n
  n="$(grep -c '^FAIL' "$out" || true)"
  if [ "$n" -ge "$min" ]; then
    echo "OK: $file rejected with $n violations (expected at least $min)"
  else
    echo "NOT OK: $file gave $n violations, expected at least $min"
    cat "$out"
    status=1
  fi
}

expect_reject policy/testdata/bad.Dockerfile        dockerfile 6 --parser dockerfile
expect_reject policy/testdata/bad-compose.yml       compose    5
expect_reject policy/testdata/bad-deployment.yaml   k8s        9

rm -f "$out"
[ "$status" -eq 0 ] && echo "Self-test passed: all bad files were rejected."
exit "$status"