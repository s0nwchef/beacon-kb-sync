"""Manifest persistence and delta detection."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def compute_hash(content: str) -> str:
    """Return the SHA-256 hex digest of `content`."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def load_manifest(state_file: Path) -> dict[str, dict]:
    """Load the manifest from `state_file` (empty dict if missing/invalid)."""
    path = Path(state_file)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key): value for key, value in data.items() if isinstance(value, dict)}


def save_manifest(state_file: Path, manifest: dict[str, dict]) -> None:
    """Persist `manifest` to `state_file`, creating parent directories."""
    path = Path(state_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def compute_delta(
    articles: list[dict], manifest: dict[str, dict]
) -> tuple[list[dict], list[dict], list[dict]]:
    """Classify scraped articles as `(added, updated, skipped)`.

    Comparison is driven by the content hash stored in the manifest.
    """
    added: list[dict] = []
    updated: list[dict] = []
    skipped: list[dict] = []

    for article in articles:
        article_id = str(article.get("id"))
        content = article.get("markdown")
        if content is None:
            content = article.get("body") or ""
        content_hash = compute_hash(content)
        entry = manifest.get(article_id)
        if entry is None:
            added.append(article)
        elif entry.get("content_hash") != content_hash:
            updated.append(article)
        else:
            skipped.append(article)

    return added, updated, skipped
