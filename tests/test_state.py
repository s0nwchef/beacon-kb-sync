from src.state import compute_delta, compute_hash, load_manifest, save_manifest


def test_compute_hash_is_deterministic_and_sensitive():
    assert compute_hash("same") == compute_hash("same")
    assert compute_hash("same") != compute_hash("changed")


def test_manifest_missing_file_and_roundtrip(tmp_path):
    state_file = tmp_path / "manifest.json"
    assert load_manifest(state_file) == {}
    manifest = {"1": {"slug": "one", "content_hash": "abc"}}
    save_manifest(state_file, manifest)
    assert load_manifest(state_file) == manifest


def test_compute_delta_classifies_added_updated_and_skipped():
    manifest = {
        "2": {"content_hash": compute_hash("old")},
        "3": {"content_hash": compute_hash("same")},
    }
    articles = [
        {"id": "1", "markdown": "new"},
        {"id": "2", "markdown": "new"},
        {"id": "3", "markdown": "same"},
    ]
    added, updated, skipped = compute_delta(articles, manifest)
    assert [item["id"] for item in added] == ["1"]
    assert [item["id"] for item in updated] == ["2"]
    assert [item["id"] for item in skipped] == ["3"]
