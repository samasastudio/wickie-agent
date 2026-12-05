# `wickie-agent`

Git repository for Wickie's GCP IaC, Hermes guardrails, wiki skills, and deterministic Lint tooling operating over Fresnel (the non-Git `fresnel-wiki` Obsidian Sync vault).

## Agent skills

### Issue tracker

Local markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical triage roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context (`GLOSSARY.md` and `docs/adr/` at the repo root). See `docs/agents/domain.md`.

## Navigation

- **Verify**: run `./scripts/check.sh` (unit tests, `bash -n`, `shellcheck`, Terraform `fmt`/`validate`, and public-repo secret hygiene).
- **Review standards**: see `CODING_STANDARDS.md` during code review.
- **Contracts**: see `docs/vault-contract.md` (Fresnel layout) and `docs/upstream-contracts.md` (verified Hermes/Vertex/`ob`/Herdr CLI contracts).
- **Operations**: see `docs/connect-and-operate.md` or run `./scripts/connect-wizard.sh`.
