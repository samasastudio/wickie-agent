# 01: Fresnel vault starter contract and deterministic Lint CLI

**What to build:** Establish the minimal Fresnel lifecycle skeleton (Inbox, Sources, Wikispace, Tag Registry, Changelog, and Private Zone sync-exclusion contract) and ship a standalone deterministic Lint CLI that validates any Fresnel vault on disk for broken `[[wikilinks]]`, unquoted wikilinks in YAML Properties, tags missing from the Tag Registry, and Inbox items stuck unprocessed past a configurable age threshold.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] A documented Fresnel starter skeleton defines the Inbox, Sources, Wikispace, Tag Registry, Changelog, and Private Zone sync-exclusion contract using Obsidian-first conventions, explicitly naming `fresnel-wiki` as the live non-Git Obsidian Sync vault kept outside the `wickie-agent` Git repository.
- [ ] Running the deterministic Lint CLI against a clean Fresnel vault fixture exits with code 0 and reports zero findings.
- [ ] The Lint CLI detects broken `[[wikilinks]]`, unquoted wikilinks inside YAML Properties, tags missing from the Tag Registry, and Inbox items older than a configurable threshold, exiting non-zero with structured findings.
- [ ] Automated black-box tests invoke the Lint CLI directly against temporary Fresnel vault fixtures on disk without mocking filesystem primitives.
