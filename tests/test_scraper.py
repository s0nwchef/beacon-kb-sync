from pathlib import Path

from src.scraper import (
    format_article_markdown,
    html_to_markdown,
    save_articles,
    slugify,
)


def test_slugify_normalizes_text_and_uses_fallback():
    assert slugify("  Hello, WORLD!  ") == "hello-world"
    assert slugify("!!!")
    assert slugify("")


def test_html_to_markdown_preserves_content_and_removes_chrome():
    html = """
    <nav>Navigation noise</nav><h2>Setup</h2>
    <p>See <a href="/guide/next">the next guide</a>.</p>
    <pre><code>print("hello")</code></pre>
    <ul><li>First</li><li>Second</li></ul>
    <script>bad()</script><style>.hidden {}</style><footer>Footer noise</footer>
    """
    markdown = html_to_markdown(html)
    assert "## Setup" in markdown
    assert "/guide/next" in markdown
    assert "```" in markdown and 'print("hello")' in markdown
    assert "First" in markdown and "Second" in markdown
    for removed in ("Navigation noise", "bad()", ".hidden", "Footer noise"):
        assert removed not in markdown


def test_format_article_markdown_includes_metadata():
    result = format_article_markdown({
        "id": 42, "title": "A title", "html_url": "https://example.test/a",
        "updated_at": "2026-01-02", "body": "<p>Body</p>",
    })
    assert "# A title" in result
    assert "Article URL: https://example.test/a" in result
    assert "Article ID: 42" in result
    assert "Updated At: 2026-01-02" in result


def test_save_articles_writes_unique_slug_files(tmp_path: Path):
    articles = [
        {"id": 1, "title": "Same title", "html_url": "u1", "updated_at": "t", "body": "one"},
        {"id": 2, "title": "Same title", "html_url": "u2", "updated_at": "t", "body": "two"},
    ]
    saved = save_articles(articles, tmp_path)
    assert len(saved) == 2
    paths = [Path(article["path"]) for article in saved]
    assert len({path.name for path in paths}) == 2
    assert all(path.exists() and path.parent == tmp_path for path in paths)
    assert all(path.suffix == ".md" for path in paths)
