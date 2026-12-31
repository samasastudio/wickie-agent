#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

VERBOSE=false
if [[ "${1:-}" == "--verbose" || "${1:-}" == "-v" ]]; then
  VERBOSE=true
fi

echo "==> 1/5 Unit tests"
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

echo "==> 2/5 Bash syntax & executable bits (bash -n)"
for script in scripts/*.sh; do
  if [[ ! -x "${script}" ]]; then
    echo "ERROR: ${script} is missing executable bit (+x)." >&2
    exit 1
  fi
done
bash -n scripts/*.sh
echo "OK: executable bits + bash -n scripts/*.sh"

echo "==> 3/5 ShellCheck"
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck \
    scripts/bootstrap-vm.sh \
    scripts/install-remote-env.sh \
    scripts/migrate-from-gcp.sh \
    scripts/smoke-live.sh \
    scripts/smoke-remote.sh \
    scripts/wickie-trigger.sh \
    scripts/check.sh
  # SC1087, SC2317, and SC2329 (ShellCheck 0.10+ unused helper functions) occur strictly inside the verbatim /wizard template.sh library above # STAGES:.
  shellcheck -e SC1087,SC2317,SC2329 \
    scripts/cutover-wizard.sh \
    scripts/connect-wizard.sh
  echo "OK: shellcheck"
elif [[ "${CI:-}" == "true" ]]; then
  echo "ERROR: shellcheck is required in CI but not installed." >&2
  exit 1
else
  echo "WARN: shellcheck not installed locally; skipping."
fi

echo "==> 4/5 Terraform fmt and validate"
if command -v terraform >/dev/null 2>&1; then
  terraform -chdir=infra/terraform fmt -check -recursive
  if [[ ! -d infra/terraform/.terraform ]]; then
    terraform -chdir=infra/terraform init -backend=false -input=false >/dev/null
  fi
  terraform -chdir=infra/terraform validate
  echo "OK: terraform fmt + validate"
elif [[ "${CI:-}" == "true" ]]; then
  echo "ERROR: terraform is required in CI but not installed." >&2
  exit 1
else
  echo "WARN: terraform not installed locally; skipping."
fi

echo "==> 5/5 Public-repo secret and state hygiene"
tracked_bad="$(
  git ls-files \
    | grep -E '(^|/)(\.env|.*\.tfstate.*|\.terraform/|.*\.tfvars)$' \
    | grep -v '\.tfvars\.example$' \
    || true
)"
if [[ -n "${tracked_bad}" ]]; then
  echo "ERROR: sensitive or state files are tracked in Git:" >&2
  echo "${tracked_bad}" >&2
  exit 1
fi

secret_hits="$(git ls-files -z | xargs -0 grep -nE '(tskey-[A-Za-z0-9_-]{10}|gho_[A-Za-z0-9]{20}|ghp_[A-Za-z0-9]{20}|AIza[0-9A-Za-z_-]{20}|BEGIN [A-Z ]*PRIVATE KEY)' 2>/dev/null || true)"
if [[ -n "${secret_hits}" ]]; then
  echo "ERROR: potential secret material found in tracked files:" >&2
  echo "${secret_hits}" >&2
  exit 1
fi
echo "OK: public-repo hygiene"

echo "ALL CHECKS PASSED."
