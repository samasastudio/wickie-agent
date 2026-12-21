# Tasks: Wickie on Remote Antigravity (V2)

Plan reference: [plan.md](./plan.md) | Spec reference: [SPEC.md](../SPEC.md)

## Task 1: Extend `vault_contract.py` with Remote sync constants and shared Enrichment validator

**Description:** Add canonical Remote Antigravity sync constants (memory file path `wiki/_wickie-memory.md`, 2,200-char memory ceiling, `ob` excluded folders/file types/configs, default remote vault path, and `wickie-remote-agy` device name) to `src/wickie_agent/vault_contract.py`, and factor `validate_non_destructive_enrichment()` into `vault_contract.py` so `guardrail/policy.py` and `sync/gate.py` share one implementation without duplication.

**Acceptance criteria:**
- [x] `vault_contract.py` defines canonical constants for bounded memory (`wiki/_wickie-memory.md`, `2200`), Remote vault defaults, and `ob` sync filter settings.
- [x] `validate_non_destructive_enrichment()` lives in `vault_contract.py` and `guardrail/policy.py` delegates to it with identical error messages and behavior.
- [x] Existing guardrail and lint unit tests pass unchanged.

**Verification:**
- [x] Tests pass: `PYTHONPATH=src python3 -m unittest tests/test_guardrail_plugin.py tests/test_lint_cli.py -v`
- [x] Repo checks pass: `./scripts/check.sh`

**Dependencies:** None

**Files likely touched:**
- `src/wickie_agent/vault_contract.py`
- `src/wickie_agent/guardrail/policy.py`

**Estimated scope:** Small (2 files)

---

## Task 2: Build out-of-vault baseline snapshot and `ob` subprocess wrapper

**Description:** Create `src/wickie_agent/sync/snapshot.py` to manage an out-of-vault Git baseline (`--git-dir` outside Fresnel, never creating `.git` inside the vault) and compute structured diffs (added, modified, deleted files plus baseline text lookup). Create `src/wickie_agent/sync/ob_client.py` to wrap `ob sync-setup`, `ob sync-config` (`--excluded-folders "private"`, `--file-types "image,audio,video,pdf,unsupported"`, `--configs ""`), and `ob sync` without ever logging secrets, failing closed if `private/` appears on disk.

**Acceptance criteria:**
- [x] `snapshot.py` initializes/refreshes an out-of-vault Git baseline and accurately reports added, modified, and deleted relative paths (including nested paths and spaces in filenames).
- [x] `ob_client.py` always runs `ob sync-setup` -> `ob sync-config` (excluding `private`, enabling `unsupported`, clearing `configs`) -> `ob sync` in strict order, checks required env vars without echoing them, and aborts if `private/` exists on disk.
- [x] Unit tests verify snapshot diffing, zero `.git` directory inside the vault, strict `ob` command ordering, and fail-closed missing-secret / `private/` handling.

**Verification:**
- [x] Tests pass: `PYTHONPATH=src python3 -m unittest tests/test_sync_snapshot_and_ob.py -v`

**Dependencies:** Task 1

**Files likely touched:**
- `src/wickie_agent/sync/__init__.py`
- `src/wickie_agent/sync/snapshot.py`
- `src/wickie_agent/sync/ob_client.py`
- `tests/test_sync_snapshot_and_ob.py`

**Estimated scope:** Medium (4 files)

---

## Task 3: Build mode-aware pre-push diff gate (`sync/gate.py`)

**Description:** Implement `src/wickie_agent/sync/gate.py` to evaluate a vault diff against Fresnel's contract across all four modes (`query`, `enrich`, `compile`, `lint`): protecting Protected Artifacts, blocking `private/`, enforcing the 300s Inbox settling window and byte-for-byte Source prose preservation during `enrich` graduations, blocking `sources/` deletions, preserving registered tags in `tags.md`, enforcing strictly append-only `log.md`, allowing `wiki/_wickie-memory.md` (<= 2,200 chars) in all four modes, and blocking only new `wiki/` mechanical `wickie-lint` regressions relative to the baseline snapshot.

**Acceptance criteria:**
- [x] Each mode (`query`, `enrich`, `compile`, `lint`) permits only its allowed write surfaces plus `wiki/_wickie-memory.md` (<= 2,200 chars).
- [x] Out-of-policy edits (Protected Artifact change, `private/` file, Source prose edit, Source delete, unsettled Inbox graduation, removed tag, non-append `log.md`, oversized memory file, or new `wiki/` Lint regression) produce clear `GateViolation` entries and fail the gate.
- [x] Pre-existing `wiki/` Lint findings present in the baseline do not block a push.

**Verification:**
- [x] Tests pass: `PYTHONPATH=src python3 -m unittest tests/test_sync_gate.py -v`

**Dependencies:** Task 1, Task 2

**Files likely touched:**
- `src/wickie_agent/sync/gate.py`
- `tests/test_sync_gate.py`

**Estimated scope:** Small (2 files)

---

## Checkpoint 1: After Tasks 1-3
- [x] All unit tests pass (`PYTHONPATH=src python3 -m unittest discover -s tests -v`)
- [x] `./scripts/check.sh` passes with zero regressions

---

## Task 4: Build `wickie-sync` CLI (`pull`, `check`, `diff`, `push`) and package entrypoint

**Description:** Implement `src/wickie_agent/sync/cli.py` and `__main__.py` exposing `wickie-sync pull`, `wickie-sync check <enrich|compile|lint>`, `wickie-sync diff`, and `wickie-sync push --mode <enrich|compile|lint|query> [--dry-run]`, and register `wickie-sync` in `pyproject.toml`. `check compile` derives last Compilation time from `log.md` (falling back to `wiki/` mtimes) so idle runs skip cleanly without a local VM stamp file. `push` invokes `ob sync` only when `gate.py` passes and `--dry-run` is not set.

**Acceptance criteria:**
- [x] `wickie-sync pull` pulls via `ob_client`, records the out-of-vault baseline snapshot, and captures baseline `wiki/` Lint findings.
- [x] `wickie-sync check enrich|compile|lint` returns structured JSON (`should_run`, counts, file list) accurately handling unsettled Inbox items and `log.md` Compilation timestamps.
- [x] `wickie-sync push` refuses to invoke `ob sync` on any gate violation (exiting non-zero with violations printed) and updates the baseline snapshot after a clean push.

**Verification:**
- [x] Tests pass: `PYTHONPATH=src python3 -m unittest tests/test_sync_cli.py -v`

**Dependencies:** Task 2, Task 3

**Files likely touched:**
- `src/wickie_agent/sync/cli.py`
- `src/wickie_agent/sync/__main__.py`
- `pyproject.toml`
- `tests/test_sync_cli.py`

**Estimated scope:** Medium (4 files)

---

## Task 5: Build fail-closed Antigravity `PreToolUse` hook adapter (`guardrail/agy_hook.py`)

**Description:** Create `src/wickie_agent/guardrail/agy_hook.py` translating Antigravity `PreToolUse` JSON stdin payloads (`read_file`, `write_file`, `edit_file`, `run_command` with PascalCase arguments) into `guardrail/policy.py:evaluate_tool_call()`, outputting `{"decision": "allow"|"deny", "reason": "..."}` with exit code `0`, and failing closed (`exit 0` + `{"decision": "deny"}`) on malformed JSON or internal exceptions. Wire `.agents/hooks.json` to invoke it when `$FRESNEL_VAULT_PATH` is active.

**Acceptance criteria:**
- [x] `agy_hook.py` maps Antigravity tool names and argument keys (`Path`, `Content`, `Target`, `Replacement`, `Append`, `CommandLine`) accurately into `policy.evaluate_tool_call()`.
- [x] Any exception, missing payload field, or malformed stdin JSON exits `0` with `{"decision": "deny", "reason": "..."}` (never failing open).
- [x] `.agents/hooks.json` conforms to Antigravity's native `hooks.json` schema.

**Verification:**
- [x] Tests pass: `PYTHONPATH=src python3 -m unittest tests/test_agy_hook.py -v`

**Dependencies:** Task 1

**Files likely touched:**
- `src/wickie_agent/guardrail/agy_hook.py`
- `.agents/hooks.json`
- `tests/test_agy_hook.py`

**Estimated scope:** Small (3 files)

---

## Checkpoint 2: After Tasks 4-5
- [x] All unit tests pass (`PYTHONPATH=src python3 -m unittest discover -s tests -v`)
- [x] `./scripts/check.sh` passes cleanly

---

## Task 6: Create `scripts/install-remote-env.sh`, `.agents/environment.json`, and root `AGENTS.md`

**Description:** Create an idempotent Remote Agent installer script (`scripts/install-remote-env.sh`) invoked by `.agents/environment.json` that sets up a Python venv with `wickie-agent`, installs `obsidian-headless` and `defuddle` under Node with npm 12 `better-sqlite3` script approval/rebuild verification, and exposes `ob`, `defuddle`, `wickie-sync`, and `wickie-lint` on `PATH`. Update root `AGENTS.md` so Remote Antigravity sessions automatically load Wickie's persona, Glossary vocabulary, visual storytelling craft, `wiki/_wickie-memory.md` guidance, and mandatory `wickie-sync` workflow rules while keeping repo contributor instructions intact.

**Acceptance criteria:**
- [ ] `scripts/install-remote-env.sh` passes `bash -n` and `shellcheck`, supports `--dry-run`, and verifies `require('better-sqlite3')` after install.
- [ ] `.agents/environment.json` is valid JSON with an `install` command calling `bash scripts/install-remote-env.sh`.
- [ ] Root `AGENTS.md` stays concise (< 24 KB), uses exact `GLOSSARY.md` terms without em-dashes/en-dashes, preserves the `MEMORY.md` boundary rule, and directs Remote Wickie to use `wickie-sync` exclusively.

**Verification:**
- [ ] Shell checks pass: `bash -n scripts/install-remote-env.sh && bash scripts/install-remote-env.sh --dry-run`
- [ ] JSON valid: `python3 -m json.tool .agents/environment.json >/dev/null`

**Dependencies:** Task 4, Task 5

**Files likely touched:**
- `scripts/install-remote-env.sh`
- `.agents/environment.json`
- `AGENTS.md`

**Estimated scope:** Small (3 files)

---

## Task 7a: Author Remote Wickie skills under `.agents/skills/fresnel-*`

**Description:** Create Antigravity-native versions of Wickie's four core skills under `.agents/skills/` (`fresnel-enrichment`, `fresnel-compilation` including `references/editorial-craft.md`, `fresnel-lint`, and `fresnel-query`), adapted from `hermes/skills/` to use `wickie-sync pull/check/push`, `wiki/_wickie-memory.md`, Antigravity's native web search/browser/HTML preview capabilities, and `/tmp/fresnel-wiki`.

**Acceptance criteria:**
- [ ] All four skills plus `editorial-craft.md` exist under `.agents/skills/` with valid YAML frontmatter (`name`, `description`).
- [ ] Each skill enforces `wickie-sync pull` -> `wickie-sync check` (where applicable) -> guarded edits -> `wickie-sync push --mode <mode>` and never invokes raw `ob sync`.
- [ ] Prose matches `GLOSSARY.md` and `CODING_STANDARDS.md` (no em-dashes or en-dashes, no Hermes-only references).

**Verification:**
- [ ] Manual and automated frontmatter/content check via Task 7b bundle tests.

**Dependencies:** Task 6

**Files likely touched:**
- `.agents/skills/fresnel-enrichment/SKILL.md`
- `.agents/skills/fresnel-compilation/SKILL.md`
- `.agents/skills/fresnel-compilation/references/editorial-craft.md`
- `.agents/skills/fresnel-lint/SKILL.md`
- `.agents/skills/fresnel-query/SKILL.md`

**Estimated scope:** Medium (5 files)

---

## Task 7b: Vendor Obsidian format skills into `.agents/skills/` and add bundle tests

**Description:** Vendor the three Obsidian format skills (`obsidian-markdown`, `obsidian-bases`, `json-canvas`) into `.agents/skills/` so Remote Agent containers always have them available without local plugins, and add `tests/test_remote_bundle.py` validating `.agents/environment.json`, `.agents/hooks.json`, `AGENTS.md`, and all `.agents/skills/*/SKILL.md` files.

**Acceptance criteria:**
- [ ] `obsidian-markdown`, `obsidian-bases`, and `json-canvas` skills exist under `.agents/skills/`.
- [ ] `tests/test_remote_bundle.py` validates JSON schemas, skill frontmatter, absence of raw `ob sync` in Wickie skills, `MEMORY.md` boundary preservation, and Glossary/style checks.

**Verification:**
- [ ] Tests pass: `PYTHONPATH=src python3 -m unittest tests/test_remote_bundle.py -v`

**Dependencies:** Task 6, Task 7a

**Files likely touched:**
- `.agents/skills/obsidian-markdown/SKILL.md`
- `.agents/skills/obsidian-bases/SKILL.md`
- `.agents/skills/json-canvas/SKILL.md`
- `tests/test_remote_bundle.py`

**Estimated scope:** Medium (4 files)

---

## Task 8: Build automated rollout scripts (`scripts/smoke-remote.sh` and `scripts/migrate-from-gcp.sh`)

**Description:** Create `scripts/smoke-remote.sh` for one-command live verification inside a Remote Antigravity container (verifying toolchain + `better-sqlite3`, env var presence without printing values, `wickie-sync pull`, `private/` and `.obsidian/` absence, historical `mtime` preservation, `wickie-sync check`, and fail-closed `--dry-run` pre-push gate checks without mutating live Fresnel). Create `scripts/migrate-from-gcp.sh` for staged local cutover (`--stage pause-gcp`, `--stage resume-gcp`, `--stage destroy-gcp`, all supporting `--dry-run` and confirmation gates) so pausing GCP during soak, rolling back if needed, seeding `wiki/_wickie-memory.md` from live `MEMORY.md`, and running `terraform destroy` are completely scripted.

**Acceptance criteria:**
- [ ] `scripts/smoke-remote.sh` passes `bash -n` and `shellcheck`, supports `--dry-run`, never prints secret values, and tests both passing and fail-closed gate cases without pushing live mutations.
- [ ] `scripts/migrate-from-gcp.sh` passes `bash -n` and `shellcheck`, supports `--stage pause-gcp|resume-gcp|destroy-gcp` with `--dry-run`, never mutates VM `MEMORY.md`, and requires explicit confirmation before `terraform destroy`.
- [ ] Unit tests in `tests/test_remote_rollout_scripts.py` verify CLI flags, `--dry-run` plans, secret non-leakage, and error exits for both scripts.

**Verification:**
- [ ] Tests pass: `PYTHONPATH=src python3 -m unittest tests/test_remote_rollout_scripts.py -v`
- [ ] Shell checks pass: `bash -n scripts/smoke-remote.sh scripts/migrate-from-gcp.sh`

**Dependencies:** Task 4, Task 6

**Files likely touched:**
- `scripts/smoke-remote.sh`
- `scripts/migrate-from-gcp.sh`
- `tests/test_remote_rollout_scripts.py`

**Estimated scope:** Medium (3 files)

---

## Task 9: Write ADR-0005, Remote setup/cutover guide, upstream contracts update, and `check.sh` wiring

**Description:** Document the architectural transition in `docs/adr/0005-remote-antigravity-curator-and-pre-push-gate.md`, write `docs/remote-antigravity-setup.md` (with exact Project Environment Variables, all 3 `America/Chicago` Cloud Automation prompts/schedules, `smoke-remote.sh` execution, soak period, and `migrate-from-gcp.sh` cutover/rollback steps), record our verified `obsidian-headless@0.0.14` and Remote Agent container findings in `docs/upstream-contracts.md`, and add `scripts/install-remote-env.sh`, `scripts/smoke-remote.sh`, and `scripts/migrate-from-gcp.sh` to `scripts/check.sh`.

**Acceptance criteria:**
- [ ] ADR-0005 documents the move from GCE/Hermes to Remote Antigravity, the pre-push diff gate, and the `OBSIDIAN_*` env-var security trade-off.
- [ ] `docs/remote-antigravity-setup.md` gives copy-pasteable prompts and cron schedules (`America/Chicago`) for all 3 Cloud Automations plus the scripted soak and GCP teardown/rollback runbook.
- [ ] `scripts/check.sh` lints all three new scripts and passes 100% locally.

**Verification:**
- [ ] Full suite passes: `./scripts/check.sh --verbose`

**Dependencies:** Task 6, Task 7b, Task 8

**Files likely touched:**
- `docs/adr/0005-remote-antigravity-curator-and-pre-push-gate.md`
- `docs/remote-antigravity-setup.md`
- `docs/upstream-contracts.md`
- `scripts/check.sh`

**Estimated scope:** Medium (4 files)

---

## Checkpoint 3: Ready for Live Remote Smoke Test & Cutover
- [ ] Full `./scripts/check.sh` passes locally
- [ ] Push `remote-antigravity` branch to GitHub
- [ ] Run live Remote Antigravity smoke test (install + `better-sqlite3` + `wickie-sync pull` + `private/` check + `mtime` check + `.agents/hooks.json` firing probe + 1 run per workflow)
- [ ] Complete 24-48h soak with GCP timers paused, then seek explicit approval for `terraform destroy` and `saj-agy-toolkit` `fresnel-note` update
