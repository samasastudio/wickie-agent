# Upstream Runtime Contracts (Verified Live)

This reference records CLI flags, config schemas, and binary paths verified directly against the live runtimes on `wickie-fresnel-vm`. When updating integrations for any open-source tool below, check its upstream source repository directly (for example via GitHub MCP) rather than relying on secondary web summaries.

## Hermes Agent (`v0.23.6`, `NousResearch/hermes-agent`)

- **Binary path**: installs to `/var/lib/wickie/.local/bin/hermes`; `bootstrap-vm.sh` symlinks it to `/usr/local/bin/hermes` so `sudo`, `systemd`, and non-login shells resolve it.
- **Profile flag placement**: `-p <profile>` / `--profile <profile>` goes **before** the subcommand:
  - Oneshot workflow run: `hermes -p wickie chat -q "<prompt>" --oneshot --model "<model>" --skills "<skill>" --provider vertex --checkpoints`
  - Web Dashboard (headless): `hermes -p wickie dashboard --host 127.0.0.1 --port 9119 --no-open`
  - Interactive TUI: `hermes -p wickie`
- **Plugin schema (`config.yaml`)**: `plugins:` MUST be a YAML mapping (`plugins.enabled: [...]`, `plugins.disabled: []`), never a top-level YAML list.
- **Vertex AI adapter (`agent/vertex_adapter.py`)**: reads `VERTEX_PROJECT_ID` and `VERTEX_REGION` (`global` default) from environment or `config.yaml`, uses keyless VM Service Account ADC when `VERTEX_CREDENTIALS_PATH` and `GOOGLE_APPLICATION_CREDENTIALS` are unset, and lazy-installs `google-auth` on first use.

## Vertex AI OpenAI-Compatible Endpoint (`global`)

- **Endpoint**: `https://aiplatform.googleapis.com/v1/projects/${GCP_PROJECT_ID}/locations/global/endpoints/openapi`
- **Model IDs**: MUST include the `google/` publisher prefix:
  - Frequent Enrichment: `google/gemini-4-hydrogen`
  - Compilation, Lint, and interactive Query: `google/gemini-4-neon`

## Obsidian Headless (`obsidian-headless` / `ob`)

- **Remote vault creation**: `ob sync-create-remote --name "fresnel-wiki" --encryption end-to-end --password "<e2ee-password>"` (flag value is `end-to-end`, not `e2ee`).
- **Private Zone hard exclusion**: `ob sync-config --path /var/lib/fresnel/fresnel-wiki --excluded-folders "private"`.
- **Single-client-per-device check**: match Obsidian Desktop strictly by exact process name (`pgrep -x "[Oo]bsidian"`), never `pgrep -f` (which false-matches `obsidian-headless` and `fresnel-obsidian-sync.service`).

## Herdr (`v0.9.5`) and Ovis

- **Herdr install path**: `/var/lib/wickie/.local/bin/herdr`, symlinked to `/usr/local/bin/herdr`.
- **Herdr commands**: `herdr integration install hermes` (installs `herdr-agent-state` plugin), `herdr --remote wickie@wickie-fresnel-vm`.
- **Ovis commands**: `ovis status`, `ovis login`, `ovis pair`, `ovis start`, `ovis phone`.

## Obsidian Headless `0.0.14` (Source Audit of `cli.js`)

- **Setup vs pull**: `ob sync-setup` only validates credentials, writes local sync metadata, creates the empty directory, and exits without downloading files. Running `ob sync-config --excluded-folders "private"` before `ob sync` ensures `private/` never lands on disk (`_allowSyncFile` skips `private` and `private/*` before `pull()`).
- **Timestamp preservation**: `syncFileDown()` passes `{ ctime, mtime }` and `applyWriteOptions()` calls `fsPromises.utimes()`, preserving server `mtime` on cold pulls so the 300-second Inbox settling window works out of the box.
- **Auth env var**: `OBSIDIAN_AUTH_TOKEN` is read directly from `process.env.OBSIDIAN_AUTH_TOKEN` before `~/.config/obsidian-headless/auth_token`. `deviceName` is only a label attached to version history (stateless; no device slot leak across ephemeral containers).
- **Dot-folders and `.html` files**: Dot-prefixed paths are skipped by `ob` sync (so Remote bounded memory lives at `wiki/_wickie-memory.md`). `.html` files fall through to `"unsupported"`, so Remote pulls always pass:
  `ob sync-config --path "$VAULT" --excluded-folders "private" --file-types "image,audio,video,pdf,unsupported" --configs ""`
  Clearing `--configs ""` keeps `.obsidian/` untouched from ephemeral containers.

## Remote Antigravity Containers and `hooks.json`

- **Verified container baseline (live probe)**: user `antigravity`, Node `v22.23.5`, npm `12.2.2`, Python `3.12.16`, Git `2.56.1`, no proxy env vars, outbound HTTPS (`api.obsidian.md` -> `302`) and WSS (`wss://sync-01.obsidian.md/` -> `OPEN`). `PyYAML` is not preinstalled; `scripts/install-remote-env.sh` installs `wickie-agent` in `$HOME/.wickie-venv`.
- **npm 12 `allowScripts` and `better-sqlite3` lazy load (live probe)**: `npm --prefix "$HOME/.wickie-node" install --no-save obsidian-headless defuddle` blocks `better-sqlite3@12.11.1`'s install script by default and leaves no `package.json`, causing `npm install-scripts approve` to fail with `ENOENT`. Because `better-sqlite3` locates `better_sqlite3.node` lazily inside `new Database(...)`, bare `require('better-sqlite3')` returns a false-positive pass. `scripts/install-remote-env.sh` and `scripts/smoke-remote.sh` now verify native bindings with `new Database(":memory:")`, and `scripts/install-remote-env.sh` recovers via `prebuild-install` first (attempting `npm install-scripts approve` / `npm rebuild` only when `package.json` exists, then `node-gyp rebuild --release`). `scripts/smoke-remote.sh` also uses `${WICKIE_VENV_DIR:-$HOME/.wickie-venv}/bin/python` so stage 5/5 imports `wickie_agent` and `PyYAML` without requiring the venv on `PATH`.
- **CLI parity note**: `agy --remote-agent --print` is not yet supported upstream; use Cloud Automation **Run Now** or interactive Remote chat instead.
- **Android host and Remote Agents `hooks.json` behavior (observed live)**: Antigravity App hot-loads workspace `.agents/hooks.json` on the Android host `/system/bin/sh`, where `python3` is absent (Python lives in the Linux Terminal VM). Therefore `.agents/hooks.json` uses POSIX checks to return `{"decision":"allow"}` when no Fresnel vault is active (`FRESNEL_VAULT_PATH` unset and `/tmp/fresnel-wiki` absent), and fails closed with `{"decision":"deny"}` when a vault is active without `wickie-hook` or `python3`. Inside a Google-managed Remote Agent container with `/tmp/fresnel-wiki` populated, `.agents/hooks.json` `PreToolUse` was probed live and confirmed NOT to fire: neither `view_file` nor `run_command` (`cat /tmp/fresnel-wiki/private/hook-probe.md`, even though both matched `.agents/hooks.json`) was intercepted by `wickie-fresnel-guardrail`; both returned normal file-not-found errors. Accordingly, `wickie-sync push` (plus `wickie-sync pull`'s Private Zone exclusion and fail-closed check) is the primary runtime enforcement gate in Remote Agents, while `.agents/hooks.json` and `wickie_agent.guardrail.agy_hook` now cover both `read_file|write_file|edit_file` and `view_file|write_to_file|replace_file_content` (plus `run_command`) for defense in depth on runtimes where workspace `PreToolUse` hooks fire.
