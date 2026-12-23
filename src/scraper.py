"""Zendesk Help Center scraper and HTML -> Markdown conversion."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify

_STRIPPED_TAGS = (
    "script",
    "style",
    "nav",
    "header",
    "footer",
    "noscript",
    "iframe",
    "svg",
    "form",
    "button",
)


def slugify(text: str) -> str:
    """Convert arbitrary text into a safe, filesystem-friendly slug."""
    if not text:
        return "article"
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = ascii_text.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    return slug or "article"


def html_to_markdown(html: str) -> str:
    """Convert article HTML to clean Markdown.

    Preserves headings, relative links, fenced code blocks and lists while
    stripping script/style/nav/header/footer and obvious ad containers.
    """
    if not html or not html.strip():
        return ""

    soup = BeautifulSoup(html, "html.parser")

    for tag in soup(_STRIPPED_TAGS):
        tag.decompose()

    for tag in soup.find_all(True):
        class_attr = " ".join(tag.get("class") or []).lower()
        id_attr = (tag.get("id") or "").lower()
        haystack = f"{class_attr} {id_attr}"
        if any(
            marker in haystack
            for marker in ("advert", "ad-", "ads-", "promo", "banner-ad", "sponsored")
        ):
            tag.decompose()

    scope = soup.body or soup

    for pre in scope.find_all("pre"):
        code = pre.find("code")
        raw = (code.get_text() if code else pre.get_text()).strip("\n")
        lang = ""
        container = code if code else pre
        classes = container.get("class") or []
        for cls in classes:
            if isinstance(cls, str) and cls.startswith("language-"):
                lang = cls[len("language-") :]
                break
        placeholder = f"```{lang}\n{raw}\n```"
        pre.replace_with(BeautifulSoup(placeholder, "html.parser"))

    for anchor in scope.find_all("a"):
        href = anchor.get("href")
        if href and not href.startswith(("http://", "https://", "mailto:", "#")):
            anchor["href"] = urljoin("https://support.optisigns.com/", href)

    markup = str(scope)
    markdown = markdownify(markup, heading_style="ATX", bullets="-")

    markdown = re.sub(r"\n{3,}", "\n\n", markdown)
    lines = [line.rstrip() for line in markdown.strip("\n").splitlines()]
    return "\n".join(lines).strip()


def format_article_markdown(article: dict) -> str:
    """Format one article dict into the canonical Markdown file content."""
    title = (article.get("title") or "Untitled").strip()
    html_url = article.get("html_url") or ""
    article_id = article.get("id", "")
    updated_at = article.get("updated_at") or ""

    body = article.get("markdown")
    if body is None:
        body = html_to_markdown(article.get("body") or "")
    body = body.strip()

    header = (
        f"# {title}\n"
        f"\n"
        f"Article URL: {html_url}\n"
        f"Article ID: {article_id}\n"
        f"Updated At: {updated_at}\n"
        f"\n"
        f"---\n"
    )
    if body:
        return f"{header}\n{body}\n"
    return f"{header}\n"


def _is_draft(article: dict) -> bool:
    return bool(article.get("draft"))


def _article_key(article: dict) -> str:
    return str(article.get("id") or article.get("html_url") or slugify(article.get("title") or "article"))


def fetch_articles(
    max_articles: int = 50,
    include_query: str = "youtube",
    base_url: str = "https://support.optisigns.com",
) -> list[dict]:
    """Fetch non-draft Zendesk articles, guaranteeing `include_query` matches.

    When `max_articles > 0`, matching articles from the Zendesk search API are
    merged in (deduplicated by `id`), and the combined total is capped at
    `max_articles` while keeping the search matches.
    """
    base = base_url.rstrip("/")
    session = requests.Session()
    session.headers.update({"User-Agent": "beacon-kb-sync/1.0"})

    def _get_json(url: str, params: dict | None = None) -> dict:
        response = session.get(url, params=params, timeout=30)
        response.raise_for_status()
        return response.json()

    if max_articles == 0:
        articles: list[dict] = []
        seen: set[str] = set()
        next_url: str | None = f"{base}/api/v2/help_center/en-us/articles.json"
        while next_url:
            payload = _get_json(next_url)
            for article in payload.get("articles", []):
                if _is_draft(article):
                    continue
                key = _article_key(article)
                if key in seen:
                    continue
                seen.add(key)
                articles.append(article)
            next_url = payload.get("next_page")
        return articles

    search_articles: list[dict] = []
    if include_query:
        search_payload = _get_json(
            f"{base}/api/v2/help_center/articles/search.json",
            params={"query": include_query, "locale": "en-us"},
        )
        search_articles = [
            a for a in search_payload.get("results", []) if not _is_draft(a)
        ]
        search_articles = search_articles[:max_articles]

    remaining = max(0, max_articles - len(search_articles))
    listed: list[dict] = []
    if remaining > 0:
        payload = _get_json(
            f"{base}/api/v2/help_center/en-us/articles.json",
            params={"per_page": remaining},
        )
        listed = [a for a in payload.get("articles", []) if not _is_draft(a)]

    merged: list[dict] = []
    seen_ids: set[str] = set()
    for article in search_articles + listed:
        key = _article_key(article)
        if key in seen_ids:
            continue
        seen_ids.add(key)
        merged.append(article)

    if len(merged) > max_articles and search_articles:
        search_ids = {_article_key(a) for a in search_articles}
        kept = [a for a in merged if _article_key(a) in search_ids]
        rest = [a for a in merged if _article_key(a) not in search_ids]
        slots = max(0, max_articles - len(kept))
        merged = kept + rest[:slots]

    return merged[:max_articles]


def save_articles(articles: list[dict], output_dir: Path) -> list[dict]:
    """Write each article as `<slug>.md`, guaranteeing unique filenames.

    Attaches `slug`, `path` and `markdown` to each returned item.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    used: set[str] = set()
    saved: list[dict] = []

    for article in articles:
        base_slug = slugify(article.get("title") or "article")
        slug = base_slug
        suffix = 2
        while slug in used:
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        used.add(slug)
        markdown = format_article_markdown(article)
        path = output_dir / f"{slug}.md"
        path.write_text(markdown, encoding="utf-8")
        item = dict(article)
        item["slug"] = slug
        item["path"] = path
        item["markdown"] = markdown
        saved.append(item)

    return saved
