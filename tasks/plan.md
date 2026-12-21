# Implementation Plan: Wickie on Remote Antigravity (V2)

Source spec: SPEC.md
Status: approved (2026-12-20)
Branch: `remote-antigravity` (branched from tag `v1-gcp-hermes` at `ce52899`)
Baseline check: `./scripts/check.sh` passed (`77 tests OK`, `bash -n`, `shellcheck`, secret hygiene; `terraform` not installed locally)

## Verified Runtime Facts (Pre-Build Probes)

- **Remote Antigravity container (live probe):** `user=antigravity`, `home=/home/antigravity`, Node `v22.23.5`, npm `12.2.2`, Python `3.12.16` (`PyYAML` not preinstalled), Git `2.56.1`, no proxy env vars, HTTPS `api.obsidian.md` (`302`), WSS `sync-01.obsidian.md` (`OPEN`).
- **npm 12 install caveat (live probe):** `npm install obsidian-headless` blocked `better-sqlite3@12.11.1` install script under npm 12 `allowScripts`; `scripts/install-remote-env.sh` must explicitly approve/rebuild `better-sqlite3` and assert `require('better-sqlite3')` succeeds.
- **`obsidian-headless@0.0.14` source audit (`cli.js`):** `ob sync-setup` writes metadata only (downloads zero files); `ob sync-config --excluded-folders "private"` skips `private/` before pull; `syncFileDown` restores server `mtime` via `utimes`; `OBSIDIAN_AUTH_TOKEN` is read natively from `process.env`; dot-folders do not sync (so memory lives at `wiki/_wickie-memory.md`); `.html` requires `--file-types "image,audio,video,pdf,unsupported"`; `--configs ""` keeps `.obsidian/` untouched.
- **Unverified until live Remote smoke test:** Whether `.agents/hooks.json` (`PreToolUse`) executes inside Google-managed Remote Agents (`wickie-sync push` enforces the full contract either way).

## Overview

We are migrating Wickie from a persistent Google Cloud Compute Engine VM (Hermes Agent + Vertex AI + continuous `obsidian-headless`) to a Google-managed Remote Antigravity Project with Cloud Automations (`America/Chicago`). Because Remote Agent containers are ephemeral, every run follows a deterministic `wickie-sync pull -> guarded work -> wickie-sync push` lifecycle backed by an out-of-vault baseline git snapshot and a mode-aware pre-push contract gate. Existing v1 GCP and Hermes code stays intact on tag `v1-gcp-hermes` and on this `remote-antigravity` branch until live soak testing passes.

## Architecture Decisions

1. **Single source of truth in `vault_contract.py`:** Factor non-destructive Enrichment validation, bounded memory path (`wiki/_wickie-memory.md`, 2,200 chars), and `ob` sync configuration constants into `src/wickie_agent/vault_contract.py` so `guardrail/`, `lint/`, and `sync/` share identical rules.
2. **Pre-push diff gate as primary enforcement, `PreToolUse` hook as defense-in-depth:** `wickie-sync push` validates the real filesystem diff against `/tmp/wickie-baseline.git` before calling `ob sync`, guaranteeing hard code-enforced boundaries even if `.agents/hooks.json` does not execute in cloud containers. `.agents/hooks.json` wraps `guardrail/policy.py` and fails closed (`exit 0` + `{"decision": "deny"}`) on internal errors.
3. **Explicit `ob sync-config` before first pull:** Always execute `ob sync-setup` -> `ob sync-config --excluded-folders "private" --file-types "image,audio,video,pdf,unsupported" --configs ""` -> `ob sync` so `private/` never lands on disk, `.html` artifacts sync, and `.obsidian/` settings stay untouched.
4. **Dedicated Remote installer script (`scripts/install-remote-env.sh`):** Keep `.agents/environment.json` minimal by delegating setup (Python venv + `pip install -e .`, Node install of `obsidian-headless` and `defuddle`, npm 12 `better-sqlite3` native build approval/verification, and `$HOME/.local/bin` symlinks) to a `shellcheck`-verified script.
5. **Regression-only `wiki/` Lint gating & universal bounded memory:** Per resolved spec decisions, `wickie-sync push` blocks only on new mechanical `wiki/` Lint findings introduced in the current run, and `wiki/_wickie-memory.md` (<= 2,200 chars) is writable across all four modes (`query`, `enrich`, `compile`, `lint`) to match Hermes `MEMORY.md` 1:1.

## Dependency Graph

```text
Task 1: vault_contract.py shared helpers & constants
   ├── Task 2: sync/snapshot.py + sync/ob_client.py
   │      └── Task 3: sync/gate.py (mode-aware pre-push diff validator)
   │             └── Task 4: sync/cli.py (wickie-sync pull/check/diff/push)
   └── Task 5: guardrail/agy_hook.py + .agents/hooks.json
                 └── Task 6: scripts/install-remote-env.sh + .agents/environment.json + AGENTS.md
                        ├── Task 7a: .agents/skills/fresnel-* (4 Wickie skills + editorial-craft)
                        └── Task 7b: .agents/skills/obsidian-* (3 vendored skills) + test_remote_bundle.py
                               └── Task 8: ADR-0005, remote setup guide, upstream contracts, check.sh
```

## Task List

### Phase 1: Foundation (Contract, Snapshot, `ob` Client, Pre-Push Gate)
- [x] Task 1: Extend `vault_contract.py` with Remote sync constants and shared Enrichment validator
- [x] Task 2: Build out-of-vault baseline snapshot and `ob` subprocess wrapper
- [x] Task 3: Build mode-aware pre-push diff gate (`sync/gate.py`)

### Checkpoint 1: Foundation
- [x] Unit tests pass for contract helpers, snapshot/diff, `ob` client ordering, and all 4 gate modes
- [x] `./scripts/check.sh` passes with zero regressions to v1 tests

### Phase 2: CLI & Guardrail Hook
- [x] Task 4: Build `wickie-sync` CLI (`pull`, `check`, `diff`, `push`) and package entrypoint
- [x] Task 5: Build fail-closed Antigravity `PreToolUse` hook adapter (`guardrail/agy_hook.py`)

### Checkpoint 2: Core Tooling
- [x] `wickie-sync` end-to-end mocked tests and `agy_hook` fail-closed tests pass
- [x] `./scripts/check.sh` passes cleanly

### Phase 3: Remote Antigravity Bundle, Rollout Scripts & Cutover Docs
- [x] Task 6: Create `scripts/install-remote-env.sh`, `.agents/environment.json`, and root `AGENTS.md`
- [x] Task 7a: Author Remote Wickie skills under `.agents/skills/fresnel-*`
- [ ] Task 7b: Vendor Obsidian format skills into `.agents/skills/` and add bundle validation tests
- [ ] Task 8: Build automated rollout scripts (`scripts/smoke-remote.sh`, `scripts/migrate-from-gcp.sh`) and tests
- [ ] Task 9: Write ADR-0005, Remote setup/cutover guide, upstream contracts update, and `check.sh` wiring

### Checkpoint 3: Local Complete & Ready for Live Remote Smoke Test
- [ ] Full `./scripts/check.sh` green locally
- [ ] Push `remote-antigravity` branch and execute live Remote Antigravity smoke test (install, `better-sqlite3`, `wickie-sync pull`, `private/` exclusion, `mtime` check, hook firing probe, 1 run per workflow)
- [ ] Complete 24-48h live soak with GCP timers paused before post-soak teardown (`terraform destroy`, `fresnel-note` update, merge to `master`)

## Risks and Mitigations

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| npm 12 `allowScripts` blocks `better-sqlite3` native binary in Remote containers | High | `scripts/install-remote-env.sh` explicitly approves/rebuilds `better-sqlite3` and asserts `require('better-sqlite3')` succeeds during setup |
| `.agents/hooks.json` may not execute inside Remote Agents | Medium | `wickie-sync push` enforces the complete contract over the real diff before `ob sync` runs; verify hook firing during live smoke test |
| Prompt injection in clipped Inbox/web text attempts to read `OBSIDIAN_*` env vars | Medium | Keep `AGENTS.md` untrusted-data boundaries explicit, never print env vars in CLI output, and review Remote network/permission settings during setup |
| Overlapping Cloud Automations cause dual-writer sync conflict | Medium | Stagger schedules in `America/Chicago` (Enrichment `15 */4 * * *`, Compilation `0 2 * * *`, Lint `0 3 * * 0`) and keep interactive Query read-only unless dropping new Inbox sparks |
| Pre-existing `wiki/` Lint findings block normal sync pushes | Low | `wickie-sync push` gates strictly on new `wiki/` Lint regressions compared against the pull baseline |
