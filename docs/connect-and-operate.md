# Connecting and Operating Wickie After a Reboot

`wickie-fresnel-vm` stays running on Google Cloud across local computer reboots, and all five `systemd` units (`fresnel-obsidian-sync.service`, `wickie-dashboard.service`, `wickie-enrich.timer`, `wickie-compile.timer`, and `wickie-lint.timer`) restart automatically if the VM ever reboots. After restarting your workstation, run the interactive connection wizard or use the manual commands below.

## Quick Start: Daily `wickie` CLI Shortcut (Fastest)

For one-word check-ins without stepping through the interactive wizard, configure SSH multiplexing in `~/.ssh/config` (with `mkdir -p ~/.ssh/sockets && chmod 700 ~/.ssh/sockets`):

```sshconfig
Host wickie
  HostName wickie-fresnel-vm
  User wickie
  ControlMaster auto
  ControlPath ~/.ssh/sockets/%r@%h-%p
  ControlPersist 12h
  ServerAliveInterval 60
  ServerAliveCountMax 3
  ConnectTimeout 10
  LocalForward 127.0.0.1:9119 127.0.0.1:9119
```

Pair that with an executable wrapper at `~/.local/bin/wickie` (on `PATH`, so it works across shells and survives environments that regenerate `~/.bash_aliases` on startup):

- `wickie` — opens the interactive Hermes TUI (`hermes -p wickie`) and forwards the Web Dashboard on `127.0.0.1:9119` automatically via the multiplexed connection.
- `wickie checkin [focus]` — runs a concise 3-part check-in briefing (`log.md` tail, `inbox/` status, and open threads) using `fresnel-query` on `google/gemini-4-neon`.
- `wickie "<question>"` (or `wickie ask "<question>"`) — runs a one-shot Vertex query using `fresnel-query` on `google/gemini-4-neon` without opening the TUI.
- `wickie dash` — starts or verifies the background SSH tunnel to `http://127.0.0.1:9119`.
- `wickie check` — runs the 5-unit `systemd`, Private Zone, and `wickie-lint` health check.
- `wickie enrich | compile | lint` — triggers `/usr/local/bin/wickie-trigger.sh <workflow>` immediately.
- `wickie ssh [cmd...]` / `wickie close` / `wickie help` — raw VM shell, close the `ControlMaster` socket, or print local file locations.

If Tailscale SSH prompts for an extra browser check (`# Tailscale SSH requires an additional check`), changing the Tailscale Admin Console SSH ACL rule for `wickie-fresnel-vm` from `"action": "check"` to `"action": "accept"` for your own account removes that prompt.

## Quick Start: Connection Wizard

For a guided menu with zero copy/paste after a reboot, run:

```bash
./scripts/connect-wizard.sh
```

The wizard remembers your VM target and preferred transport (`tailscale` or `iap`) in `.env`, checks local Tailscale automatically (offering to install it, start `tailscaled`, or run `sudo tailscale up` right inside Stage 1, or fall back to `2) iap`), and lets you pick from six options in one step:

1. **Hermes Web Dashboard**: starts a background SSH tunnel on `127.0.0.1:9119` (or reuses an existing one) and opens `http://127.0.0.1:9119`.
2. **Herdr + Wickie TUI**: attaches via `herdr --remote` over Tailscale (or opens `hermes -p wickie` over IAP SSH).
3. **Dashboard + Herdr (Recommended)**: opens the background dashboard tunnel in your browser and drops you straight into Herdr/Wickie.
4. **Ovis (Phone / Browser)**: checks or starts Ovis on the VM and prints the `ovis phone` Tailscale URL and QR code.
5. **On-demand Wickie run**: triggers `enrich`, `compile`, or `lint` immediately via `/usr/local/bin/wickie-trigger.sh`.
6. **VM Health Check**: verifies all 5 `systemd` units, Private Zone exclusion, and `wickie-lint`.

---

## 1. Local Startup Check

1. Confirm Tailscale is running on your computer and sees the VM:
   ```bash
   tailscale status | grep wickie-fresnel-vm
   ```
2. Open Obsidian Desktop (or Mobile) and verify Obsidian Sync is connected to `fresnel-wiki`. Never run `obsidian-headless` on a personal device that already runs Obsidian Desktop Sync.

## 2. Open the Hermes Web Dashboard (SSH Tunnel)

Hermes's Web Dashboard binds strictly to `127.0.0.1:9119` on the VM with zero public inbound ports. Forward port `9119` over Tailscale SSH:

```bash
# Foreground tunnel (Ctrl-C to close)
ssh -N -L 9119:127.0.0.1:9119 wickie@wickie-fresnel-vm

# Or run the tunnel in the background
ssh -fN -L 9119:127.0.0.1:9119 wickie@wickie-fresnel-vm
```

Then open `http://127.0.0.1:9119` in your browser. The `wickie` profile is preselected so you can inspect bounded memory, active sessions, and configuration.

**Optional shortcut (`~/.ssh/config`):**

```sshconfig
Host wickie
  HostName wickie-fresnel-vm
  User wickie
  LocalForward 9119 127.0.0.1:9119
```

With that entry in place, reconnecting after a reboot is just `ssh -fN wickie`.

**IAP SSH fallback (if Tailscale is unavailable):**

```bash
gcloud compute ssh wickie-fresnel-vm \
  --zone=us-central1-a \
  --project=<gcp-project-id> \
  --tunnel-through-iap \
  -- -N -L 9119:127.0.0.1:9119
```

## 3. Interactive Chat with Wickie via Herdr

Connect from your workstation to the VM's persistent Herdr session over Tailscale:

```bash
herdr --remote wickie@wickie-fresnel-vm
```

Inside a Herdr pane (if a Wickie session is not already open), launch the interactive Hermes TUI sharing the `wickie` profile and Fresnel vault:

```bash
hermes -p wickie
```

- Exploratory sparks raised during interactive queries are dropped into `inbox/` rather than mutating `wiki/` mid-conversation.
- Run `/rollback` inside Hermes to list or restore out-of-vault shadow-git checkpoints if you want to undo an autonomous edit.

## 4. Browser and Phone Access with Ovis

Ovis exposes your live Herdr/Hermes panes to a browser or phone over Tailscale.

On the VM (as `wickie`, either in your Herdr session or via `ssh wickie@wickie-fresnel-vm`):

```bash
# Check whether Ovis is already running
ovis status

# First-time pairing (account login or one-time QR pair)
ovis login      # or: ovis pair
ovis start
ovis phone      # prints the Tailscale URL / QR code for your phone
```

From your phone or workstation browser on the same tailnet, open the URL printed by `ovis phone` (or run `ovis` locally) to attach to the same live Wickie terminal session.

## 5. On-Demand Workflows and Health Checks

Scheduled timers run Enrichment every 90 minutes, Compilation nightly, and paired Lint weekly. To trigger any pass immediately over Tailscale SSH:

```bash
ssh wickie@wickie-fresnel-vm "/usr/local/bin/wickie-trigger.sh enrich"
ssh wickie@wickie-fresnel-vm "/usr/local/bin/wickie-trigger.sh compile"
ssh wickie@wickie-fresnel-vm "/usr/local/bin/wickie-trigger.sh lint"
```

Run a quick end-to-end health check (all 5 `systemd` units, Private Zone exclusion, and deterministic Lint CLI):

```bash
ssh wickie@wickie-fresnel-vm \
  "systemctl is-active fresnel-obsidian-sync.service wickie-dashboard.service wickie-enrich.timer wickie-compile.timer wickie-lint.timer \
   && ob sync-config --path /var/lib/fresnel/fresnel-wiki \
   && wickie-lint /var/lib/fresnel/fresnel-wiki --format text"
```

## Quick Recovery

If Tailscale SSH or the Web Dashboard does not respond, connect over IAP SSH and inspect service logs:

```bash
gcloud compute ssh wickie-fresnel-vm \
  --zone=us-central1-a \
  --project=<gcp-project-id> \
  --tunnel-through-iap
```

On the VM:

```bash
sudo journalctl -u wickie-dashboard.service -n 50 --no-pager
sudo journalctl -u fresnel-obsidian-sync.service -n 50 --no-pager
sudo tailscale status
```
