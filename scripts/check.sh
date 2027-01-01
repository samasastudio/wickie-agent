#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

VERBOSE=false
if [[ "${1:-}" == "--verbose" || "${1:-}" == "-v" ]]; then
  VERBOSE=true
fi

echo "==> 1/4 Unit tests"
if [[ "${VERBOSE}" == "true" ]]; then
  PYTHONPATH=src python3 -m unittest discover -s tests -v
else
  test_log="$(mktemp)"
  trap 'rm -f "${test_log}"' EXIT
  if PYTHONPATH=src python3 -m unittest discover -s tests >"${test_log}" 2>&1; then
    tail -n 3 "${test_log}"
  else
    cat "${test_log}" >&2
    exit 1
  fi
fi

echo "==> 2/4 Bash syntax & executable bits (bash -n)"
for script in scripts/*.sh .githooks/*; do
  if [[ ! -x "${script}" ]]; then
    echo "ERROR: ${script} is missing executable bit (+x)." >&2
    exit 1
  fi
done
bash -n scripts/*.sh .githooks/*
echo "OK: executable bits + bash -n scripts/*.sh .githooks/*"

echo "==> 3/4 ShellCheck"
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck \
    scripts/install-remote-env.sh \
    scripts/smoke-remote.sh \
    scripts/check.sh \
    scripts/check-secret-hygiene.sh \
    .githooks/pre-commit
  echo "OK: shellcheck"
elif [[ "${CI:-}" == "true" ]]; then
  echo "ERROR: shellcheck is required in CI but not installed." >&2
  exit 1
else
  echo "WARN: shellcheck not installed locally; skipping."
fi

echo "==> 4/4 Public-repo secret and state hygiene"
bash "${REPO_ROOT}/scripts/check-secret-hygiene.sh" --all

echo "ALL CHECKS PASSED."
