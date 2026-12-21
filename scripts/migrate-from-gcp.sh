#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TF_DIR="${REPO_ROOT}/infra/terraform"

STAGE=""
PROJECT_ID="${GCP_PROJECT_ID:-}"
VM_NAME="${WICKIE_VM_NAME:-wickie-fresnel-vm}"
ZONE="${GCP_ZONE:-us-central1-a}"
EXPORT_MEMORY=""
DRY_RUN=false
YES_DESTROY=false

REMOTE_MEMORY_PATH="/var/lib/wickie/.hermes/profiles/wickie/memories/MEMORY.md"
UNITS=(
  "wickie-enrich.timer"
  "wickie-compile.timer"
  "wickie-lint.timer"
  "fresnel-obsidian-sync.service"
)

usage() {
  cat >&2 <<'EOF'
Usage: migrate-from-gcp.sh --stage <pause-gcp|resume-gcp|destroy-gcp> [options]

Staged cutover helper from the legacy GCE/Hermes VM to Remote Antigravity.

Stages:
  pause-gcp     Stop and disable the 4 Wickie/sync systemd units on the GCE VM
                and optionally copy MEMORY.md read-only to a local file.
  resume-gcp    Rollback: re-enable and start those 4 systemd units on the VM.
  destroy-gcp   Run terraform destroy for infra/terraform after explicit confirmation.

Options:
  --stage <name>            Required migration stage
  --project <project-id>    GCP project ID (defaults to GCP_PROJECT_ID env var)
  --vm <name>               VM name (default: wickie-fresnel-vm)
  --zone <zone>             GCP zone (default: us-central1-a)
  --export-memory <path>    With pause-gcp, copy VM MEMORY.md read-only to this local file
  --dry-run                 Print commands without executing gcloud or terraform
  --yes-destroy-gcp         Skip interactive confirmation for destroy-gcp
  -h, --help                Show this help text
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --stage)
      if [[ $# -lt 2 ]]; then
        echo "Error: --stage requires a value." >&2
        usage
        exit 2
      fi
      STAGE="$2"
      shift 2
      ;;
    --project)
      if [[ $# -lt 2 ]]; then
        echo "Error: --project requires a value." >&2
        usage
        exit 2
      fi
      PROJECT_ID="$2"
      shift 2
      ;;
    --vm)
      if [[ $# -lt 2 ]]; then
        echo "Error: --vm requires a value." >&2
        usage
        exit 2
      fi
      VM_NAME="$2"
      shift 2
      ;;
    --zone)
      if [[ $# -lt 2 ]]; then
        echo "Error: --zone requires a value." >&2
        usage
        exit 2
      fi
      ZONE="$2"
      shift 2
      ;;
    --export-memory)
      if [[ $# -lt 2 ]]; then
        echo "Error: --export-memory requires a path." >&2
        usage
        exit 2
      fi
      EXPORT_MEMORY="$2"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    --yes-destroy-gcp)
      YES_DESTROY=true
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

case "${STAGE}" in
  pause-gcp|resume-gcp|destroy-gcp)
    ;;
  "")
    echo "Error: --stage is required." >&2
    usage
    exit 2
    ;;
  *)
    echo "Error: invalid stage '${STAGE}'." >&2
    usage
    exit 2
    ;;
esac

if [[ "${STAGE}" == "pause-gcp" || "${STAGE}" == "resume-gcp" ]]; then
  if [[ -z "${PROJECT_ID}" ]]; then
    echo "Error: --project (or GCP_PROJECT_ID) is required for stage '${STAGE}'." >&2
    exit 2
  fi
fi

run_cmd() {
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] $*"
    return 0
  fi
  "$@"
}

UNIT_LIST="${UNITS[*]}"

case "${STAGE}" in
  pause-gcp)
    if [[ -n "${EXPORT_MEMORY}" ]]; then
      echo "==> Exporting VM MEMORY.md read-only to ${EXPORT_MEMORY}"
      if [[ "${DRY_RUN}" == "true" ]]; then
        echo "[dry-run] gcloud compute ssh ${VM_NAME} --project=${PROJECT_ID} --zone=${ZONE} --tunnel-through-iap --command=\"sudo cat ${REMOTE_MEMORY_PATH}\" > ${EXPORT_MEMORY}"
      else
        mkdir -p "$(dirname "${EXPORT_MEMORY}")"
        gcloud compute ssh "${VM_NAME}" \
          --project="${PROJECT_ID}" \
          --zone="${ZONE}" \
          --tunnel-through-iap \
          --command="sudo cat ${REMOTE_MEMORY_PATH}" > "${EXPORT_MEMORY}"
        echo "OK: exported read-only copy to ${EXPORT_MEMORY} (VM MEMORY.md untouched)."
      fi
    fi

    echo "==> Pausing legacy Wickie systemd timers and continuous sync on ${VM_NAME}"
    run_cmd gcloud compute ssh "${VM_NAME}" \
      --project="${PROJECT_ID}" \
      --zone="${ZONE}" \
      --tunnel-through-iap \
      --command="sudo systemctl stop ${UNIT_LIST} && sudo systemctl disable ${UNIT_LIST}"
    ;;

  resume-gcp)
    echo "==> Resuming legacy Wickie systemd timers and continuous sync on ${VM_NAME}"
    run_cmd gcloud compute ssh "${VM_NAME}" \
      --project="${PROJECT_ID}" \
      --zone="${ZONE}" \
      --tunnel-through-iap \
      --command="sudo systemctl enable ${UNIT_LIST} && sudo systemctl start ${UNIT_LIST}"
    ;;

  destroy-gcp)
    if [[ "${DRY_RUN}" == "true" ]]; then
      echo "[dry-run] terraform -chdir=${TF_DIR} plan -destroy"
      echo "[dry-run] terraform -chdir=${TF_DIR} destroy"
      exit 0
    fi

    if [[ "${YES_DESTROY}" != "true" ]]; then
      if [[ ! -t 0 ]]; then
        echo "Error: destroy-gcp requires --yes-destroy-gcp in non-interactive mode." >&2
        exit 1
      fi
      read -r -p "Type DESTROY to permanently remove GCE/Secret Manager resources in ${TF_DIR}: " confirm
      if [[ "${confirm}" != "DESTROY" ]]; then
        echo "Aborted: confirmation did not match DESTROY." >&2
        exit 1
      fi
    fi

    terraform -chdir="${TF_DIR}" plan -destroy
    terraform -chdir="${TF_DIR}" destroy -auto-approve
    ;;
esac
