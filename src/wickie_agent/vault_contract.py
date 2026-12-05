"""Canonical Fresnel vault lifecycle contract constants."""

from __future__ import annotations

LIVE_VAULT_NAME = "fresnel-wiki"
DEFAULT_VAULT_PATH = "/var/lib/fresnel/fresnel-wiki"
VAULT_PATH_ENV_VAR = "FRESNEL_VAULT_PATH"
SETTLE_SECONDS_ENV_VAR = "FRESNEL_SETTLE_SECONDS"
DEFAULT_SETTLE_SECONDS = 300

INBOX_DIR = "inbox"
SOURCES_DIR = "sources"
WIKISPACE_DIR = "wiki"
PRIVATE_ZONE_DIR = "private"
TAG_REGISTRY_FILE = "tags.md"
CHANGELOG_FILE = "log.md"

ENRICHMENT_FRONTMATTER_KEYS = frozenset(
    {
        "tags",
        "source",
        "url",
        "enrichedAt",
    }
)

DEFAULT_INBOX_MAX_AGE_HOURS = 24.0
EXCLUDED_SCAN_DIRS = frozenset(
    {
        ".git",
        ".obsidian",
        ".trash",
        PRIVATE_ZONE_DIR,
    }
)
