---
tags:
  - fresnel
related: "[[index]]"
---

# Private Zone Exclusion

Create a local `private/` folder inside `fresnel-wiki` on your personal devices for sensitive files that must never sync into Remote Antigravity ephemeral containers.

Inside Remote Antigravity, `wickie-sync` wraps `obsidian-headless` and applies the exclusion automatically on every `pull` and `push`:

```text
--excluded-folders "private"
```

Skills never call `ob` directly. Because `private/` is excluded at the sync layer, its contents stay on personal devices only and never land in Remote Antigravity containers. `wickie-sync` also fails closed before and after every sync and public export if `private/` ever appears on disk, and the `wickie-hook` defense-in-depth adapter blocks access on runtimes where workspace `PreToolUse` hooks fire.
