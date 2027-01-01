#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

MODE="all"
for arg in "$@"; do
  case "$arg" in
    --staged)
      MODE="staged"
      ;;
    --all)
      MODE="all"
      ;;
    -h|--help)
      echo "Usage: bash scripts/check-secret-hygiene.sh [--all|--staged]"
      exit 0
      ;;
    *)
      echo "ERROR: Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

files=()
if [[ "${MODE}" == "staged" ]]; then
  while IFS= read -r -d '' path; do
    if [[ -f "${path}" ]]; then
      files+=("${path}")
    fi
  done < <(git diff --cached --name-only --diff-filter=ACM -z)
else
  while IFS= read -r -d '' path; do
    if [[ -f "${path}" ]]; then
      files+=("${path}")
    fi
  done < <(git ls-files -z --cached --others --exclude-standard)
fi

if [[ "${#files[@]}" -eq 0 ]]; then
  echo "OK: public-repo hygiene (${MODE}, 0 files)"
  exit 0
fi

bad_paths=()
for path in "${files[@]}"; do
  if [[ "${path}" =~ (^|/)(\.env|.*\.tfstate.*|\.terraform/.*|.*\.tfvars)$ ]] \
    && [[ ! "${path}" =~ \.tfvars\.example$ ]]; then
    bad_paths+=("${path}")
  fi
done

if [[ "${#bad_paths[@]}" -gt 0 ]]; then
  echo "ERROR: sensitive or state files are tracked/staged/untracked in Git:" >&2
  printf '%s\n' "${bad_paths[@]}" >&2
  exit 1
fi

SECRET_REGEX='(tskey-[A-Za-z0-9_-]{10}|gho_[A-Za-z0-9]{20}|ghp_[A-Za-z0-9]{20}|AIza[0-9A-Za-z_-]{20}|BEGIN [A-Z ]*PRIVATE KEY)'
secret_hits="$(printf '%s\0' "${files[@]}" | xargs -0 grep -nE "${SECRET_REGEX}" 2>/dev/null || true)"
if [[ -n "${secret_hits}" ]]; then
  echo "ERROR: potential secret material found in files:" >&2
  echo "${secret_hits}" >&2
  exit 1
fi

echo "OK: public-repo hygiene (${MODE}, ${#files[@]} files)"
