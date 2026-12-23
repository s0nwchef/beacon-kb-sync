"""Gemini File Search Store uploader with dry-run support."""

from __future__ import annotations

import math
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from src.config import Settings
from src.state import compute_hash


def estimate_chunks(
    text: str, chunk_size_tokens: int = 800, chunk_overlap_tokens: int = 200
) -> int:
    """Estimate chunk count: `ceil(tokens / (size - overlap))`.

    Uses a rough ~4 chars/token heuristic so logs always report chunks even
    without calling Gemini.
    """
    if not text:
        return 0
    size = max(1, int(chunk_size_tokens))
    overlap = max(0, int(chunk_overlap_tokens))
    stride = max(1, size - overlap)
    tokens = max(1, math.ceil(len(text) / 4))
    return max(1, math.ceil(tokens / stride))


def _resolve_store(client, settings: Settings) -> str:
    """Return an existing Gemini File Search Store name or create it."""
    if settings.gemini_store_name:
        return settings.gemini_store_name

    display_name = settings.gemini_store_display_name or "beacon-kb-store"
    try:
        listing = client.file_search_stores.list()
        stores = getattr(listing, "data", None)
        if stores is None:
            stores = listing
        for store in stores:
            if getattr(store, "display_name", None) == display_name:
                return store.name
    except Exception:
        pass

    created = client.file_search_stores.create(
        config={"display_name": display_name}
    )
    return created.name


def sync_to_vector_store(
    added: list[dict],
    updated: list[dict],
    manifest: dict[str, dict],
    settings: Settings,
    client=None,
) -> dict:
    """Upload added/updated articles to the Gemini File Search Store.

    Returns `{"vector_store_id", "files_embedded", "chunks_embedded",
    "errors", "manifest"}`. Makes zero Gemini calls when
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
            article_id = str(article.get("id"))
            chunk_count = estimate_chunks(
                content, settings.chunk_size_tokens, settings.chunk_overlap_tokens
            )
            chunks_embedded += chunk_count
            old_entry = manifest.get(article_id) or {}
            new_manifest[article_id] = {
                "slug": article.get("slug"),
                "html_url": article.get("html_url"),
                "updated_at": article.get("updated_at"),
                "content_hash": compute_hash(content),
                "remote_file_id": old_entry.get("remote_file_id")
                or old_entry.get("openai_file_id"),
                "chunk_count": chunk_count,
                "last_synced_at": datetime.now(timezone.utc).isoformat(),
            }
        return {
            "vector_store_id": settings.gemini_store_name,
            "files_embedded": 0,
            "chunks_embedded": chunks_embedded,
            "errors": errors,
            "manifest": new_manifest,
        }

    if client is None:
        from google import genai

        if not settings.gemini_api_key:
            message = "GEMINI_API_KEY/GOOGLE_API_KEY/API_KEY is not set and dry_run is false"
            errors.append(message)
            return {
                "vector_store_id": settings.gemini_store_name,
                "files_embedded": 0,
                "chunks_embedded": 0,
                "errors": errors,
                "manifest": new_manifest,
            }
        client = genai.Client(api_key=settings.gemini_api_key)

    try:
        store_name = _resolve_store(client, settings)
    except Exception as exc:  # noqa: BLE001 - surface as run error
        errors.append(f"Failed to resolve File Search Store: {exc}")
        return {
            "vector_store_id": settings.gemini_store_name,
            "files_embedded": 0,
            "chunks_embedded": 0,
            "errors": errors,
            "manifest": new_manifest,
        }

    delay = float(os.getenv("UPLOAD_DELAY_SECONDS", "0.0"))
    uploaded_count = 0
    for article, is_update in to_upload:
        article_id = str(article.get("id"))
        content = article.get("markdown") or article.get("body") or ""
        slug = article.get("slug") or article_id
        temp_path: Path | None = None
        try:
            path_value = article.get("path")
            file_path = Path(path_value).expanduser() if path_value else None
            if file_path is None or not file_path.is_file():
                temp = tempfile.NamedTemporaryFile(
                    mode="w", suffix=".md", encoding="utf-8", delete=False
                )
                temp.write(content)
                temp.close()
                temp_path = Path(temp.name)
                file_path = temp_path

            operation = client.file_search_stores.upload_to_file_search_store(
                file=str(file_path),
                file_search_store_name=store_name,
                config={
                    "display_name": f"{slug}.md",
                    "chunking_config": {
                        "white_space_config": {
                            "max_tokens_per_chunk": settings.chunk_size_tokens,
                            "max_overlap_tokens": settings.chunk_overlap_tokens,
                        }
                    },
                },
            )
            while not getattr(operation, "done", True):
                time.sleep(2)
                operation = client.operations.get(operation)

            operation_error = getattr(operation, "error", None)
            if operation_error:
                errors.append(f"{article_id}: {operation_error}")
                continue
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{article_id}: {exc}")
            continue
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink()
                except OSError:
                    pass

        if is_update:
            old_entry = manifest.get(article_id) or {}
            old_doc = old_entry.get("remote_file_id") or old_entry.get("openai_file_id")
            if old_doc:
                try:
                    client.file_search_stores.documents.delete(
                        name=old_doc, config={"force": True}
                    )
                except Exception:
                    pass

        response = getattr(operation, "response", None)
        remote_file_id = getattr(response, "document_name", None)
        estimated = estimate_chunks(
            content, settings.chunk_size_tokens, settings.chunk_overlap_tokens
        )
        chunks_embedded += estimated
        files_embedded += 1
        uploaded_count += 1
        new_manifest[article_id] = {
            "slug": article.get("slug"),
            "html_url": article.get("html_url"),
            "updated_at": article.get("updated_at"),
            "content_hash": compute_hash(content),
            "remote_file_id": remote_file_id,
            "chunk_count": estimated,
            "last_synced_at": datetime.now(timezone.utc).isoformat(),
        }

        if delay > 0 and uploaded_count > 0:
            if uploaded_count < len(to_upload):
                time.sleep(delay)

    return {
        "vector_store_id": store_name,
        "files_embedded": files_embedded,
        "chunks_embedded": chunks_embedded,
        "errors": errors,
        "manifest": new_manifest,
    }
