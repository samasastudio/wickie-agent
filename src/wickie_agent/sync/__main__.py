"""Allow `python3 -m wickie_agent.sync` execution."""

from __future__ import annotations

from wickie_agent.sync.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
