#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${WICKIE_REPO_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
ROUTING_FILE="${WICKIE_ROUTING_FILE:-${REPO_ROOT}/hermes/profile/routing.yaml}"
HERMES_HOME="${HERMES_HOME:-/var/lib/wickie/.hermes}"
HERMES_PROFILE="${HERMES_PROFILE:-wickie}"
VAULT_PATH="${FRESNEL_VAULT_PATH:-/var/lib/fresnel/fresnel-wiki}"
SETTLE_SECONDS="${FRESNEL_SETTLE_SECONDS:-300}"
DRY_RUN=false

usage() {
  cat >&2 <<'EOF'
Usage: wickie-trigger.sh <enrich|compile|lint> [--vault <path>] [--dry-run]

Remote trigger entrypoint for Wickie workflows over Tailscale or IAP SSH.

Workflows:
  enrich   Run Inbox triage and non-destructive Enrichment into Sources
  compile  Run Compilation to synthesize Sources into the Wikispace
  lint     Run deterministic Lint CLI paired with deep LLM Lint

Options:
  --vault <path>  Override FRESNEL_VAULT_PATH (default: /var/lib/fresnel/fresnel-wiki)
  --dry-run       Print planned commands without invoking Hermes or mutating Fresnel
  -h, --help      Show this help text
EOF
}

if [[ $# -lt 1 ]]; then
  usage
  exit 2
fi

ACTION=""
case "$1" in
  enrich|compile|lint)
    ACTION="$1"
    shift
    ;;
  -h|--help)
    usage
    exit 0
    ;;
  *)
    echo "Error: unknown workflow '$1'." >&2
    usage
    exit 2
    ;;
esac

while [[ $# -gt 0 ]]; do
  case "$1" in
    --vault)
      if [[ $# -lt 2 ]]; then
        echo "Error: --vault requires a path argument." >&2
        usage
        exit 2
      fi
      VAULT_PATH="$2"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: unknown option '$1'." >&2
      usage
      exit 2
      ;;
  esac
done

case "${ACTION}" in
  enrich)
    ROUTE_KEY="enrichment"
    PROMPT="Run the fresnel-enrichment skill against Fresnel at ${VAULT_PATH} with a ${SETTLE_SECONDS}s Inbox settling window."
    ;;
  compile)
    ROUTE_KEY="compilation"
    PROMPT="Run the fresnel-compilation skill against Fresnel at ${VAULT_PATH} to synthesize Sources into the Wikispace."
    ;;
  lint)
    ROUTE_KEY="lint"
    PROMPT="Run the fresnel-lint skill against Fresnel at ${VAULT_PATH}, incorporating the deterministic Lint CLI report."
    ;;
esac

if [[ ! -f "${ROUTING_FILE}" ]]; then
  echo "Error: routing manifest not found at ${ROUTING_FILE}" >&2
  exit 1
fi

read_route_field() {
  local route_key="$1"
  local field_name="$2"
  python3 - "${ROUTING_FILE}" "${route_key}" "${field_name}" <<'PY'
import sys
import yaml

routing_path, route_key, field_name = sys.argv[1], sys.argv[2], sys.argv[3]
with open(routing_path, "r", encoding="utf-8") as handle:
    data = yaml.safe_load(handle)

routes = data.get("routes", {})
if route_key not in routes or field_name not in routes[route_key]:
    sys.stderr.write(f"Missing route field {route_key}.{field_name} in {routing_path}\n")
    sys.exit(1)

print(routes[route_key][field_name])
PY
}

MODEL="$(read_route_field "${ROUTE_KEY}" "model")"
SKILL="$(read_route_field "${ROUTE_KEY}" "skill")"

export PATH="/var/lib/wickie/.local/bin:/usr/local/bin:${PATH}"
export HERMES_HOME
export FRESNEL_VAULT_PATH="${VAULT_PATH}"
export FRESNEL_SETTLE_SECONDS="${SETTLE_SECONDS}"
if [[ -n "${GCP_PROJECT_ID:-}" && -z "${VERTEX_PROJECT_ID:-}" ]]; then
  export VERTEX_PROJECT_ID="${GCP_PROJECT_ID}"
fi
export VERTEX_REGION="${VERTEX_REGION:-global}"

if [[ "${DRY_RUN}" == "true" ]]; then
  echo "[dry-run] workflow=${ACTION} route=${ROUTE_KEY} profile=${HERMES_PROFILE} model=${MODEL} skill=${SKILL}"
  echo "[dry-run] vault=${VAULT_PATH} hermes_home=${HERMES_HOME}"
  if [[ "${ACTION}" == "lint" ]]; then
    echo "[dry-run] PYTHONPATH=${REPO_ROOT}/src python3 -m wickie_agent.lint ${VAULT_PATH} --format json"
  fi
  echo "[dry-run] hermes -p ${HERMES_PROFILE} chat -q \"${PROMPT}\" --oneshot --model ${MODEL} --skills ${SKILL} --provider vertex --checkpoints"
  exit 0
fi

if [[ ! -d "${VAULT_PATH}" ]]; then
  echo "Error: Fresnel vault directory does not exist at ${VAULT_PATH}" >&2
  exit 1
fi

LINT_CLI_STATUS=0
LINT_REPORT_FILE=""
if [[ "${ACTION}" == "lint" ]]; then
  LINT_REPORT_FILE="$(mktemp "${TMPDIR:-/tmp}/wickie-lint-report.XXXXXX.json")"
  trap 'rm -f "${LINT_REPORT_FILE}"' EXIT
  echo "Running deterministic Lint CLI against ${VAULT_PATH}..."
  if ! PYTHONPATH="${REPO_ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}" \
    python3 -m wickie_agent.lint "${VAULT_PATH}" --format json | tee "${LINT_REPORT_FILE}"; then
    LINT_CLI_STATUS=$?
    echo "Deterministic Lint CLI reported findings (exit ${LINT_CLI_STATUS}); continuing to LLM Lint pass." >&2
  fi
  PROMPT="Run the fresnel-lint skill against Fresnel at ${VAULT_PATH}. Use the precomputed deterministic Lint CLI JSON report at ${LINT_REPORT_FILE} (exit status ${LINT_CLI_STATUS}) without re-running the Lint CLI."
fi

if ! command -v hermes >/dev/null 2>&1; then
  echo "Error: hermes CLI is not installed on PATH." >&2
  exit 1
fi

hermes -p "${HERMES_PROFILE}" chat \
  -q "${PROMPT}" \
  --oneshot \
  --model "${MODEL}" \
  --skills "${SKILL}" \
  --provider vertex \
  --checkpoints

exit "${LINT_CLI_STATUS}"
