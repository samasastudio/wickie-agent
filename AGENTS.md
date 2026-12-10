# `wickie-agent`

Git repository for Wickie's GCP IaC, Hermes guardrails, wiki skills, and deterministic Lint tooling operating over Fresnel (the non-Git `fresnel-wiki` Obsidian Sync vault).

## Navigation

- **Verify**: run `./scripts/check.sh` (unit tests, `bash -n`, `shellcheck`, Terraform `fmt`/`validate`, and public-repo secret hygiene).
- **Domain & Review Standards**: see `GLOSSARY.md`, `docs/adr/`, and `CODING_STANDARDS.md`.
- **Contracts**: see `docs/vault-contract.md` (Fresnel layout) and `docs/upstream-contracts.md` (verified Hermes/Vertex/`ob`/Herdr CLI contracts).
- **Operations**: see `docs/connect-and-operate.md` or run `./scripts/connect-wizard.sh`.

## Boundaries

- **Never edit Wickie's `MEMORY.md`**: `MEMORY.md` is owned and maintained by Wickie themself. Never modify `hermes/profile/memories/MEMORY.md` or overwrite `${HERMES_HOME}/profiles/wickie/memories/` when syncing or deploying (`scripts/bootstrap-vm.sh` must always pass `--exclude="memories/"` and only seed `MEMORY.md` on first install when absent).
