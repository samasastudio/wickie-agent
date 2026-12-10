#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${WICKIE_REPO_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"

WICKIE_USER="${WICKIE_USER:-wickie}"
FRESNEL_VAULT_NAME="${FRESNEL_VAULT_NAME:-fresnel-wiki}"
FRESNEL_VAULT_PATH="${FRESNEL_VAULT_PATH:-/var/lib/fresnel/fresnel-wiki}"
HERMES_HOME="${HERMES_HOME:-/var/lib/wickie/.hermes}"
HERMES_PROFILE="${HERMES_PROFILE:-wickie}"
GCP_PROJECT_ID="${GCP_PROJECT_ID:-}"
HERMES_INSTALL_CMD="${HERMES_INSTALL_CMD:-curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh | bash}"
HERDR_INSTALL_CMD="${HERDR_INSTALL_CMD:-curl -fsSL https://herdr.dev/install.sh | bash}"
DRY_RUN=false
ENABLE_TIMERS=false

usage() {
  cat >&2 <<'EOF'
Usage: bootstrap-vm.sh [--vault <path>] [--project <gcp-project-id>] [--enable-timers] [--dry-run]

Idempotent Ubuntu 24.04 LTS bootstrap for the Wickie GCP Compute Engine VM.
Fetches runtime secrets from GCP Secret Manager (zero secrets in Git), configures
obsidian-headless with Private Zone hard-excluded, installs Hermes Agent with the
wickie profile, wickie-guardrail plugin, Wickie skills, vendor obsidian-skills,
Herdr/Ovis integration, and systemd services and timers.

By default, unattended timers (wickie-enrich.timer, wickie-compile.timer,
wickie-lint.timer) are installed but left disabled until scripts/smoke-live.sh
passes. Run with --enable-timers after live verification to gate and enable them.

Options:
  --vault <path>       Target non-Git Fresnel vault path (default: /var/lib/fresnel/fresnel-wiki)
  --project <id>       GCP project ID for Secret Manager and Vertex AI
  --enable-timers      Run scripts/smoke-live.sh and enable unattended systemd timers only on success
  --dry-run            Validate invariants and print planned actions without modifying the host
  -h, --help           Show this help text
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --vault)
      if [[ $# -lt 2 ]]; then
        echo "Error: --vault requires a path argument." >&2
        usage
        exit 2
      fi
      FRESNEL_VAULT_PATH="$2"
      shift 2
      ;;
    --project)
      if [[ $# -lt 2 ]]; then
        echo "Error: --project requires a GCP project ID." >&2
        usage
        exit 2
      fi
      GCP_PROJECT_ID="$2"
      shift 2
      ;;
    --enable-timers)
      ENABLE_TIMERS=true
      shift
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

run_cmd() {
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] $*"
    return 0
  fi
  "$@"
}

assert_vault_outside_git() {
  python3 - "${REPO_ROOT}" "${FRESNEL_VAULT_PATH}" <<'PY'
import os
import sys

repo_root = os.path.realpath(sys.argv[1])
vault_path = os.path.realpath(sys.argv[2])

try:
    common = os.path.commonpath([repo_root, vault_path])
except ValueError:
    common = ""

if common == repo_root:
    sys.stderr.write(
        f"Error: FRESNEL_VAULT_PATH ({vault_path}) must be strictly outside "
        f"the wickie-agent Git checkout ({repo_root}) per ADR-0001.\n"
    )
    sys.exit(1)

if os.path.exists(os.path.join(vault_path, ".git")):
    sys.stderr.write(
        f"Error: FRESNEL_VAULT_PATH ({vault_path}) must not contain a .git "
        f"directory per ADR-0001.\n"
    )
    sys.exit(1)
PY
}

assert_single_sync_client() {
  # ADR-0001 single-client-per-device rule: never run obsidian-headless on the
  # same machine as Obsidian Desktop Sync.
  if command -v obsidian >/dev/null 2>&1 \
    || [[ -d "/Applications/Obsidian.app" ]] \
    || pgrep -x "[Oo]bsidian" >/dev/null 2>&1; then
    if [[ "${DRY_RUN}" == "true" ]]; then
      echo "[dry-run] warning: Obsidian Desktop detected on this host; live bootstrap would refuse to configure obsidian-headless alongside Obsidian Desktop Sync." >&2
      return 0
    fi
    echo "Error: Obsidian Desktop detected on this machine. Enforcing single-client-per-device rule; refusing to configure obsidian-headless alongside Obsidian Desktop Sync." >&2
    exit 1
  fi
}

resolve_gcp_project() {
  if [[ -n "${GCP_PROJECT_ID}" ]]; then
    return 0
  fi
  if [[ "${DRY_RUN}" == "true" ]]; then
    # shellcheck disable=SC2016
    GCP_PROJECT_ID='${GCP_PROJECT_ID}'
    return 0
  fi
  if command -v curl >/dev/null 2>&1; then
    GCP_PROJECT_ID="$(curl -fsS -H "Metadata-Flavor: Google" \
      "http://metadata.google.internal/computeMetadata/v1/project/project-id" 2>/dev/null || true)"
  fi
  if [[ -z "${GCP_PROJECT_ID}" ]] && command -v gcloud >/dev/null 2>&1; then
    GCP_PROJECT_ID="$(gcloud config get-value project 2>/dev/null || true)"
  fi
  if [[ -z "${GCP_PROJECT_ID}" ]]; then
    echo "Error: GCP_PROJECT_ID is not set and could not be discovered from GCE metadata or gcloud." >&2
    exit 1
  fi
}

fetch_secret_required() {
  local secret_name="$1"
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] gcloud secrets versions access latest --secret=\"${secret_name}\" --project=\"${GCP_PROJECT_ID}\"" >&2
    printf '%s' "dry-run-${secret_name}"
    return 0
  fi
  gcloud secrets versions access latest \
    --secret="${secret_name}" \
    --project="${GCP_PROJECT_ID}"
}

fetch_secret_optional() {
  local secret_name="$1"
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] (optional) gcloud secrets versions access latest --secret=\"${secret_name}\" --project=\"${GCP_PROJECT_ID}\"" >&2
    printf '%s' ""
    return 0
  fi
  gcloud secrets versions access latest \
    --secret="${secret_name}" \
    --project="${GCP_PROJECT_ID}" 2>/dev/null || true
}

fetch_runtime_secrets() {
  echo "==> Fetching runtime secrets from GCP Secret Manager (keyless VM Service Account ADC)"
  OBSIDIAN_EMAIL="$(fetch_secret_required "wickie-obsidian-email")"
  OBSIDIAN_PASSWORD="$(fetch_secret_required "wickie-obsidian-password")"
  OBSIDIAN_VAULT_PASSWORD="$(fetch_secret_required "wickie-obsidian-vault-password")"
  TAILSCALE_AUTH_KEY="$(fetch_secret_required "wickie-tailscale-auth-key")"
  EXA_API_KEY="$(fetch_secret_optional "wickie-exa-api-key")"

  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] secrets planned: wickie-obsidian-email, wickie-obsidian-password, wickie-obsidian-vault-password, wickie-tailscale-auth-key, wickie-exa-api-key (optional)"
  fi
}

install_system_packages() {
  echo "==> Ensuring Ubuntu 24.04 base packages, Node.js 22+, obsidian-headless, and defuddle"
  run_cmd sudo apt-get update -y
  run_cmd sudo apt-get install -y \
    ca-certificates \
    curl \
    git \
    gnupg \
    jq \
    python3 \
    python3-pip \
    python3-venv \
    python3-yaml \
    rsync

  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] ensure Node.js 22+ is installed"
    echo "[dry-run] sudo npm install -g obsidian-headless defuddle"
    return 0
  fi

  local node_major=0
  if command -v node >/dev/null 2>&1; then
    node_major="$(node -v | sed -E 's/^v([0-9]+).*/\1/')"
  fi
  if [[ "${node_major}" -lt 22 ]]; then
    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
    sudo apt-get install -y nodejs
  fi

  if ! command -v ob >/dev/null 2>&1; then
    sudo npm install -g obsidian-headless
  fi
  if ! command -v defuddle >/dev/null 2>&1; then
    sudo npm install -g defuddle
  fi
}

setup_wickie_user_and_dirs() {
  echo "==> Ensuring dedicated system user (${WICKIE_USER}) and non-Git vault directory"
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] id -u ${WICKIE_USER} || sudo useradd --system --create-home --home-dir /var/lib/wickie --shell /bin/bash ${WICKIE_USER}"
    echo "[dry-run] sudo install -d -o ${WICKIE_USER} -g ${WICKIE_USER} -m 0750 /var/lib/fresnel \"${FRESNEL_VAULT_PATH}\" \"${HERMES_HOME}\" /etc/wickie"
    return 0
  fi

  if ! id -u "${WICKIE_USER}" >/dev/null 2>&1; then
    sudo useradd --system --create-home --home-dir /var/lib/wickie --shell /bin/bash "${WICKIE_USER}"
  fi
  sudo install -d -o "${WICKIE_USER}" -g "${WICKIE_USER}" -m 0750 \
    /var/lib/fresnel \
    "${FRESNEL_VAULT_PATH}" \
    "${HERMES_HOME}" \
    /etc/wickie
}

configure_tailscale() {
  echo "==> Configuring Tailscale (zero public inbound ports)"
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] install tailscale if missing and run tailscale up --authkey=<from wickie-tailscale-auth-key> --ssh"
    return 0
  fi

  if ! command -v tailscale >/dev/null 2>&1; then
    curl -fsSL https://tailscale.com/install.sh | sudo sh
  fi

  if ! sudo tailscale status >/dev/null 2>&1; then
    sudo tailscale up --authkey="${TAILSCALE_AUTH_KEY}" --ssh
  fi
}

configure_obsidian_headless() {
  echo "==> Configuring obsidian-headless for ${FRESNEL_VAULT_NAME} with Private Zone hard-excluded"
  local handoff_env="/etc/wickie/obsidian-bootstrap.env"

  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] write mode 0600 Obsidian auth handoff ${handoff_env} (OBSIDIAN_EMAIL, OBSIDIAN_PASSWORD, OBSIDIAN_VAULT_PASSWORD from Secret Manager; never logged)"
    echo "[dry-run] sudo -u ${WICKIE_USER} ob login --email <from wickie-obsidian-email> --password <from wickie-obsidian-password> (falls back to interactive 2FA using ${handoff_env})"
    echo "[dry-run] sudo -u ${WICKIE_USER} ob sync-setup --vault \"${FRESNEL_VAULT_NAME}\" --path \"${FRESNEL_VAULT_PATH}\" --device-name \"wickie-gce-vm\" --password <from wickie-obsidian-vault-password>"
    echo "[dry-run] sudo -u ${WICKIE_USER} ob sync-config --path \"${FRESNEL_VAULT_PATH}\" --excluded-folders \"private\""
    return 0
  fi

  # Credentials come from Secret Manager at runtime; never persisted in Git or printed to logs.
  if ! sudo -u "${WICKIE_USER}" ob sync-status --path "${FRESNEL_VAULT_PATH}" >/dev/null 2>&1; then
    local tmp_handoff
    tmp_handoff="$(mktemp)"
    chmod 0600 "${tmp_handoff}"
    {
      printf 'OBSIDIAN_EMAIL=%q\n' "${OBSIDIAN_EMAIL}"
      printf 'OBSIDIAN_PASSWORD=%q\n' "${OBSIDIAN_PASSWORD}"
      printf 'OBSIDIAN_VAULT_PASSWORD=%q\n' "${OBSIDIAN_VAULT_PASSWORD}"
    } > "${tmp_handoff}"
    sudo install -o "${WICKIE_USER}" -g "${WICKIE_USER}" -m 0600 "${tmp_handoff}" "${handoff_env}"
    rm -f "${tmp_handoff}"

    local login_ok=false
    if [[ -n "${OBSIDIAN_EMAIL}" && -n "${OBSIDIAN_PASSWORD}" ]]; then
      if sudo -u "${WICKIE_USER}" env \
        OBSIDIAN_EMAIL="${OBSIDIAN_EMAIL}" \
        OBSIDIAN_PASSWORD="${OBSIDIAN_PASSWORD}" \
        ob login --email "${OBSIDIAN_EMAIL}" --password "${OBSIDIAN_PASSWORD}" >/dev/null 2>&1; then
        login_ok=true
      else
        echo "Note: non-interactive ob login did not complete (for example, 2FA is enabled)."
        echo "      Run 'sudo -u ${WICKIE_USER} bash -lc \"source ${handoff_env} && ob login\"' to complete 2FA, then remove ${handoff_env}."
      fi
    fi

    local setup_args=(
      --vault "${FRESNEL_VAULT_NAME}"
      --path "${FRESNEL_VAULT_PATH}"
      --device-name "wickie-gce-vm"
    )
    if [[ -n "${OBSIDIAN_VAULT_PASSWORD}" ]]; then
      setup_args+=(--password "${OBSIDIAN_VAULT_PASSWORD}")
    fi

    if [[ "${login_ok}" == "true" ]]; then
      sudo -u "${WICKIE_USER}" ob sync-setup "${setup_args[@]}"
      sudo rm -f "${handoff_env}"
    fi
  fi

  sudo -u "${WICKIE_USER}" ob sync-config \
    --path "${FRESNEL_VAULT_PATH}" \
    --excluded-folders "private"
}

install_hermes_and_wickie_profile() {
  echo "==> Installing Hermes Agent, wickie profile, wickie-guardrail plugin, and skills"
  local profile_dst="${HERMES_HOME}/profiles/${HERMES_PROFILE}"
  local plugin_dst="${profile_dst}/plugins/wickie-guardrail"
  local skills_dst="${profile_dst}/skills"
  local vendor_manifest="${REPO_ROOT}/hermes/vendor-skills.json"

  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] ensure hermes binary is installed idempotently via HERMES_INSTALL_CMD"
    echo "[dry-run] install wickie-agent Python package (Lint CLI + wickie-guardrail)"
    echo "[dry-run] install /usr/local/bin/wickie-trigger.sh from ${REPO_ROOT}/scripts/wickie-trigger.sh"
    echo "[dry-run] sync ${REPO_ROOT}/hermes/profile/ -> ${profile_dst}/ (preserving existing memories/ and config.yaml)"
    echo "[dry-run] install wickie-guardrail plugin -> ${plugin_dst}/"
    echo "[dry-run] install local Wickie skills from ${REPO_ROOT}/hermes/skills/ -> ${skills_dst}/"
    echo "[dry-run] install vendor obsidianmd/obsidian-skills from ${vendor_manifest} -> ${skills_dst}/"
    return 0
  fi

  if [[ ! -x "/var/lib/wickie/.local/bin/hermes" ]] && ! command -v hermes >/dev/null 2>&1; then
    sudo -u "${WICKIE_USER}" env HERMES_HOME="${HERMES_HOME}" bash -lc "${HERMES_INSTALL_CMD}"
  fi

  if [[ -x "/var/lib/wickie/.local/bin/hermes" ]]; then
    sudo ln -sf /var/lib/wickie/.local/bin/hermes /usr/local/bin/hermes
  fi

  sudo python3 -m pip install --break-system-packages --no-deps --editable "${REPO_ROOT}"
  sudo install -m 0755 "${REPO_ROOT}/scripts/wickie-trigger.sh" /usr/local/bin/wickie-trigger.sh

  sudo install -d -o "${WICKIE_USER}" -g "${WICKIE_USER}" -m 0750 \
    "${HERMES_HOME}/profiles" \
    "${profile_dst}" \
    "${profile_dst}/memories" \
    "${profile_dst}/checkpoints" \
    "${profile_dst}/checkpoints/store" \
    "${profile_dst}/plugins" \
    "${plugin_dst}" \
    "${skills_dst}"

  sudo rsync -a --chown="${WICKIE_USER}:${WICKIE_USER}" \
    --exclude="memories/" \
    --exclude="config.yaml" \
    "${REPO_ROOT}/hermes/profile/" "${profile_dst}/"

  if [[ ! -f "${profile_dst}/config.yaml" ]]; then
    sudo install -o "${WICKIE_USER}" -g "${WICKIE_USER}" -m 0600 \
      "${REPO_ROOT}/hermes/profile/config.yaml" \
      "${profile_dst}/config.yaml"
  fi

  if [[ ! -f "${profile_dst}/memories/MEMORY.md" ]]; then
    sudo install -o "${WICKIE_USER}" -g "${WICKIE_USER}" -m 0640 \
      "${REPO_ROOT}/hermes/profile/memories/MEMORY.md" \
      "${profile_dst}/memories/MEMORY.md"
  fi

  sudo rsync -a --chown="${WICKIE_USER}:${WICKIE_USER}" \
    "${REPO_ROOT}/src/wickie_agent/guardrail/" "${plugin_dst}/"

  sudo rsync -a --chown="${WICKIE_USER}:${WICKIE_USER}" \
    "${REPO_ROOT}/hermes/skills/" "${skills_dst}/"

  # Install pinned vendor obsidianmd/obsidian-skills declared in hermes/vendor-skills.json
  local vendor_tmp
  vendor_tmp="$(mktemp -d)"
  git clone --depth 1 --branch main https://github.com/obsidianmd/obsidian-skills "${vendor_tmp}/obsidian-skills"
  while IFS= read -r skill_name; do
    if [[ -d "${vendor_tmp}/obsidian-skills/skills/${skill_name}" ]]; then
      sudo rsync -a --chown="${WICKIE_USER}:${WICKIE_USER}" \
        "${vendor_tmp}/obsidian-skills/skills/${skill_name}/" \
        "${skills_dst}/${skill_name}/"
    fi
  done < <(python3 - "${vendor_manifest}" <<'PY'
import json
import sys

with open(sys.argv[1], "r", encoding="utf-8") as handle:
    manifest = json.load(handle)
for entry in manifest.get("vendor", []):
    for skill in entry.get("skills", []):
        print(skill)
PY
)
  rm -rf "${vendor_tmp}"
  sudo chown -R "${WICKIE_USER}:${WICKIE_USER}" "${HERMES_HOME}/profiles"
}

configure_herdr_integration() {
  echo "==> Installing Herdr if absent and wiring Herdr / Ovis PTY integration for Hermes"
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] ensure herdr binary is installed idempotently via HERDR_INSTALL_CMD"
    echo "[dry-run] herdr integration install hermes"
    return 0
  fi

  if [[ ! -x "/var/lib/wickie/.local/bin/herdr" ]] && ! command -v herdr >/dev/null 2>&1; then
    sudo -u "${WICKIE_USER}" bash -lc "${HERDR_INSTALL_CMD}"
  fi

  if [[ -x "/var/lib/wickie/.local/bin/herdr" ]]; then
    sudo ln -sf /var/lib/wickie/.local/bin/herdr /usr/local/bin/herdr
  fi

  sudo -u "${WICKIE_USER}" env \
    PATH="/var/lib/wickie/.local/bin:/usr/local/bin:${PATH}" \
    HERMES_HOME="${HERMES_HOME}" \
    FRESNEL_VAULT_PATH="${FRESNEL_VAULT_PATH}" \
    herdr integration install hermes
}

write_runtime_env_file() {
  echo "==> Writing /etc/wickie/wickie.env (keyless ADC, optional EXA_API_KEY)"
  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] write /etc/wickie/wickie.env (GCP_PROJECT_ID, VERTEX_PROJECT_ID, VERTEX_REGION, FRESNEL_VAULT_PATH, HERMES_HOME, optional EXA_API_KEY)"
    return 0
  fi

  local tmp_env
  tmp_env="$(mktemp)"
  {
    printf 'GCP_PROJECT_ID=%s\n' "${GCP_PROJECT_ID}"
    printf 'VERTEX_PROJECT_ID=%s\n' "${GCP_PROJECT_ID}"
    printf 'VERTEX_REGION=%s\n' "global"
    printf 'FRESNEL_VAULT_PATH=%s\n' "${FRESNEL_VAULT_PATH}"
    printf 'HERMES_HOME=%s\n' "${HERMES_HOME}"
    printf 'WICKIE_REPO_ROOT=%s\n' "${REPO_ROOT}"
    if [[ -n "${EXA_API_KEY}" ]]; then
      printf 'EXA_API_KEY=%s\n' "${EXA_API_KEY}"
    fi
  } > "${tmp_env}"

  sudo install -o "${WICKIE_USER}" -g "${WICKIE_USER}" -m 0600 "${tmp_env}" /etc/wickie/wickie.env
  rm -f "${tmp_env}"
}

install_systemd_units() {
  echo "==> Installing systemd units and timers (enabling always-on services only)"
  local unit_files=(
    fresnel-obsidian-sync.service
    wickie-dashboard.service
    wickie-enrich.service
    wickie-enrich.timer
    wickie-compile.service
    wickie-compile.timer
    wickie-lint.service
    wickie-lint.timer
  )

  for unit in "${unit_files[@]}"; do
    run_cmd sudo install -m 0644 "${REPO_ROOT}/systemd/${unit}" "/etc/systemd/system/${unit}"
  done

  run_cmd sudo systemctl daemon-reload
  run_cmd sudo systemctl enable --now fresnel-obsidian-sync.service
  run_cmd sudo systemctl enable --now wickie-dashboard.service

  echo "Note: unattended timers (wickie-enrich.timer, wickie-compile.timer, wickie-lint.timer) are installed but NOT enabled yet."
  echo "      Run '${REPO_ROOT}/scripts/bootstrap-vm.sh --enable-timers' after scripts/smoke-live.sh succeeds."
}

enable_unattended_timers() {
  echo "==> Verifying live smoke check before enabling unattended systemd timers"
  local smoke_script="${REPO_ROOT}/scripts/smoke-live.sh"

  if [[ "${DRY_RUN}" == "true" ]]; then
    echo "[dry-run] sudo -u ${WICKIE_USER} env FRESNEL_VAULT_PATH=\"${FRESNEL_VAULT_PATH}\" HERMES_HOME=\"${HERMES_HOME}\" \"${smoke_script}\""
  else
    if [[ ! -x "${smoke_script}" ]]; then
      echo "Error: smoke script not found or not executable at ${smoke_script}." >&2
      exit 1
    fi
    sudo -u "${WICKIE_USER}" env \
      FRESNEL_VAULT_PATH="${FRESNEL_VAULT_PATH}" \
      HERMES_HOME="${HERMES_HOME}" \
      "${smoke_script}"
  fi

  run_cmd sudo systemctl daemon-reload
  run_cmd sudo systemctl enable --now wickie-enrich.timer
  run_cmd sudo systemctl enable --now wickie-compile.timer
  run_cmd sudo systemctl enable --now wickie-lint.timer
  echo "Unattended Wickie systemd timers enabled."
}

main() {
  assert_vault_outside_git
  if [[ "${ENABLE_TIMERS}" == "true" ]]; then
    enable_unattended_timers
    return 0
  fi

  assert_single_sync_client
  resolve_gcp_project
  fetch_runtime_secrets
  install_system_packages
  setup_wickie_user_and_dirs
  configure_tailscale
  configure_obsidian_headless
  install_hermes_and_wickie_profile
  configure_herdr_integration
  write_runtime_env_file
  install_systemd_units
  echo "Wickie VM bootstrap complete."
}

main
