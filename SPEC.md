# Spec: Wickie on Remote Antigravity (V2)

Status: approved (2026-12-20)

## Objective

Migrate Wickie, the sole autonomous curator over Fresnel (`fresnel-wiki`), from a persistent Google Cloud Compute Engine VM running Hermes Agent and Vertex AI to a Google-managed **Remote Antigravity Project** with **Cloud Automations**.

This removes ongoing GCP compute, Secret Manager, Tailscale, and Vertex AI token spend while preserving Fresnel's core guarantees (Obsidian Sync outside Git, Private Zone exclusion, non-destructive Enrichment, emergent Wikispace Compilation, paired Lint, bounded memory, and code-enforced guardrails) and upgrading interactive access to native Antigravity Web, App, mobile PWA, and inline visual previews.

### Primary Workflows

1. **Scheduled Enrichment (every 4 hours, Flash):** Pull Fresnel into an ephemeral Remote Agent container, skip idle runs via deterministic pre-flight, graduate settled Inbox captures (older than 300s) into `sources/` with original prose preserved byte-for-byte, update `tags.md` and `log.md`, validate all mutations through a deterministic pre-push gate, and push via Obsidian Sync.
2. **Scheduled Compilation (nightly, Pro):** Pull Fresnel, skip if no Sources changed since the latest Compilation entry in `log.md`, synthesize brief illustrated Wiki Pages, `.base` views, `.canvas` boards, and `.html` visualizations inside `wiki/`, refresh `wiki/_wickie-memory.md` (bounded at 2,200 chars), validate via the pre-push gate, and push.
3. **Scheduled Lint (weekly, Pro):** Pull Fresnel, run `wickie-lint` paired with deep semantic review, remediate mechanical issues within allowed areas, refresh visuals and `wiki/_wickie-memory.md`, validate via the pre-push gate, and push.
4. **Interactive Query (on demand via Web, App, or `agy --remote-agent`):** Pull Fresnel read-only, answer grounded questions with `[[wikilinks]]`, preview generated HTML/SVG artifacts inline, and route any exploratory sparks into `inbox/` (pushing via `wickie-sync push --mode query` only when new Inbox sparks were written).

## Tech Stack

- **Agent Runtime:** Google Antigravity Remote Agents and Cloud Automations (Google AI Pro / Ultra, timezone `America/Chicago`).
- **Container Base (verified live):** Linux `antigravity` user, Node.js `v22.23.5`, npm `12.2.2`, Python `3.12.16`, Git `2.56.1`, outbound HTTPS and WSS to Obsidian Sync (`api.obsidian.md`, `sync-*.obsidian.md`).
- **Sync & Extraction Tools:** `obsidian-headless` (`0.0.14`, with `better-sqlite3` native binary approved/rebuilt under npm 12 `allowScripts`) and `defuddle` (`0.19.13`).
- **Wickie Tooling:** Python 3.12+ package `wickie-agent` (stdlib + `PyYAML>=6.0`), exposing `wickie-sync`, `wickie-lint`, and `wickie-hook` (optional `PreToolUse` adapter).

## Commands

```bash
# Install Remote Agent toolchain (used by .agents/environment.json)
python3 -m venv "$HOME/.wickie-venv"
"$HOME/.wickie-venv/bin/pip" install --quiet -e .
npm --prefix "$HOME/.wickie-node" install --no-save obsidian-headless defuddle
# Approve/rebuild better-sqlite3 native binary under npm 12 and verify load
node -e "require(process.env.HOME + '/.wickie-node/node_modules/better-sqlite3')"

# Vault sync and pre-push contract gate
wickie-sync pull --path /tmp/fresnel-wiki
wickie-sync check enrich --path /tmp/fresnel-wiki --format json
wickie-sync check compile --path /tmp/fresnel-wiki --format json
wickie-sync diff --path /tmp/fresnel-wiki
wickie-sync push --mode enrich --path /tmp/fresnel-wiki
wickie-sync push --mode compile --path /tmp/fresnel-wiki
wickie-sync push --mode lint --path /tmp/fresnel-wiki
wickie-sync push --mode query --path /tmp/fresnel-wiki

# Deterministic Lint CLI
wickie-lint /tmp/fresnel-wiki --inbox-max-age-hours 24 --format json

# Rollout verification and staged GCP cutover
./scripts/smoke-remote.sh --dry-run
./scripts/smoke-remote.sh
./scripts/migrate-from-gcp.sh --stage pause-gcp --dry-run
./scripts/migrate-from-gcp.sh --stage resume-gcp --dry-run
./scripts/migrate-from-gcp.sh --stage destroy-gcp --dry-run

# Local test and repository verification
PYTHONPATH=src python3 -m unittest discover -s tests -v
./scripts/check.sh
```

## Project Structure

```text
wickie-agent/
├── AGENTS.md                           # Wickie persona, craft, and Remote sync rules (auto-loaded)
├── SPEC.md                             # This specification
├── .agents/
│   ├── environment.json                # Ephemeral container install (ob, defuddle, wickie-agent)
│   ├── hooks.json                      # Optional PreToolUse adapter over guardrail/policy.py
│   └── skills/
│       ├── fresnel-enrichment/SKILL.md # Remote Enrichment workflow
│       ├── fresnel-compilation/        # Remote Compilation workflow + references/editorial-craft.md
│       ├── fresnel-lint/SKILL.md       # Remote Lint workflow
│       ├── fresnel-query/SKILL.md      # Remote interactive Query workflow
│       ├── obsidian-markdown/SKILL.md  # Vendored Obsidian format rules
│       ├── obsidian-bases/SKILL.md     # Vendored Obsidian Bases rules
│       └── json-canvas/SKILL.md        # Vendored JSON Canvas rules
├── src/wickie_agent/
│   ├── vault_contract.py               # Single source of truth for Fresnel areas, memory path/limit, parsers
│   ├── guardrail/
│   │   ├── policy.py                   # Tool-call policy engine (shared by Hermes plugin & AGY hook)
│   │   └── agy_hook.py                 # Antigravity PreToolUse stdin/stdout JSON wrapper (fail-closed)
│   ├── sync/
│   │   ├── __init__.py
│   │   ├── __main__.py
│   │   ├── cli.py                      # wickie-sync CLI (pull, check, diff, push)
│   │   ├── ob_client.py                # Subprocess wrapper for ob sync-setup / sync-config / sync
│   │   ├── snapshot.py                 # Out-of-vault git baseline snapshot & diff computation
│   │   └── gate.py                     # Mode-aware pre-push diff contract validator
│   └── lint/                           # Existing deterministic Lint CLI (unchanged contract)
├── docs/
│   ├── adr/0005-remote-antigravity-curator-and-pre-push-gate.md
│   └── remote-antigravity-setup.md     # Project env vars, 3 Cloud Automations, soak & GCP teardown guide
└── tests/
    ├── test_sync_gate.py               # Mode-aware diff gate, prose preservation, memory cap, private/ block
    ├── test_sync_cli.py                # Pull/check/diff/push end-to-end with mocked ob runner
    ├── test_agy_hook.py                # PreToolUse JSON contract and fail-closed error handling
    └── test_remote_bundle.py           # Validates .agents/environment.json, skills, AGENTS.md, hooks.json
```

Legacy GCP and Hermes directories (`infra/`, `hermes/`, `systemd/`, `scripts/`) stay intact on the `remote-antigravity` branch (and preserved on tag `v1-gcp-hermes`) until live Remote soak testing succeeds and GCP teardown is approved.

## Code Style

- Follow [CODING_STANDARDS.md](./CODING_STANDARDS.md) and [GLOSSARY.md](./GLOSSARY.md).
- Keep all Fresnel area names, env var names, frontmatter allowlists, and memory path/limit constants in `src/wickie_agent/vault_contract.py`.
- Use Python 3.12+ type annotations (`from __future__ import annotations`), frozen dataclasses, early returns, and fail-closed validation.
- Keep documentation and comments plain and direct; avoid em-dashes and en-dashes.

Example style for the pre-push diff validator:

```python
@dataclass(frozen=True)
class GateViolation:
    path: str
    code: str
    message: str


@dataclass(frozen=True)
class GateReport:
    mode: SyncMode
    violations: tuple[GateViolation, ...]
    changed_paths: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.violations
```

## Testing Strategy

- **Unit & Integration Tests (`unittest`, Python stdlib + `PyYAML` only):**
  - `test_sync_gate.py`: Exhaustive matrix across all four modes (`enrich`, `compile`, `lint`, `query`) verifying Protected Artifact protection, `private/` fail-closed blocking, 300s Inbox settling window, byte-for-byte Source prose preservation, allowlisted frontmatter keys, zero Source deletions, non-shrinking `tags.md`, strictly append-only `log.md`, `wiki/_wickie-memory.md` 2,200-char ceiling, and regression-only `wickie-lint` gating.
  - `test_sync_cli.py`: End-to-end `wickie-sync pull`, `check`, `diff`, and `push` against real temp directories and out-of-vault git snapshots using a stub `ob` executable; proves `ob sync-config --excluded-folders "private" --file-types "image,audio,video,pdf,unsupported" --configs ""` always runs before `ob sync`, and proves `ob sync` is never called when the gate rejects a push.
  - `test_agy_hook.py`: Verifies Antigravity `PreToolUse` stdin/stdout JSON decisions (`allow` / `deny`) and fail-closed `exit 0` + `{"decision": "deny"}` on malformed input or internal exceptions.
  - `test_remote_bundle.py`: Validates `.agents/environment.json`, `.agents/hooks.json`, `AGENTS.md`, and `.agents/skills/*/SKILL.md` references and Glossary alignment.
- **Repository Check Gate:** `./scripts/check.sh` must stay green with zero regressions to existing v1 tests.
- **Live Remote Antigravity Smoke Test (before cutover):**
  1. Attach `wickie-agent` (`remote-antigravity` branch) to a new Remote Antigravity Project with `OBSIDIAN_AUTH_TOKEN` and `OBSIDIAN_VAULT_PASSWORD` in Project Environment Variables.
  2. Verify `.agents/environment.json` completes cleanly and `better-sqlite3`, `ob`, `defuddle`, `wickie-sync`, and `wickie-lint` all execute.
  3. Verify `wickie-sync pull` pulls `fresnel-wiki`, leaves `private/` absent, and preserves historical `mtime` on files in `inbox/`.
  4. Verify whether `.agents/hooks.json` fires on `PreToolUse` inside Remote Agents and document the verified result in `docs/upstream-contracts.md`.
  5. Run one manual **Query**, **Enrichment**, **Compilation**, and **Lint** pass and confirm synced updates appear cleanly in Obsidian Desktop/Mobile.

## Boundaries

### Always Do
- Keep `src/wickie_agent/vault_contract.py` as the single source of truth for vault paths, allowlists, and parsers.
- Run `ob sync-config --excluded-folders "private" --file-types "image,audio,video,pdf,unsupported" --configs ""` before every initial `ob sync`.
- Store baseline snapshots strictly outside the vault directory (`/tmp/wickie-baseline.git`, never `.git` inside `/tmp/fresnel-wiki`).
- Fail closed in `wickie-sync push` and `agy_hook.py` on any unexpected state, missing env var, path traversal, or `private/` presence.
- Run `./scripts/check.sh` before commits.

### Ask First
- Pausing GCP `systemd` timers or running `terraform destroy` to decommission `wickie-fresnel-vm`.
- Removing legacy `infra/`, `hermes/`, or `systemd/` files from `master` after cutover.
- Modifying `saj-agy-toolkit`'s `fresnel-note` skill once Remote Wickie is live.
- Adding new Python or npm runtime dependencies beyond `PyYAML`, `obsidian-headless`, and `defuddle`.

### Never Do
- Modify `hermes/profile/memories/MEMORY.md` or overwrite live Wickie memory on the VM.
- Print, log, echo, or commit `OBSIDIAN_AUTH_TOKEN`, `OBSIDIAN_VAULT_PASSWORD`, or personal vault paths/notes.
- Allow `private/` files to sync to or persist in Remote Agent containers.
- Weaken any guardrail invariant or bypass `wickie-sync push` with direct `ob sync` calls in skills.

## Success Criteria

1. `wickie-sync` (`pull`, `check`, `diff`, `push`) and `agy_hook.py` pass full `unittest` suites covering every mode and failure path, and `./scripts/check.sh` passes cleanly.
2. In a fresh Remote Antigravity container attached to `wickie-agent`, `.agents/environment.json` installs `obsidian-headless` (with working `better-sqlite3`), `defuddle`, and `wickie-agent` in under 30 seconds with zero manual intervention.
3. `wickie-sync pull` downloads `fresnel-wiki` into `/tmp/fresnel-wiki` with zero `private/` files on disk, `.obsidian/` untouched (`--configs ""`), `.html`/`.svg`/`.canvas`/`.base`/`.md` included, and server `mtime` preserved.
4. `wickie-sync push` blocks every out-of-policy mutation (Protected Artifact edit, Source prose modification, Source deletion, unsettled Inbox graduation, removed tag, non-append `log.md` edit, `wiki/_wickie-memory.md` > 2,200 chars, or new `wiki/` Lint regression) before calling `ob sync`.
5. Three Cloud Automations run unattended in `America/Chicago` (Enrichment every 4 hours on Flash at `15 */4 * * *`, Compilation nightly on Pro at `0 2 * * *`, Lint weekly on Pro at `0 3 * * 0`) with zero dual-writer conflicts over a 24-48 hour soak period.
6. Interactive Remote Wickie sessions work from Antigravity Web (desktop/mobile), App, and `agy --remote-agent`, rendering generated HTML/SVG artifacts inline and routing sparks to `inbox/`.
7. After live soak sign-off, GCP Compute Engine resources are cleanly destroyed (`$0` ongoing GCP spend) and `v1-gcp-hermes` preserves the archived v1 stack.

## Out of Scope (Deferred)

- **Private GitHub shadow-backup mirror of Fresnel:** Deferred to V2.1; Obsidian Sync Version History plus per-run Automation diff logs cover rollback without re-introducing Git sync complexity.
- **Local hybrid semantic search (`tobi/qmd` / local embeddings):** Deferred until Fresnel outgrows ~300 notes where hierarchical `wiki/index.md` + `tags.md` loading becomes insufficient.
- **Event-driven instant Enrichment triggers (webhooks / Gemini API agent):** Deferred; 4-hour Cloud Automations plus manual **Run Now** cover immediate needs without extra cloud infrastructure.
- **Updating `saj-agy-toolkit`'s `fresnel-note` skill and pruning legacy GCP/Hermes code from `master`:** Sequenced as the post-soak cutover step after Remote Wickie is proven live.

## Resolved Decisions

1. **`wickie-lint` gating on `wickie-sync push`:** Regression-only inside `wiki/`. `wickie-sync push` compares post-edit `wickie-lint` findings in `wiki/` against the baseline snapshot and blocks only when the current run introduces a new mechanical `wiki/` finding (pre-existing findings never block a push).
2. **`wiki/_wickie-memory.md` write scope:** Writable in all four modes (`query`, `enrich`, `compile`, `lint`) while strictly capped at 2,200 characters, matching Hermes `MEMORY.md` behavior 1:1.
