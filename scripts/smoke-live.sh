#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${WICKIE_REPO_ROOT:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
ROUTING_FILE="${WICKIE_ROUTING_FILE:-${REPO_ROOT}/hermes/profile/routing.yaml}"
HERMES_HOME="${HERMES_HOME:-/var/lib/wickie/.hermes}"
HERMES_PROFILE="${HERMES_PROFILE:-wickie}"
VAULT_PATH="${FRESNEL_VAULT_PATH:-/var/lib/fresnel/fresnel-wiki}"
SETTLE_SECONDS="${FRESNEL_SETTLE_SECONDS:-300}"
SKIP_VERTEX="${WICKIE_SMOKE_SKIP_VERTEX:-0}"
KEEP_ARTIFACTS="false"

usage() {
  cat >&2 <<'EOF'
Usage: smoke-live.sh [--vault <path>] [--keep-artifacts] [--skip-vertex]

Live Vertex AI and Fresnel end-to-end smoke verification harness for the GCE VM.

Checks:
  1. Keyless VM Service Account ADC authentication against Vertex AI's global
     OpenAI-compatible endpoint for both gemini-4-hydrogen and gemini-4-neon
     through Hermes's Vertex OpenAI-compatible provider.
  2. Private Zone (private/) absence on VM disk and obsidian-headless exclusion
     via ob sync-config.
  3. End-to-end Inbox -> Sources -> Wikispace cycle verifying verbatim human
     body prose in Sources, compiled Wiki Page creation/update, Changelog append,
     and deterministic Lint CLI passing cleanly.

Options:
  --vault <path>    Override FRESNEL_VAULT_PATH (default: /var/lib/fresnel/fresnel-wiki)
  --keep-artifacts  Keep temporary smoke artifacts instead of cleaning them up
  --skip-vertex     Skip Step 1 Vertex AI authentication and model probe
  -h, --help        Show this help text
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
      VAULT_PATH="$2"
      shift 2
      ;;
    --keep-artifacts)
      KEEP_ARTIFACTS="true"
      shift
      ;;
    --skip-vertex)
      SKIP_VERTEX="1"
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

echo "Smoke harness initialized for vault=${VAULT_PATH} profile=${HERMES_PROFILE} keep_artifacts=${KEEP_ARTIFACTS} skip_vertex=${SKIP_VERTEX}"

log_step() {
  echo "[smoke] $*"
}

fail_smoke() {
  echo "[smoke][FAIL] $*" >&2
  exit 1
}

read_routing_metadata() {
  if [[ ! -f "${ROUTING_FILE}" ]]; then
    fail_smoke "Routing manifest not found at ${ROUTING_FILE}"
  fi

  python3 - "${ROUTING_FILE}" <<'PY'
import sys
import yaml

routing_path = sys.argv[1]
with open(routing_path, "r", encoding="utf-8") as handle:
    data = yaml.safe_load(handle) or {}

routes = data.get("routes", {})
enrich_model = routes.get("enrichment", {}).get("model", "")
compile_model = routes.get("compilation", {}).get("model", "")
endpoint = data.get("endpoint", "")
region = data.get("region", "")

if not enrich_model or not compile_model or not endpoint:
    sys.stderr.write(f"Incomplete routing metadata in {routing_path}\n")
    sys.exit(1)

print(enrich_model)
print(compile_model)
print(region)
print(endpoint)
PY
}

resolve_gcp_project_id() {
  if [[ -n "${GCP_PROJECT_ID:-}" ]]; then
    echo "${GCP_PROJECT_ID}"
    return 0
  fi

  local metadata_project=""
  if command -v curl >/dev/null 2>&1; then
    metadata_project="$(
      curl -fsS --max-time 3 -H "Metadata-Flavor: Google" \
        "http://metadata.google.internal/computeMetadata/v1/project/project-id" \
        2>/dev/null || true
    )"
  fi
  if [[ -n "${metadata_project}" ]]; then
    echo "${metadata_project}"
    return 0
  fi

  local gcloud_project=""
  if command -v gcloud >/dev/null 2>&1; then
    gcloud_project="$(gcloud config get-value project 2>/dev/null || true)"
  fi
  if [[ -n "${gcloud_project}" && "${gcloud_project}" != "(unset)" ]]; then
    echo "${gcloud_project}"
    return 0
  fi

  return 1
}

verify_keyless_adc_token() {
  local token=""
  if command -v curl >/dev/null 2>&1; then
    token="$(
      curl -fsS --max-time 5 -H "Metadata-Flavor: Google" \
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token" \
        2>/dev/null || true
    )"
  fi
  if [[ -n "${token}" ]]; then
    return 0
  fi

  if command -v gcloud >/dev/null 2>&1; then
    if gcloud auth application-default print-access-token >/dev/null 2>&1; then
      return 0
    fi
  fi

  return 1
}

run_vertex_smoke_check() {
  if [[ "${SKIP_VERTEX}" == "1" || "${SKIP_VERTEX}" == "true" ]]; then
    log_step "Step 1: Skipping Vertex AI model probe (WICKIE_SMOKE_SKIP_VERTEX=${SKIP_VERTEX})."
    return 0
  fi

  if [[ -n "${VERTEX_CREDENTIALS_PATH:-}" ]]; then
    fail_smoke "VERTEX_CREDENTIALS_PATH is set (${VERTEX_CREDENTIALS_PATH}); Wickie requires keyless VM Service Account ADC with no static JSON key."
  fi

  local routing_lines=()
  mapfile -t routing_lines < <(read_routing_metadata)
  local enrich_model="${routing_lines[0]}"
  local compile_model="${routing_lines[1]}"
  local vertex_region="${routing_lines[2]}"
  local endpoint_template="${routing_lines[3]}"

  local project_id=""
  if ! project_id="$(resolve_gcp_project_id)"; then
    fail_smoke "Unable to resolve GCP_PROJECT_ID from env, GCE metadata server, or gcloud config."
  fi

  export PATH="/var/lib/wickie/.local/bin:/usr/local/bin:${PATH}"
  export GCP_PROJECT_ID="${project_id}"
  export VERTEX_PROJECT_ID="${project_id}"
  export VERTEX_REGION="${vertex_region}"
  export HERMES_HOME

  local endpoint="${endpoint_template//\$\{GCP_PROJECT_ID\}/${project_id}}"
  log_step "Step 1: Probing Vertex AI (${vertex_region}) keyless ADC at ${endpoint} for ${enrich_model} and ${compile_model}."

  if [[ -z "${WICKIE_SMOKE_VERTEX_PROBE_CMD:-}" ]]; then
    if ! verify_keyless_adc_token; then
      fail_smoke "Keyless VM Service Account ADC token lookup failed for project=${project_id} endpoint=${endpoint}."
    fi
    if ! command -v hermes >/dev/null 2>&1; then
      fail_smoke "hermes CLI is not installed on PATH (cannot probe Vertex OpenAI-compatible provider at ${endpoint})."
    fi
  fi

  local model=""
  for model in "${enrich_model}" "${compile_model}"; do
    local probe_output=""
    local probe_status=0

    if [[ -n "${WICKIE_SMOKE_VERTEX_PROBE_CMD:-}" ]]; then
      set +e
      probe_output="$("${WICKIE_SMOKE_VERTEX_PROBE_CMD}" "${model}" "${endpoint}" "${HERMES_PROFILE}" 2>&1)"
      probe_status=$?
      set -e
    else
      set +e
      probe_output="$(
        hermes -p "${HERMES_PROFILE}" chat \
          -q "Reply with the single word OK." \
          --oneshot \
          --model "${model}" \
          --provider vertex 2>&1
      )"
      probe_status=$?
      set -e
    fi

    if [[ ${probe_status} -ne 0 ]]; then
      fail_smoke "Vertex AI probe failed: model=${model} endpoint=${endpoint} exit=${probe_status} output=${probe_output}"
    fi

    log_step "Vertex AI probe OK: model=${model} endpoint=${endpoint}"
  done
}

verify_private_zone_exclusion() {
  if [[ ! -d "${VAULT_PATH}" ]]; then
    fail_smoke "Fresnel vault directory does not exist at ${VAULT_PATH}"
  fi

  local private_zone_path="${VAULT_PATH}/private"
  if [[ -e "${private_zone_path}" || -L "${private_zone_path}" ]]; then
    fail_smoke "Private Zone leaked onto VM disk at ${private_zone_path}; private/ must never sync to Google Cloud."
  fi

  local ob_cmd="${WICKIE_SMOKE_OB_CMD:-ob}"
  if ! command -v "${ob_cmd}" >/dev/null 2>&1; then
    fail_smoke "Obsidian Headless CLI '${ob_cmd}' is not installed or not executable."
  fi

  log_step "Step 2: Verifying Private Zone exclusion via ${ob_cmd} sync-config --path ${VAULT_PATH}."
  local ob_output=""
  local ob_status=0
  set +e
  ob_output="$("${ob_cmd}" sync-config --path "${VAULT_PATH}" 2>&1)"
  ob_status=$?
  set -e

  if [[ ${ob_status} -ne 0 ]]; then
    fail_smoke "ob sync-config failed (exit=${ob_status}): ${ob_output}"
  fi

  if ! python3 - "${ob_output}" <<'PY'
import json
import re
import sys

raw = sys.argv[1]


def normalize_folder(token: str) -> str:
    return token.strip().strip("\"'").strip("/")


def has_private_in_json(text: str) -> bool:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return False

    if not isinstance(parsed, dict):
        return False

    for key in ("excludedFolders", "excluded_folders", "excluded-folders"):
        value = parsed.get(key)
        if isinstance(value, list):
            if any(
                isinstance(item, str) and normalize_folder(item) == "private"
                for item in value
            ):
                return True
        elif isinstance(value, str):
            tokens = [normalize_folder(part) for part in re.split(r"[,;\s]+", value)]
            if "private" in tokens:
                return True
    return False


def has_private_in_text(text: str) -> bool:
    for line in text.splitlines():
        lowered = line.lower()
        if "excluded" not in lowered or "folder" not in lowered:
            continue
        if ":" in line:
            _, rhs = line.split(":", 1)
        elif "=" in line:
            _, rhs = line.split("=", 1)
        else:
            rhs = line
        tokens = [
            normalize_folder(part)
            for part in re.split(r"[,;\s\[\]]+", rhs)
            if part.strip()
        ]
        if "private" in tokens:
            return True
    return False


if has_private_in_json(raw) or has_private_in_text(raw):
    sys.exit(0)
sys.exit(1)
PY
  then
    fail_smoke "ob sync-config --path ${VAULT_PATH} does not exclude 'private' (output: ${ob_output})"
  fi

  log_step "Private Zone check OK: private/ absent on disk and excluded in ob sync-config."
}

SMOKE_STATE_DIR=""
SMOKE_INBOX_PATH=""
SMOKE_SOURCE_PATH=""

cleanup_smoke_artifacts() {
  local exit_code=$?

  if [[ "${KEEP_ARTIFACTS}" != "true" && -n "${SMOKE_STATE_DIR}" && -d "${SMOKE_STATE_DIR}" ]]; then
    if [[ -n "${SMOKE_INBOX_PATH}" && -f "${SMOKE_INBOX_PATH}" ]]; then
      rm -f "${SMOKE_INBOX_PATH}"
    fi
    if [[ -n "${SMOKE_SOURCE_PATH}" && -f "${SMOKE_SOURCE_PATH}" ]]; then
      rm -f "${SMOKE_SOURCE_PATH}"
    fi
    if [[ -f "${SMOKE_STATE_DIR}/wiki.before.json" && -d "${VAULT_PATH}/wiki" ]]; then
      python3 - "${VAULT_PATH}/wiki" "${SMOKE_STATE_DIR}/wiki.before.json" <<'PY' || true
import json
import sys
from pathlib import Path

wiki_dir = Path(sys.argv[1])
before_path = Path(sys.argv[2])
before_map = json.loads(before_path.read_text(encoding="utf-8"))

for candidate in sorted(wiki_dir.rglob("*.md")):
    rel = candidate.relative_to(wiki_dir).as_posix()
    if rel not in before_map and candidate.is_file():
        candidate.unlink()
PY
    fi
    if [[ -f "${SMOKE_STATE_DIR}/log.before" ]]; then
      cp "${SMOKE_STATE_DIR}/log.before" "${VAULT_PATH}/log.md" || true
    fi
  fi

  if [[ -n "${SMOKE_STATE_DIR}" && -d "${SMOKE_STATE_DIR}" ]]; then
    rm -rf "${SMOKE_STATE_DIR}"
  fi

  return "${exit_code}"
}

trap cleanup_smoke_artifacts EXIT

run_fresnel_cycle_smoke_check() {
  local inbox_dir="${VAULT_PATH}/inbox"
  local sources_dir="${VAULT_PATH}/sources"
  local wiki_dir="${VAULT_PATH}/wiki"
  local log_file="${VAULT_PATH}/log.md"

  if [[ ! -d "${inbox_dir}" || ! -d "${sources_dir}" || ! -d "${wiki_dir}" || ! -f "${log_file}" ]]; then
    fail_smoke "Fresnel vault at ${VAULT_PATH} is missing required lifecycle skeleton (inbox/, sources/, wiki/, log.md)."
  fi

  local trigger_cmd="${WICKIE_SMOKE_TRIGGER_CMD:-${REPO_ROOT}/scripts/wickie-trigger.sh}"
  if [[ ! -x "${trigger_cmd}" ]]; then
    fail_smoke "Trigger command is not executable at ${trigger_cmd}"
  fi

  SMOKE_STATE_DIR="$(mktemp -d)"
  cp "${log_file}" "${SMOKE_STATE_DIR}/log.before"

  python3 - "${wiki_dir}" "${SMOKE_STATE_DIR}/wiki.before.json" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

wiki_dir = Path(sys.argv[1])
out_path = Path(sys.argv[2])
snapshot = {
    path.relative_to(wiki_dir).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
    for path in sorted(wiki_dir.rglob("*.md"))
    if path.is_file()
}
out_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
PY

  local smoke_id
  smoke_id="smoke-$(date -u +%Y%m%dT%H%M%SZ)-$$"
  local smoke_filename="${smoke_id}.md"
  SMOKE_INBOX_PATH="${inbox_dir}/${smoke_filename}"
  SMOKE_SOURCE_PATH="${sources_dir}/${smoke_filename}"

  cat > "${SMOKE_STATE_DIR}/original_prose.md" <<EOF
# Smoke Capture ${smoke_id}

Fresnel smoke verification prose for ${smoke_id}.
Original human observations must remain byte-for-byte intact after Enrichment.
EOF

  cp "${SMOKE_STATE_DIR}/original_prose.md" "${SMOKE_INBOX_PATH}"

  python3 - "${SMOKE_INBOX_PATH}" "${SETTLE_SECONDS}" <<'PY'
import os
import sys
import time

note_path = sys.argv[1]
settle_seconds = int(sys.argv[2])
backdated = time.time() - (settle_seconds + 120)
os.utime(note_path, (backdated, backdated))
PY

  log_step "Step 3: Dropped backdated smoke note ${smoke_filename} into inbox/ (> ${SETTLE_SECONDS}s old)."

  local enrich_output=""
  local enrich_status=0
  set +e
  enrich_output="$("${trigger_cmd}" enrich --vault "${VAULT_PATH}" 2>&1)"
  enrich_status=$?
  set -e
  if [[ ${enrich_status} -ne 0 ]]; then
    fail_smoke "Enrichment trigger failed (exit=${enrich_status}): ${enrich_output}"
  fi

  local compile_output=""
  local compile_status=0
  set +e
  compile_output="$("${trigger_cmd}" compile --vault "${VAULT_PATH}" 2>&1)"
  compile_status=$?
  set -e
  if [[ ${compile_status} -ne 0 ]]; then
    fail_smoke "Compilation trigger failed (exit=${compile_status}): ${compile_output}"
  fi

  if [[ -e "${SMOKE_INBOX_PATH}" ]]; then
    fail_smoke "Smoke note was not moved out of inbox/: ${SMOKE_INBOX_PATH} still exists."
  fi

  if [[ ! -f "${SMOKE_SOURCE_PATH}" ]]; then
    fail_smoke "Enriched smoke Source not found in sources/: ${SMOKE_SOURCE_PATH}"
  fi

  if ! python3 - "${SMOKE_STATE_DIR}/original_prose.md" "${SMOKE_SOURCE_PATH}" <<'PY'
import re
import sys
from pathlib import Path
import yaml

original_text = Path(sys.argv[1]).read_text(encoding="utf-8").replace("\r\n", "\n")
source_text = Path(sys.argv[2]).read_text(encoding="utf-8").replace("\r\n", "\n")

if source_text.startswith("---\n"):
    closing = re.search(r"(?m)^---[ \t]*$", source_text[4:])
    if closing is None:
        sys.stderr.write("Unterminated YAML frontmatter in enriched Source.\n")
        sys.exit(1)
    raw_yaml = source_text[4 : 4 + closing.start()]
    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        sys.stderr.write(f"Malformed YAML frontmatter in enriched Source: {exc}\n")
        sys.exit(1)
    if parsed is not None and not isinstance(parsed, dict):
        sys.stderr.write("YAML frontmatter must be a mapping.\n")
        sys.exit(1)
    body = source_text[4 + closing.end() :]
    if body.startswith("\n"):
        body = body[1:]
else:
    body = source_text

related_matches = list(re.finditer(r"(?m)^## Related[ \t]*$", body))
if related_matches:
    source_prose = body[: related_matches[-1].start()].strip("\n")
else:
    source_prose = body.strip("\n")

expected_prose = original_text.strip("\n")
if source_prose.encode("utf-8") != expected_prose.encode("utf-8"):
    sys.stderr.write(
        "Original human body prose in sources/ was mutated during Enrichment.\n"
    )
    sys.exit(1)
PY
  then
    fail_smoke "Verbatim prose preservation check failed for ${SMOKE_SOURCE_PATH}."
  fi
  log_step "Enrichment check OK: original human body prose preserved byte-for-byte in ${SMOKE_SOURCE_PATH}."

  if ! python3 - "${wiki_dir}" "${SMOKE_STATE_DIR}/wiki.before.json" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

wiki_dir = Path(sys.argv[1])
before_map = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
after_map = {
    path.relative_to(wiki_dir).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
    for path in sorted(wiki_dir.rglob("*.md"))
    if path.is_file()
}

created = [rel for rel in after_map if rel not in before_map]
updated = [
    rel for rel, digest in after_map.items()
    if rel in before_map and before_map[rel] != digest
]

if not created and not updated:
    sys.stderr.write("No Wiki Page was created or updated in wiki/ during Compilation.\n")
    sys.exit(1)

print(f"created={len(created)} updated={len(updated)}")
PY
  then
    fail_smoke "Compilation check failed: no Wiki Page in ${wiki_dir} was created or updated."
  fi
  log_step "Compilation check OK: Wiki Page created or updated in ${wiki_dir}."

  if ! python3 - "${SMOKE_STATE_DIR}/log.before" "${log_file}" <<'PY'
import sys
from pathlib import Path

before_bytes = Path(sys.argv[1]).read_bytes()
after_bytes = Path(sys.argv[2]).read_bytes()

if not after_bytes.startswith(before_bytes):
    sys.stderr.write("Changelog log.md was not strictly append-only (existing prefix changed).\n")
    sys.exit(1)
if len(after_bytes) <= len(before_bytes):
    sys.stderr.write("Changelog log.md was not appended during Enrichment/Compilation.\n")
    sys.exit(1)
PY
  then
    fail_smoke "Changelog check failed: ${log_file} was not appended."
  fi
  log_step "Changelog check OK: ${log_file} appended cleanly."

  local lint_output=""
  local lint_status=0
  set +e
  lint_output="$(
    PYTHONPATH="${REPO_ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}" \
      python3 -m wickie_agent.lint "${VAULT_PATH}" --format json 2>&1
  )"
  lint_status=$?
  set -e
  if [[ ${lint_status} -ne 0 ]]; then
    fail_smoke "Deterministic Lint CLI failed (exit=${lint_status}): ${lint_output}"
  fi
  log_step "Deterministic Lint CLI check OK (exit=0)."
}

run_vertex_smoke_check
verify_private_zone_exclusion
run_fresnel_cycle_smoke_check
log_step "ALL SMOKE CHECKS PASSED."
