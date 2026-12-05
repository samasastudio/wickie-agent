# 06: Live Vertex AI and Fresnel end-to-end smoke verification harness

**What to build:** Ship a single runnable smoke-test harness for the provisioned GCE VM that verifies keyless Vertex AI authentication for `gemini-4-hydrogen` and `gemini-4-neon` through Hermes's Vertex OpenAI-compatible provider, confirms the Private Zone never syncs onto VM disk, exercises one real Inbox to Sources to Wikispace cycle, and confirms the deterministic Lint CLI passes clean.

**Blocked by:** 04: Wickie Hermes profile and Enrichment, Compilation, Lint, and Query skills, 05: Idempotent VM bootstrap, continuous Obsidian Headless Sync, Herdr/Ovis, and remote trigger

**Status:** resolved

- [x] The smoke harness tests keyless VM Service Account authentication to Vertex AI's `global` endpoint for both `gemini-4-hydrogen` and `gemini-4-neon` through Hermes's Vertex OpenAI-compatible provider and fails fast with clear diagnostics if either path fails.
- [x] The harness verifies that Private Zone files are absent from VM disk under `obsidian-headless`.
- [x] The harness runs one end-to-end Inbox to Sources to Wikispace cycle and checks that original human body prose is preserved verbatim in Sources, a compiled Wiki Page is created or updated, the Changelog is appended, and the Ticket 01 deterministic Lint CLI exits 0.
- [x] Offline tests (`bash -n` and `shellcheck` or test runner checks) verify the smoke harness script and assertions cleanly.

## Comments

- Resolved on integration branch `feat/fresnel-v1` (merged in `17fc549`). Verified via `tests/test_smoke_harness.py` (13 tests passing) and `bash -n scripts/smoke-live.sh` (`shellcheck` not installed in this VM).
