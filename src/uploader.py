"""OpenAI Vector Store uploader (SDK v1+) with dry-run support."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path

from src.config import Settings
from src.state import compute_hash


def estimate_chunks(
    text: str, chunk_size_tokens: int = 800, chunk_overlap_tokens: int = 200
) -> int:
    """Estimate chunk count: `ceil(tokens / (size - overlap))`.

    Uses a rough ~4 chars/token heuristic so logs always report chunks even
    without calling OpenAI.
    """
    if not text:
        return 0
    size = max(1, int(chunk_size_tokens))
    overlap = max(0, int(chunk_overlap_tokens))
    stride = max(1, size - overlap)
    tokens = max(1, math.ceil(len(text) / 4))
    return max(1, math.ceil(tokens / stride))


def _resolve_vector_store(client, settings: Settings) -> str:
    """Return an existing vector store ID or create/find by name."""
    if settings.openai_vector_store_id:
        return settings.openai_vector_store_id

    name = settings.openai_vector_store_name or "beacon-kb-store"
    try:
        listing = client.vector_stores.list(limit=100)
        for store in listing.data:
            if getattr(store, "name", None) == name:
                return store.id
    except Exception:
        pass

    created = client.vector_stores.create(name=name)
    return created.id


def _open_file(path: Path) -> bytes:
    return path.read_bytes()


def sync_to_vector_store(
    added: list[dict],
    updated: list[dict],
    manifest: dict[str, dict],
    settings: Settings,
    client=None,
) -> dict:
    """Upload added/updated articles to the OpenAI Vector Store.

    Returns `{"vector_store_id", "files_embedded", "chunks_embedded",
    "errors", "manifest"}`. Makes zero OpenAI calls when
    `settings.dry_run` is True.
    """
    new_manifest: dict[str, dict] = {key: dict(value) for key, value in manifest.items()}
    errors: list[str] = []
    files_embedded = 0
    chunks_embedded = 0

    to_upload: list[tuple[dict, bool]] = [(a, False) for a in (added or [])] + [
        (u, True) for u in (updated or [])
    ]

    if settings.dry_run:
        for article, _is_update in to_upload:
            content = article.get("markdown") or article.get("body") or ""
            chunks_embedded += estimate_chunks(
                content, settings.chunk_size_tokens, settings.chunk_overlap_tokens
            )
            article_id = str(article.get("id"))
            new_manifest[article_id] = {
                "slug": article.get("slug"),
                "html_url": article.get("html_url"),
                "updated_at": article.get("updated_at"),
                "content_hash": compute_hash(content),
                "openai_file_id": (manifest.get(article_id) or {}).get("openai_file_id"),
                "chunk_count": estimate_chunks(
                    content, settings.chunk_size_tokens, settings.chunk_overlap_tokens
                ),
                "last_synced_at": datetime.now(timezone.utc).isoformat(),
            }
        return {
            "vector_store_id": settings.openai_vector_store_id,
            "files_embedded": 0,
            "chunks_embedded": chunks_embedded,
            "errors": errors,
            "manifest": new_manifest,
        }

    if client is None:
        from openai import OpenAI

        if not settings.openai_api_key:
            message = "OPENAI_API_KEY/API_KEY is not set and dry_run is false"
            errors.append(message)
            return {
                "vector_store_id": settings.openai_vector_store_id,
                "files_embedded": 0,
                "chunks_embedded": 0,
                "errors": errors,
                "manifest": new_manifest,
            }
        client = OpenAI(api_key=settings.openai_api_key)

    chunking_strategy = {
        "type": "static",
        "static": {
            "max_chunk_size_tokens": settings.chunk_size_tokens,
            "chunk_overlap_tokens": settings.chunk_overlap_tokens,
        },
    }

    try:
        vector_store_id = _resolve_vector_store(client, settings)
    except Exception as exc:  # noqa: BLE001 - surface as run error
        errors.append(f"Failed to resolve vector store: {exc}")
        return {
            "vector_store_id": settings.openai_vector_store_id,
            "files_embedded": 0,
            "chunks_embedded": 0,
            "errors": errors,
            "manifest": new_manifest,
        }

    for article, is_update in to_upload:
        article_id = str(article.get("id"))
        content = article.get("markdown") or article.get("body") or ""
        old_file_id = (manifest.get(article_id) or {}).get("openai_file_id")
        path_value = article.get("path")
        try:
            if path_value:
                file_obj = _open_file(Path(path_value))
                uploaded = client.files.create(
                    file=(f"{article.get('slug') or article_id}.md", file_obj),
                    purpose="assistants",
                )
            else:
                uploaded = client.files.create(
                    file=(f"{article.get('slug') or article_id}.md", content.encode("utf-8")),
                    purpose="assistants",
                )
            file_id = uploaded.id
            attached = client.vector_stores.files.create_and_poll(
                vector_store_id=vector_store_id,
                file_id=file_id,
                chunking_strategy=chunking_strategy,
            )
            if getattr(attached, "status", "completed") not in ("completed", None):
                raise RuntimeError(
                    f"vector store attachment status is {attached.status}"
                )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{article_id}: {exc}")
            continue

        if is_update and old_file_id and old_file_id != file_id:
            try:
                client.vector_stores.files.delete(
                    vector_store_id=vector_store_id, file_id=old_file_id
                )
            except Exception:
                pass
            try:
                client.files.delete(file_id=old_file_id)
            except Exception:
                pass

        estimated = estimate_chunks(
            content, settings.chunk_size_tokens, settings.chunk_overlap_tokens
        )
        chunks_embedded += estimated
        files_embedded += 1
        new_manifest[article_id] = {
            "slug": article.get("slug"),
            "html_url": article.get("html_url"),
            "updated_at": article.get("updated_at"),
            "content_hash": compute_hash(content),
            "openai_file_id": file_id,
            "chunk_count": estimated,
            "last_synced_at": datetime.now(timezone.utc).isoformat(),
        }

    return {
        "vector_store_id": vector_store_id,
        "files_embedded": files_embedded,
        "chunks_embedded": chunks_embedded,
        "errors": errors,
        "manifest": new_manifest,
    }
