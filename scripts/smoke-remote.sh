#!/usr/bin/env bash
set -euo pipefail

VAULT_PATH="${FRESNEL_VAULT_PATH:-/tmp/fresnel-wiki}"
BASELINE_DIR="${WICKIE_BASELINE_GIT_DIR:-/tmp/wickie-baseline.git}"
NODE_DIR="${WICKIE_SMOKE_NODE_DIR:-${WICKIE_NODE_DIR:-${HOME}/.wickie-node}}"
VENV_DIR="${WICKIE_SMOKE_VENV_DIR:-${WICKIE_VENV_DIR:-${HOME}/.wickie-venv}}"
BIN_DIR="${WICKIE_BIN_DIR:-${HOME}/.local/bin}"
OB_BIN="${WICKIE_SMOKE_OB_BIN:-ob}"
DEFUDDLE_BIN="${WICKIE_SMOKE_DEFUDDLE_BIN:-defuddle}"
SYNC_CMD="${WICKIE_SMOKE_SYNC_CMD:-wickie-sync}"
DRY_RUN=false

if [[ -n "${WICKIE_SMOKE_PYTHON_BIN:-}" ]]; then
  PYTHON_BIN="${WICKIE_SMOKE_PYTHON_BIN}"
elif [[ -x "${VENV_DIR}/bin/python" ]]; then
  PYTHON_BIN="${VENV_DIR}/bin/python"
else
  PYTHON_BIN="python3"
fi

if [[ -d "${BIN_DIR}" ]]; then
  case ":${PATH}:" in
    *":${BIN_DIR}:"*) ;;
    *) export PATH="${PATH}:${BIN_DIR}" ;;
  esac
fi

usage() {
  cat >&2 <<'EOF'
Usage: smoke-remote.sh [--vault <path>] [--baseline-dir <path>] [--dry-run] [-h|--help]

One-command live verification for Wickie inside a Remote Antigravity container.
Never pushes mutations to live Fresnel and never prints secret values.

Checks:
  1. Toolchain binaries (ob, defuddle, wickie-sync) and better-sqlite3 native load.
  2. Presence (not values) of OBSIDIAN_AUTH_TOKEN and OBSIDIAN_VAULT_PASSWORD.
  3. wickie-sync pull, Private Zone (private/) absence, and zero .git inside vault.
  4. Historical mtime snapshot reporting and valid JSON from wickie-sync check.
  5. Isolated temporary scratch vault checks:
     - Case A: passing dry-run query gate.
     - Case B: fail-closed Protected Artifact rejection.
     - Case C: fail-closed Publish Boundary freeze in autonomous compile mode.
     - Case D: clean wickie-sync export-public bundle (schemaVersion 1, published
       included, opted-out excluded).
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
    --baseline-dir)
      if [[ $# -lt 2 ]]; then
        echo "Error: --baseline-dir requires a path argument." >&2
        usage
        exit 2
      fi
      BASELINE_DIR="$2"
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

log_step() {
  echo "[smoke-remote] $*"
}

fail_step() {
  echo "[smoke-remote][FAIL] $*" >&2
  exit 1
}

if [[ "${DRY_RUN}" == "true" ]]; then
  log_step "[dry-run] vault=${VAULT_PATH} baseline_dir=${BASELINE_DIR} node_dir=${NODE_DIR}"
  log_step "[dry-run] verify executables: ${OB_BIN}, ${DEFUDDLE_BIN}, ${SYNC_CMD}"
  log_step "[dry-run] verify better-sqlite3 native binding opens :memory: from ${NODE_DIR}/node_modules/better-sqlite3"
  log_step "[dry-run] verify OBSIDIAN_AUTH_TOKEN and OBSIDIAN_VAULT_PASSWORD are set (values never printed)"
  log_step "[dry-run] run ${SYNC_CMD} pull --path ${VAULT_PATH} --baseline-dir ${BASELINE_DIR} --ob-bin ${OB_BIN}"
  log_step "[dry-run] assert ${VAULT_PATH}/private and ${VAULT_PATH}/.git do not exist"
  log_step "[dry-run] inspect inbox/ mtimes and run ${SYNC_CMD} check enrich|compile|lint --format json"
  log_step "[dry-run] run isolated scratch-vault checks (query dry-run, blocked Protected Artifact, Publish Boundary freeze, clean export-public)"
  log_step "OK: dry-run complete."
  exit 0
fi

log_step "1/5 Checking toolchain and better-sqlite3"
command -v "${OB_BIN}" >/dev/null 2>&1 || fail_step "Missing ob binary: ${OB_BIN}"
command -v "${DEFUDDLE_BIN}" >/dev/null 2>&1 || fail_step "Missing defuddle binary: ${DEFUDDLE_BIN}"
command -v "${SYNC_CMD}" >/dev/null 2>&1 || fail_step "Missing wickie-sync binary: ${SYNC_CMD}"
node -e 'const Database = require(process.argv[1]); const db = new Database(":memory:"); db.close();' \
  "${NODE_DIR}/node_modules/better-sqlite3" >/dev/null 2>&1 \
  || fail_step "better-sqlite3 native binding failed to open :memory: from ${NODE_DIR}/node_modules/better-sqlite3"

log_step "2/5 Checking required credential env vars (presence only)"
if [[ -z "${OBSIDIAN_AUTH_TOKEN:-}" ]]; then
  fail_step "OBSIDIAN_AUTH_TOKEN is missing or empty."
fi
if [[ -z "${OBSIDIAN_VAULT_PASSWORD:-}" ]]; then
  fail_step "OBSIDIAN_VAULT_PASSWORD is missing or empty."
fi
log_step "Credentials present (values redacted)."

log_step "3/5 Pulling Fresnel and verifying isolation invariants"
"${SYNC_CMD}" pull \
  --path "${VAULT_PATH}" \
  --baseline-dir "${BASELINE_DIR}" \
  --ob-bin "${OB_BIN}" \
  >/dev/null

if [[ -e "${VAULT_PATH}/private" || -L "${VAULT_PATH}/private" ]]; then
  fail_step "Private Zone leaked onto disk at ${VAULT_PATH}/private"
fi
if [[ -e "${VAULT_PATH}/.git" || -L "${VAULT_PATH}/.git" ]]; then
  fail_step "Unexpected .git metadata found inside vault at ${VAULT_PATH}/.git"
fi
log_step "OK: private/ absent and no .git inside vault."

log_step "4/5 Inspecting Inbox mtimes and running wickie-sync check"
"${PYTHON_BIN}" - "${VAULT_PATH}" <<'PY'
import sys
import time
from pathlib import Path

inbox_dir = Path(sys.argv[1]) / "inbox"
if not inbox_dir.is_dir():
    print("[smoke-remote] inbox/ directory absent; skipping mtime listing.")
    sys.exit(0)

now = time.time()
files = sorted(p for p in inbox_dir.rglob("*") if p.is_file() and not p.name.startswith("."))
print(f"[smoke-remote] inbox_file_count={len(files)}")
for path in files[:10]:
    age_s = max(0, int(now - path.stat().st_mtime))
    print(f"[smoke-remote] inbox_mtime_age_s={age_s} file={path.relative_to(inbox_dir.parent).as_posix()}")
PY

for wf in enrich compile lint; do
  check_out="$("${SYNC_CMD}" check "${wf}" --path "${VAULT_PATH}" --format json)"
  "${PYTHON_BIN}" -c 'import json, sys; data = json.loads(sys.argv[1]); assert "should_run" in data' "${check_out}" \
    || fail_step "wickie-sync check ${wf} did not return valid JSON with should_run."
done
log_step "OK: wickie-sync check enrich/compile/lint returned valid JSON."

log_step "5/5 Running isolated scratch-vault pre-push gate and Publish Boundary checks (zero live mutations)"
SCRATCH_ROOT="$(mktemp -d)"
trap 'rm -rf "${SCRATCH_ROOT}"' EXIT
SCRATCH_VAULT="${SCRATCH_ROOT}/vault"
SCRATCH_BASE="${SCRATCH_ROOT}/baseline.git"
SCRATCH_OUT="${SCRATCH_ROOT}/public-out"
mkdir -p "${SCRATCH_VAULT}/inbox" "${SCRATCH_VAULT}/sources" "${SCRATCH_VAULT}/wiki"
cat <<'EOF' > "${SCRATCH_VAULT}/tags.md"
# Tag Registry

- `ops`: Operations
EOF
printf '# Changelog\n' > "${SCRATCH_VAULT}/log.md"
printf -- '- [ ] Keep intact\n' > "${SCRATCH_VAULT}/todo.md"
printf '# Index\n\n- [[index]]\n' > "${SCRATCH_VAULT}/wiki/index.md"
printf '# Memory\n\nSeed.\n' > "${SCRATCH_VAULT}/wiki/_wickie-memory.md"
cat <<'EOF' > "${SCRATCH_VAULT}/wiki/opted-out.md"
---
tags:
  - ops
publish: false
---

# Opted Out

Draft kept outside the public feed.
EOF
cat <<'EOF' > "${SCRATCH_VAULT}/wiki/public-note.md"
---
tags:
  - ops
---

# Public Note

Smoke-tested public Field Note.
EOF

"${PYTHON_BIN}" - "${SCRATCH_VAULT}" "${SCRATCH_BASE}" <<'PY'
import sys
from pathlib import Path
from wickie_agent.sync.gate import collect_wiki_lint_signatures
from wickie_agent.sync.snapshot import BaselineSnapshot

vault = Path(sys.argv[1])
base = Path(sys.argv[2])
snap = BaselineSnapshot(vault, base)
snap.record_baseline(baseline_wiki_lint=collect_wiki_lint_signatures(vault))
PY

# Case A: valid new Inbox spark passes dry-run query gate
printf 'Smoke spark.\n' > "${SCRATCH_VAULT}/inbox/smoke-spark.md"
"${SYNC_CMD}" push \
  --mode query \
  --dry-run \
  --path "${SCRATCH_VAULT}" \
  --baseline-dir "${SCRATCH_BASE}" \
  --ob-bin "${OB_BIN}" \
  >/dev/null || fail_step "Scratch valid query dry-run gate unexpectedly failed."
rm -f "${SCRATCH_VAULT}/inbox/smoke-spark.md"

# Case B: Protected Artifact mutation must be rejected fail-closed
cp "${SCRATCH_VAULT}/todo.md" "${SCRATCH_ROOT}/todo.md.orig"
printf 'tampered\n' >> "${SCRATCH_VAULT}/todo.md"
if "${SYNC_CMD}" push \
  --mode query \
  --dry-run \
  --path "${SCRATCH_VAULT}" \
  --baseline-dir "${SCRATCH_BASE}" \
  --ob-bin "${OB_BIN}" \
  >/dev/null 2>&1; then
  fail_step "Scratch gate unexpectedly allowed Protected Artifact mutation."
fi
cp "${SCRATCH_ROOT}/todo.md.orig" "${SCRATCH_VAULT}/todo.md"
log_step "OK: Protected Artifact mutation blocked fail-closed."

# Case C: Publish Boundary freeze blocks autonomous compile from flipping publish: false to true
cp "${SCRATCH_VAULT}/wiki/opted-out.md" "${SCRATCH_ROOT}/opted-out.md.orig"
cat <<'EOF' > "${SCRATCH_VAULT}/wiki/opted-out.md"
---
tags:
  - ops
publish: true
---

# Opted Out

Draft kept outside the public feed.
EOF
if case_c_err="$("${SYNC_CMD}" push \
  --mode compile \
  --dry-run \
  --path "${SCRATCH_VAULT}" \
  --baseline-dir "${SCRATCH_BASE}" \
  --ob-bin "${OB_BIN}" 2>&1)"; then
  fail_step "Scratch gate unexpectedly allowed Publish Boundary freeze bypass in compile mode."
fi
if [[ "${case_c_err}" != *"publish_state_frozen"* ]]; then
  fail_step "Scratch compile publish flip failed without publish_state_frozen: ${case_c_err}"
fi
cp "${SCRATCH_ROOT}/opted-out.md.orig" "${SCRATCH_VAULT}/wiki/opted-out.md"
log_step "OK: Publish Boundary freeze blocked publish flip in compile mode."

# Case D: clean export-public emits schemaVersion 1 including public-note and excluding opted-out
export_out="$("${SYNC_CMD}" export-public \
  --path "${SCRATCH_VAULT}" \
  --out "${SCRATCH_OUT}" \
  --format json)" || fail_step "Scratch wickie-sync export-public failed."
"${PYTHON_BIN}" - "${SCRATCH_OUT}/manifest.json" "${export_out}" <<'PY' \
  || fail_step "Scratch export-public manifest failed verification."
import json
import sys
from pathlib import Path

manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
payload = json.loads(sys.argv[2])
assert payload.get("status") == "ok"
assert manifest.get("schemaVersion") == 1
slugs = {note["slug"] for note in manifest.get("notes", [])}
assert "public-note" in slugs, f"Expected public-note in {slugs}"
assert "opted-out" not in slugs, f"Unexpected opted-out in {slugs}"
PY
log_step "OK: export-public produced clean manifest (schemaVersion=1, public-note included, opted-out excluded)."

log_step "ALL REMOTE SMOKE CHECKS PASSED."
