# Remote Antigravity Setup, Cloud Automations, and Publishing Guide

This guide covers standing up Wickie V2 inside a Google-managed **Remote Antigravity Project**, verifying it live with `scripts/smoke-remote.sh`, configuring the three staggered **Cloud Automations** in `America/Chicago`, and enabling public **Field Notes** publishing onto `content/field-notes` (`ADR-0006`).

## 1. Create the Remote Antigravity Project

1. Open [antigravity.google.com](https://antigravity.google.com) (or Antigravity App > **New Project** > **Remote**).
2. Attach this GitHub repository (`wickie-agent`), selecting branch `master`.
3. Attach `samasastudio/profile-site` as a secondary repository when ready to publish public Field Notes onto its orphan branch `content/field-notes` (optional until publishing is enabled).
4. Confirm `.agents/environment.json` is present; it runs `bash scripts/install-remote-env.sh` automatically on every fresh ephemeral container to install `wickie-agent`, `obsidian-headless` (with npm 12 `better-sqlite3` `prebuild-install`/rebuild and `:memory:` native-binding verification), `defuddle`, and `$HOME/.local/bin` symlinks (`wickie-sync`, `wickie-lint`, `wickie-hook`, `ob`, `defuddle`).

## 2. Configure Project Environment Variables

Open **Project Settings** > **Environment** > **Environment variables** (or run `/credentials` inside `agy --remote-agent`) and add:

| Variable | Required | Purpose |
| :--- | :--- | :--- |
| `OBSIDIAN_AUTH_TOKEN` | Yes | Headless Obsidian Sync auth token (from `ob login` or existing secret store). |
| `OBSIDIAN_VAULT_PASSWORD` | Yes | End-to-end encryption password for `fresnel-wiki`. |
| `OBSIDIAN_VAULT_NAME` | No | Remote vault name override (defaults to `fresnel-wiki`). |
| `FRESNEL_PUBLISH_REPO` | No | Target Git repository path or URL for `wickie-sync export-public` (for example `https://github.com/samasastudio/profile-site.git`). Leave unset until ready to publish to `content/field-notes`. |

Never paste these values into prompts, committed files, or Fresnel files.

## 3. Run the Live Remote Smoke Test

Start a Remote chat in the project (or open the project's **Terminal** tab) and run:

```bash
./scripts/smoke-remote.sh
```

What it verifies without pushing any mutations to live Fresnel:

1. `ob`, `defuddle`, `wickie-sync`, and `better-sqlite3` native bindings load cleanly.
2. `OBSIDIAN_AUTH_TOKEN` and `OBSIDIAN_VAULT_PASSWORD` are present (values never printed).
3. `wickie-sync pull` downloads `fresnel-wiki` into `/tmp/fresnel-wiki` with zero `private/` directory on disk and zero `.git` directory inside the vault.
4. Historical `inbox/` `mtime` ages are preserved, and `wickie-sync check enrich|compile|lint --format json` returns valid JSON.
5. An isolated temporary scratch vault confirms:
   - A valid `query` spark passes `wickie-sync push --mode query --dry-run`.
   - A Protected Artifact mutation fails closed.
   - Autonomous `compile` rejects flipping `publish: false` to `publish: true` (Publish Boundary freeze).
   - `wickie-sync export-public --out` emits a clean `manifest.json` (`schemaVersion: 1`) including the published Wiki Page and excluding the opted-out Wiki Page.

Live Remote Agents testing confirmed `.agents/hooks.json` does not currently intercept tool calls inside Google-managed Remote containers, so `wickie-sync push` is the primary enforcement gate (details recorded in `docs/upstream-contracts.md`).

## 4. Seed or Maintain Bounded Memory (`wiki/_wickie-memory.md`)

Wickie's live cross-run memory resides inside Fresnel at `wiki/_wickie-memory.md` (writable in all five modes, strictly `<= 2200` characters, registered tags and valid `[[wikilinks]]` only, never deleted). When bootstrapping a brand-new vault, seed a brief `wiki/_wickie-memory.md` via Obsidian Desktop or an interactive Remote Wickie session.

## 5. Configure Cloud Automations (`America/Chicago`)

Cloud Automations require Google AI Pro or Ultra (or eligible Team / Workspace PAYG) and start **Paused** until you enable them. Create all three with timezone `America/Chicago`:

| Workflow | Model | Cron (`America/Chicago`) | Cadence |
| :--- | :--- | :--- | :--- |
| Fresnel Enrichment | Flash | `15 */4 * * *` | Every 4 hours at :15 |
| Fresnel Compilation | Pro | `0 2 * * *` | Nightly at 02:00 |
| Fresnel Lint | Pro | `0 3 * * 0` | Sundays at 03:00 |

### Prompt 1: Fresnel Enrichment (`15 */4 * * *`, Flash)

```text
Follow the fresnel-enrichment skill against Fresnel. Run wickie-sync pull, then wickie-sync check enrich --format json. If should_run is false, still run wickie-sync export-public --if-changed --push --source-automation enrichment --format json when FRESNEL_PUBLISH_REPO is set (no-op in <1s when unchanged), then stop cleanly and report the idle summary. Otherwise graduate settled Inbox items (older than 300s) into sources/ preserving original human prose verbatim (using wickie-sync graduate), update tags.md conservatively, append a dated [Enrichment] entry to log.md, refresh wiki/_wickie-memory.md if helpful (<= 2200 chars), finish with wickie-sync push --mode enrich, and run wickie-sync export-public --if-changed --push --source-automation enrichment --format json when FRESNEL_PUBLISH_REPO is set. Never call ob directly.
```

### Prompt 2: Fresnel Compilation (`0 2 * * *`, Pro)

```text
Follow the fresnel-compilation skill against Fresnel. Run wickie-sync pull, then wickie-sync check compile --format json. If should_run is false, still run wickie-sync export-public --if-changed --push --source-automation compilation --format json when FRESNEL_PUBLISH_REPO is set (no-op in <1s when unchanged), then stop cleanly and report the idle summary. Otherwise read wiki/_wickie-memory.md, tags.md, wiki/index.md, and updated Sources, synthesize brief visual-first Wiki Pages (plus .base, .canvas, SVG, and HTML artifacts as needed) inside wiki/ while respecting the Publish Boundary freeze (do not flip publish, edit spotlight/spotlightOrder/slug/spotlightAsset, or delete/rename published pages), update wiki/index.md and wiki/_wickie-memory.md (<= 2200 chars), append a dated [Compilation] entry to log.md, finish with wickie-sync push --mode compile, and run wickie-sync export-public --if-changed --push --source-automation compilation --format json when FRESNEL_PUBLISH_REPO is set. Never call ob directly.
```

### Prompt 3: Fresnel Lint (`0 3 * * 0`, Pro)

```text
Follow the fresnel-lint skill against Fresnel. Run wickie-sync pull, then wickie-sync check lint --format json. If should_run is false on an early exit, still run wickie-sync export-public --if-changed --push --source-automation lint --format json when FRESNEL_PUBLISH_REPO is set. Remediate mechanical findings strictly within wiki/ (and conservative additions to tags.md) while respecting the Publish Boundary freeze (do not alter publish/Spotlight/slug metadata or delete/rename published pages), perform the deep semantic review for contradictions, staleness, orphans, and visual clarity, write wiki/lint-report-YYYY-MM-DD.md, refresh wiki/_wickie-memory.md (<= 2200 chars), append a dated [Lint] entry to log.md, finish with wickie-sync push --mode lint, and run wickie-sync export-public --if-changed --push --source-automation lint --format json when FRESNEL_PUBLISH_REPO is set. Never call ob directly.
```

## 6. Interactive Use (Web, Mobile PWA, App, CLI)

- **Antigravity Web / Mobile PWA:** Open your Remote project at [antigravity.google.com](https://antigravity.google.com) for grounded Query check-ins, inline previews of `wiki/thought-constellation.html` and SVG schematics, and quick Inbox spark capture.
- **Antigravity App:** Select **Remote** runtime and your Wickie project.
- **Antigravity CLI:** Run `agy --remote-agent --project="<project-name>"` for interactive terminal sessions (note: `--print` is not yet supported on Remote Agents; use Cloud Automation **Run Now** for one-shot runs).

Interactive Query sessions use the `fresnel-query` skill and stay read-only except for new `inbox/` sparks and bounded `wiki/_wickie-memory.md` updates (pushing via `wickie-sync push --mode query` only when changes were written). When the owner explicitly asks to curate Field Note or Spotlight Properties or publish immediately, `fresnel-query` runs `wickie-sync curate`, pushes strictly via `wickie-sync push --mode curate`, and runs on-demand `wickie-sync export-public --if-changed --push --source-automation manual --format json` when `FRESNEL_PUBLISH_REPO` is set.

## 7. Archival Note and Post-Merge Cutover Checklist

The legacy V1 stack is permanently archived on Git tag `v1-gcp-hermes` and has been retired from `master`.

Post-merge human-in-the-loop checklist for this V2 publishing release:

1. Repoint the Remote Antigravity Wickie project branch from `remote-antigravity` to `master`.
2. Attach `samasastudio/profile-site` to the project.
3. Set `FRESNEL_PUBLISH_REPO` in Project Environment variables once ready to deliver to `content/field-notes`.
4. Refresh the 3 Cloud Automation prompts using Section 5 above so idle ticks run `wickie-sync export-public --if-changed`.
5. Run `./scripts/smoke-remote.sh` and confirm one clean run of each Cloud Automation before deleting `origin/remote-antigravity`.
