# Remote Antigravity Setup, Cloud Automations, and Cutover Guide

This guide covers standing up Wickie V2 inside a Google-managed **Remote Antigravity Project**, verifying it live with `scripts/smoke-remote.sh`, configuring the three staggered **Cloud Automations** in `America/Chicago`, and completing the staged cutover from `wickie-fresnel-vm`.

## 1. Create the Remote Antigravity Project

1. Open [antigravity.google.com](https://antigravity.google.com) (or Antigravity App > **New Project** > **Remote**).
2. Attach this GitHub repository (`wickie-agent`), selecting branch `remote-antigravity` until post-soak merge to `master`.
3. Confirm `.agents/environment.json` is present; it runs `bash scripts/install-remote-env.sh` automatically on every fresh ephemeral container to install `wickie-agent`, `obsidian-headless` (with npm 12 `better-sqlite3` `prebuild-install`/rebuild and `:memory:` native-binding verification), `defuddle`, and `$HOME/.local/bin` symlinks (`wickie-sync`, `wickie-lint`, `wickie-hook`, `ob`, `defuddle`).

## 2. Configure Project Environment Variables

Open **Project Settings** > **Environment** > **Environment variables** (or run `/credentials` inside `agy --remote-agent`) and add:

| Variable | Required | Purpose |
| :--- | :--- | :--- |
| `OBSIDIAN_AUTH_TOKEN` | Yes | Headless Obsidian Sync auth token (from `ob login` or existing secret store). |
| `OBSIDIAN_VAULT_PASSWORD` | Yes | End-to-end encryption password for `fresnel-wiki`. |
| `OBSIDIAN_VAULT_NAME` | No | Remote vault name override (defaults to `fresnel-wiki`). |

Never paste these values into prompts, committed files, or Fresnel notes.

## 3. Run the Live Remote Smoke Test

Start a Remote chat in the new project (or open the project's **Terminal** tab) and run:

```bash
./scripts/smoke-remote.sh
```

What it verifies without pushing any mutations to live Fresnel:

1. `ob`, `defuddle`, `wickie-sync`, and `better-sqlite3` native bindings load cleanly.
2. `OBSIDIAN_AUTH_TOKEN` and `OBSIDIAN_VAULT_PASSWORD` are present (values never printed).
3. `wickie-sync pull` downloads `fresnel-wiki` into `/tmp/fresnel-wiki` with zero `private/` directory on disk and zero `.git` directory inside the vault.
4. Historical `inbox/` `mtime` ages are preserved, and `wickie-sync check enrich|compile|lint --format json` returns valid JSON.
5. An isolated temporary scratch vault confirms a valid `query` spark passes `wickie-sync push --mode query --dry-run` and a Protected Artifact mutation fails closed.

Live Remote Agents testing confirmed `.agents/hooks.json` does not currently intercept tool calls inside Google-managed Remote containers, so `wickie-sync push` is the primary enforcement gate (details recorded in `docs/upstream-contracts.md`).

## 4. Seed Bounded Memory (`wiki/_wickie-memory.md`)

On first cutover, export Wickie's live VM `MEMORY.md` read-only using `scripts/migrate-from-gcp.sh --stage pause-gcp --export-memory ...` (below), review that it is at or under `2200` characters and contains only valid `[[wikilinks]]` and registered tags, and save it into Fresnel as `wiki/_wickie-memory.md` (either through Obsidian Desktop or during an initial interactive Remote Wickie session). Never edit `hermes/profile/memories/MEMORY.md` in Git or overwrite live memory on the GCE VM.

## 5. Configure Cloud Automations (`America/Chicago`)

Cloud Automations require Google AI Pro or Ultra (or eligible Team / Workspace PAYG) and start **Paused** until you enable them. Create all three with timezone `America/Chicago`:

| Workflow | Model | Cron (`America/Chicago`) | Cadence |
| :--- | :--- | :--- | :--- |
| Fresnel Enrichment | Flash | `15 */4 * * *` | Every 4 hours at :15 |
| Fresnel Compilation | Pro | `0 2 * * *` | Nightly at 02:00 |
| Fresnel Lint | Pro | `0 3 * * 0` | Sundays at 03:00 |

### Prompt 1: Fresnel Enrichment (`15 */4 * * *`, Flash)

```text
Follow the fresnel-enrichment skill against Fresnel. Run wickie-sync pull, then wickie-sync check enrich --format json. If should_run is false, stop cleanly and report the idle summary. Otherwise graduate settled Inbox items (older than 300s) into sources/ preserving original human prose verbatim (using wickie-sync graduate), update tags.md conservatively, append a dated [Enrichment] entry to log.md, refresh wiki/_wickie-memory.md if helpful (<= 2200 chars), and finish with wickie-sync push --mode enrich. Never call ob directly.
```

### Prompt 2: Fresnel Compilation (`0 2 * * *`, Pro)

```text
Follow the fresnel-compilation skill against Fresnel. Run wickie-sync pull, then wickie-sync check compile --format json. If should_run is false, stop cleanly and report the idle summary. Otherwise read wiki/_wickie-memory.md, tags.md, wiki/index.md, and updated Sources, synthesize brief visual-first Wiki Pages (plus .base, .canvas, SVG, and HTML artifacts as needed) inside wiki/, update wiki/index.md and wiki/_wickie-memory.md (<= 2200 chars), append a dated [Compilation] entry to log.md, and finish with wickie-sync push --mode compile. Never call ob directly.
```

### Prompt 3: Fresnel Lint (`0 3 * * 0`, Pro)

```text
Follow the fresnel-lint skill against Fresnel. Run wickie-sync pull, then wickie-sync check lint --format json. Remediate mechanical findings strictly within wiki/ (and conservative additions to tags.md), perform the deep semantic review for contradictions, staleness, orphans, and visual clarity, write wiki/lint-report-YYYY-MM-DD.md, refresh wiki/_wickie-memory.md (<= 2200 chars), append a dated [Lint] entry to log.md, and finish with wickie-sync push --mode lint. Never call ob directly.
```

## 6. Interactive Use (Web, Mobile PWA, App, CLI)

- **Antigravity Web / Mobile PWA:** Open your Remote project at [antigravity.google.com](https://antigravity.google.com) for grounded Query check-ins, inline previews of `wiki/thought-constellation.html` and SVG schematics, and quick Inbox spark capture.
- **Antigravity App:** Select **Remote** runtime and your Wickie project.
- **Antigravity CLI:** Run `agy --remote-agent --project="<project-name>"` for interactive terminal sessions (note: `--print` is not yet supported on Remote Agents; use Cloud Automation **Run Now** for one-shot runs).

Interactive Query sessions use the `fresnel-query` skill and remain read-only except for new `inbox/` sparks and bounded `wiki/_wickie-memory.md` updates, pushing via `wickie-sync push --mode query` only when changes were written.

## 7. Staged Cutover, 24 to 48h Soak, Rollback, and Teardown

Run these commands from your local Linux VM (preview every stage with `--dry-run` first):

```bash
# 1. Pause legacy GCP timers + continuous sync and export MEMORY.md read-only
./scripts/migrate-from-gcp.sh --stage pause-gcp --project <GCP_PROJECT_ID> \
  --export-memory /tmp/wickie-vm-memory.md --dry-run
./scripts/migrate-from-gcp.sh --stage pause-gcp --project <GCP_PROJECT_ID> \
  --export-memory /tmp/wickie-vm-memory.md

# 2. Enable the 3 Cloud Automations, click Run Now once on each, and soak for 24 to 48 hours
#    Confirm clean syncs on Obsidian Desktop/Mobile with zero dual-writer conflicts.

# 3. Rollback at any point during soak (re-enables legacy VM timers + sync)
./scripts/migrate-from-gcp.sh --stage resume-gcp --project <GCP_PROJECT_ID> --dry-run

# 4. ONLY after explicit soak sign-off: destroy GCP resources ($0 ongoing GCP spend)
./scripts/migrate-from-gcp.sh --stage destroy-gcp --dry-run
./scripts/migrate-from-gcp.sh --stage destroy-gcp
```

Legacy v1 code stays preserved on Git tag `v1-gcp-hermes`. After live cutover succeeds, separately approve updating `saj-agy-toolkit`'s `fresnel-note` skill and merging/cleaning up `master`.
