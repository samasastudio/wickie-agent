"""Module entrypoint for `python3 -m wickie_agent.lint`."""

from __future__ import annotations

import sys

from wickie_agent.lint.cli import main


if __name__ == "__main__":
    raise SystemExit(main())
