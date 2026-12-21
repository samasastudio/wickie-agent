#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV_DIR="${WICKIE_VENV_DIR:-${HOME}/.wickie-venv}"
NODE_DIR="${WICKIE_NODE_DIR:-${HOME}/.wickie-node}"
BIN_DIR="${WICKIE_BIN_DIR:-${HOME}/.local/bin}"
DRY_RUN=false

usage() {
  cat >&2 <<'EOF'
Usage: install-remote-env.sh [--dry-run] [-h|--help]

Idempotent toolchain installer for Wickie inside an ephemeral Remote Antigravity container.

Installs:
  1. Python virtualenv at WICKIE_VENV_DIR (default: $HOME/.wickie-venv) with wickie-agent.
  2. obsidian-headless and defuddle at WICKIE_NODE_DIR (default: $HOME/.wickie-node),
     approving/rebuilding better-sqlite3 when blocked by npm 12 allowScripts.
  3. Symlinks for wickie-sync, wickie-lint, wickie-hook, ob, and defuddle in
     WICKIE_BIN_DIR (default: $HOME/.local/bin).
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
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

check_better_sqlite3() {
  node -e 'require(process.argv[1])' "${NODE_DIR}/node_modules/better-sqlite3" >/dev/null 2>&1
}

echo "==> 1/4 Python virtualenv and wickie-agent (${VENV_DIR})"
if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
  run_cmd python3 -m venv "${VENV_DIR}"
fi
run_cmd "${VENV_DIR}/bin/pip" install --quiet -e "${REPO_ROOT}"

echo "==> 2/4 Node tools: obsidian-headless and defuddle (${NODE_DIR})"
run_cmd mkdir -p "${NODE_DIR}"
run_cmd npm --prefix "${NODE_DIR}" install --no-save obsidian-headless defuddle

echo "==> 3/4 Verify better-sqlite3 native binding (npm 12 allowScripts safe)"
if [[ "${DRY_RUN}" == "true" ]]; then
  echo "[dry-run] node -e 'require(process.argv[1])' ${NODE_DIR}/node_modules/better-sqlite3"
  echo "[dry-run] (if blocked) npm --prefix ${NODE_DIR} install-scripts approve better-sqlite3 && npm --prefix ${NODE_DIR} rebuild better-sqlite3"
  echo "[dry-run] (fallback) prebuild-install || node-gyp rebuild --release inside ${NODE_DIR}/node_modules/better-sqlite3"
elif ! check_better_sqlite3; then
  echo "INFO: better-sqlite3 failed to load; attempting npm 12 script approval and rebuild."
  npm --prefix "${NODE_DIR}" install-scripts approve better-sqlite3 || true
  npm --prefix "${NODE_DIR}" rebuild better-sqlite3 || true

  if ! check_better_sqlite3; then
    echo "INFO: Attempting direct prebuild-install/node-gyp rebuild for better-sqlite3."
    sqlite_dir="${NODE_DIR}/node_modules/better-sqlite3"
    prebuild_bin="${NODE_DIR}/node_modules/.bin/prebuild-install"
    gyp_bin="${NODE_DIR}/node_modules/.bin/node-gyp"
    if [[ -d "${sqlite_dir}" ]]; then
      (
        cd "${sqlite_dir}"
        if [[ -x "${prebuild_bin}" ]]; then
          "${prebuild_bin}" || {
            if [[ -x "${gyp_bin}" ]]; then
              "${gyp_bin}" rebuild --release
            else
              false
            fi
          }
        elif [[ -x "${gyp_bin}" ]]; then
          "${gyp_bin}" rebuild --release
        else
          false
        fi
      ) || true
    fi
  fi

  if ! check_better_sqlite3; then
    echo "ERROR: better-sqlite3 native module could not be loaded from ${NODE_DIR}/node_modules/better-sqlite3." >&2
    exit 1
  fi
fi

echo "==> 4/4 Link CLIs into ${BIN_DIR} and smoke-check executables"
run_cmd mkdir -p "${BIN_DIR}"
for tool in wickie-sync wickie-lint wickie-hook; do
  run_cmd ln -sf "${VENV_DIR}/bin/${tool}" "${BIN_DIR}/${tool}"
done
for tool in ob defuddle; do
  run_cmd ln -sf "${NODE_DIR}/node_modules/.bin/${tool}" "${BIN_DIR}/${tool}"
done

if [[ "${DRY_RUN}" == "true" ]]; then
  echo "[dry-run] verify --help/--version for wickie-sync, wickie-lint, wickie-hook, ob, defuddle"
  echo "OK: dry-run complete."
  exit 0
fi

"${BIN_DIR}/wickie-sync" --help >/dev/null
"${BIN_DIR}/wickie-lint" --help >/dev/null
test -x "${BIN_DIR}/wickie-hook"
"${BIN_DIR}/ob" --version >/dev/null
"${BIN_DIR}/defuddle" --help >/dev/null
echo "OK: Remote Wickie environment installed into ${BIN_DIR}."
