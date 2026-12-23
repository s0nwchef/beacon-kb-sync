"""Environment-based settings for the beacon-kb-sync pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _get_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    """Runtime settings loaded from environment variables (and `.env`)."""

    gemini_api_key: str | None = None
    gemini_store_name: str | None = None
    gemini_store_display_name: str = "beacon-kb-store"
    gemini_model: str = "gemini-3.5-flash-lite"
    max_articles: int = 50
    include_query: str = "youtube"
    output_dir: Path = Path("data/articles")
    state_file: Path = Path("state/manifest.json")
    log_file: Path = Path("logs/last_run.json")
    dry_run: bool = False
    chunk_size_tokens: int = 400
    chunk_overlap_tokens: int = 80
    zendesk_base_url: str = "https://support.optisigns.com"

    @property
    def base_url(self) -> str:
        return self.zendesk_base_url

    @classmethod
    def from_env(cls) -> "Settings":
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except ImportError:
            pass

        api_key = (
            os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or os.getenv("API_KEY")
            or ""
        ).strip() or None
        store_name = (os.getenv("GEMINI_FILE_SEARCH_STORE_NAME") or "").strip() or None
        store_display_name = (
            os.getenv("GEMINI_STORE_DISPLAY_NAME") or "beacon-kb-store"
        ).strip() or "beacon-kb-store"
        gemini_model = (os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
        include_query = (os.getenv("INCLUDE_QUERY") or "youtube").strip()

        return cls(
            gemini_api_key=api_key,
            gemini_store_name=store_name,
            gemini_store_display_name=store_display_name,
            gemini_model=gemini_model or "gemini-3.5-flash-lite",
            max_articles=max(0, _get_int("MAX_ARTICLES", 50)),
            include_query=include_query,
            output_dir=Path(os.getenv("OUTPUT_DIR") or "data/articles"),
            state_file=Path(os.getenv("STATE_FILE") or "state/manifest.json"),
            log_file=Path(os.getenv("LOG_FILE") or "logs/last_run.json"),
            dry_run=_get_bool("DRY_RUN", False),
            chunk_size_tokens=_get_int("CHUNK_SIZE_TOKENS", 400),
            chunk_overlap_tokens=_get_int("CHUNK_OVERLAP_TOKENS", 80),
            zendesk_base_url=(
                os.getenv("ZENDESK_BASE_URL") or "https://support.optisigns.com"
            ).strip().rstrip("/")
            or "https://support.optisigns.com",
        )


def load_settings() -> Settings:
    """Load settings from the environment (with `.env` support)."""
    return Settings.from_env()
