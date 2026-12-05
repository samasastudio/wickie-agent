---
tags:
  - fresnel
related: "[[index]]"
---

# Private Zone Exclusion

Create a local `private/` folder inside `fresnel-wiki` on your personal devices for sensitive notes that must never sync to Google Cloud.

On the GCP VM, configure `obsidian-headless` with:

```bash
ob sync-config --excluded-folders "private"
```

Because `private/` is excluded at the sync layer, its contents stay on personal devices only and never touch the GCP VM disk. Wickie's guardrail plugin also blocks any read or write inside `private/` if the directory is ever present locally.
