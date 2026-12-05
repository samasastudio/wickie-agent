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
