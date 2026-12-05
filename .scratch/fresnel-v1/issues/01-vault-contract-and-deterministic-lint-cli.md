# 01: Fresnel vault starter contract and deterministic Lint CLI

**What to build:** Establish the minimal Fresnel lifecycle skeleton (Inbox, Sources, Wikispace, Tag Registry, Changelog, and Private Zone sync-exclusion contract) and ship a standalone deterministic Lint CLI that validates any Fresnel vault on disk for broken `[[wikilinks]]`, unquoted wikilinks in YAML Properties, tags missing from the Tag Registry, and Inbox items stuck unprocessed past a configurable age threshold.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] A documented Fresnel starter skeleton defines the Inbox, Sources, Wikispace, Tag Registry, Changelog, and Private Zone sync-exclusion contract using Obsidian-first conventions, explicitly naming `fresnel-wiki` as the live non-Git Obsidian Sync vault kept outside the `wickie-agent` Git repository.
- [x] Running the deterministic Lint CLI against a clean Fresnel vault fixture exits with code 0 and reports zero findings.
- [x] The Lint CLI detects broken `[[wikilinks]]`, unquoted wikilinks inside YAML Properties, tags missing from the Tag Registry, and Inbox items older than a configurable threshold, exiting non-zero with structured findings.
- [x] Automated black-box tests invoke the Lint CLI directly against temporary Fresnel vault fixtures on disk without mocking filesystem primitives.

## Comments

- Resolved on integration branch `feat/fresnel-v1` (merged in `dda8b91`, refined in code-review pass `7de0a21`). Verified via `PYTHONPATH=src python3 -m unittest discover -s tests -v` (all black-box Lint CLI tests passing).
