"""CLI entrypoint: scrape -> delta -> upload -> save manifest -> log."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone

from src.config import Settings
from src.scraper import fetch_articles, save_articles
from src.state import compute_delta, load_manifest, save_manifest
from src.uploader import sync_to_vector_store


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Beacon KB Sync pipeline")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run scrape + delta detection without calling OpenAI",
    )
    parser.add_argument(
        "--max-articles",
        type=int,
        default=None,
        help="Max articles to scrape (0 = all; overrides MAX_ARTICLES env)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    started = time.monotonic()
    args = parse_args(argv)
    settings = Settings.from_env()

    if args.dry_run:
        settings.dry_run = True
    if args.max_articles is not None:
        settings.max_articles = max(0, args.max_articles)

    errors: list[str] = []
    total_scraped = 0
    added: list[dict] = []
    updated: list[dict] = []
    skipped: list[dict] = []
    result: dict = {
        "vector_store_id": settings.openai_vector_store_id,
        "files_embedded": 0,
        "chunks_embedded": 0,
        "errors": [],
        "manifest": {},
    }

    try:
        raw_articles = fetch_articles(
            max_articles=settings.max_articles,
            include_query=settings.include_query,
            base_url=settings.zendesk_base_url,
        )
        total_scraped = len(raw_articles)
        saved = save_articles(raw_articles, settings.output_dir)
        manifest = load_manifest(settings.state_file)
        added, updated, skipped = compute_delta(saved, manifest)
        result = sync_to_vector_store(added, updated, manifest, settings)
        errors.extend(result.get("errors") or [])
        save_manifest(settings.state_file, result.get("manifest") or manifest)
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc))

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dry_run": settings.dry_run,
        "total_scraped": total_scraped,
        "added": len(added),
        "updated": len(updated),
        "skipped": len(skipped),
        "errors": errors,
        "vector_store_id": result.get("vector_store_id"),
        "files_embedded": result.get("files_embedded", 0),
        "chunks_embedded": result.get("chunks_embedded", 0),
        "duration_seconds": round(time.monotonic() - started, 3),
    }

    try:
        settings.log_file.parent.mkdir(parents=True, exist_ok=True)
        settings.log_file.write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        print(f"warning: could not write log file: {exc}", file=sys.stderr)

    print(json.dumps(summary, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
