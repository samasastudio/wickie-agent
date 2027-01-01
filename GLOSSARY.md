# Fresnel

Fresnel is a personal, self-tending knowledge vault where raw captures enter through a shared airlock and are curated into an evolving, interlinked wikispace.

## Language

### Vault & Areas

**Fresnel**:
The personal living knowledge vault, synced across personal devices and kept outside code version control.
_Avoid_: repo, database, monolith

**Wickie**:
The autonomous curator responsible for triaging the Inbox, enriching Sources, compiling the Wikispace, running Lints, and answering queries over Fresnel.
_Avoid_: bot, gardener, daemon, worker

**Inbox**:
The shared capture airlock where raw human notes, voice dumps, clippings, external agent learnings, and exploratory sparks land before triage.
_Avoid_: staging, queue, raw folder

**Source**:
A processed raw capture archived verbatim after triage; its original human prose is never altered, though metadata and references may be appended during Enrichment.
_Avoid_: raw note, clipping, artifact

**Wikispace**:
The emergent, Wickie-maintained area of Fresnel where compiled Wiki Pages, agent-created canvases, and visualizations live and reorganize organically as topics grow.
_Avoid_: domain folder, silo, category tree

**Wiki Page**:
A compiled, interlinked knowledge note in the Wikispace synthesized and freely updated by Wickie from one or more Sources.
_Avoid_: doc, article, note

**Protected Artifact**:
Any human-owned file outside the Wikispace, such as to-do lists, personal canvases, daily notes, or custom folders, that Wickie cannot overwrite.
_Avoid_: locked file, static note

**Private Zone**:
The hard-excluded area of Fresnel that never leaves personal devices and remains completely invisible to cloud automation.
_Avoid_: secret folder, sensitive tag

### Operations & Governance

**Enrichment**:
A non-destructive pass over a captured item that adds tags from the Tag Registry, source references, and related backlinks without changing the author's prose.
_Avoid_: rewrite, edit

**Compilation**:
Synthesizing, linking, and refactoring Wiki Pages, canvases, and visualizations in the Wikispace from accumulated Sources.
_Avoid_: sync, build, refresh

**Lint**:
A periodic health audit over Fresnel that surfaces contradictions, stale claims, orphan pages, broken links, and unregistered tags.
_Avoid_: cleanup, format

**Tag Registry**:
The shared living list of approved tags and short descriptions used to keep taxonomy coherent as Fresnel grows.
_Avoid_: taxonomy, label list

**Changelog**:
The append-only chronological record of Wickie's ingestion, compilation, and maintenance actions across Fresnel.
_Avoid_: audit log, git history

### Publishing & Public Field Notes

**Field Note**:
A public essay or interactive visual piece published on `profile-site` from an eligible Wiki Page in Fresnel.
_Avoid_: blog post, raw note, research doc

**Spotlight**:
A Field Note promoted into the primary visual showcase on `/field-notes`, pairing editorial framing with a featured graphic display, interactive visualization, or canvas board. Every Spotlight is a Field Note.
_Avoid_: hero banner, separate artifact, gallery card

**Publish Boundary**:
The deterministic filter controlling which Fresnel content may be published, limiting export strictly to non-system Wiki Pages not opted out of publishing and their referenced assets, while permanently excluding the Private Zone, Inbox, Sources, and internal maintenance files.
_Avoid_: public folder, sync mirror, publish allowlist

