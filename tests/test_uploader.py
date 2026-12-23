from types import SimpleNamespace
from unittest.mock import MagicMock

from src.uploader import estimate_chunks, sync_to_vector_store


def test_estimate_chunks_empty_short_and_overlapping():
    assert estimate_chunks("") == 0
    assert estimate_chunks("short", chunk_size_tokens=10, chunk_overlap_tokens=2) == 1
    assert estimate_chunks("a" * 80, chunk_size_tokens=10, chunk_overlap_tokens=2) == 3


def test_dry_run_makes_no_client_calls():
    client = MagicMock()
    settings = SimpleNamespace(
        dry_run=True,
        openai_vector_store_id=None,
        chunk_size_tokens=800,
        chunk_overlap_tokens=200,
    )
    result = sync_to_vector_store([], [], {}, settings, client=client)
    client.assert_not_called()
    assert result["files_embedded"] == 0
    assert result["chunks_embedded"] == 0


def test_uploads_only_delta_uses_static_chunks_and_cleans_replaced_file():
    client = MagicMock()
    client.vector_stores.list.return_value = SimpleNamespace(data=[SimpleNamespace(id="vs_1", name="kb")])
    client.files.create.side_effect = [
        SimpleNamespace(id="file_1"),
        SimpleNamespace(id="file_2"),
    ]
    client.vector_stores.files.create_and_poll.return_value = SimpleNamespace(
        id="attached", status="completed"
    )
    settings = SimpleNamespace(
        dry_run=False,
        openai_api_key="test",
        openai_vector_store_id="vs_1",
        openai_vector_store_name="kb",
        chunk_size_tokens=800,
        chunk_overlap_tokens=200,
    )
    added = [{"id": "1", "slug": "one", "markdown": "one body"}]
    updated = [{"id": "2", "slug": "two", "markdown": "two body"}]
    manifest = {"2": {"openai_file_id": "file_old"}}

    result = sync_to_vector_store(added, updated, manifest, settings, client=client)

    assert client.files.create.call_count == 2
    assert client.vector_stores.files.create_and_poll.call_count == 2
    for call in client.vector_stores.files.create_and_poll.call_args_list:
        assert call.kwargs["chunking_strategy"] == {
            "type": "static",
            "static": {"max_chunk_size_tokens": 800, "chunk_overlap_tokens": 200},
        }
    client.files.delete.assert_called_once_with(file_id="file_old")
    assert result["files_embedded"] == 2
    assert result["chunks_embedded"] >= 2
    assert result["manifest"]["1"]["openai_file_id"] == "file_1"
    assert result["manifest"]["2"]["openai_file_id"] == "file_2"


def test_failed_attachment_records_error_without_updating_manifest():
    client = MagicMock()
    client.files.create.return_value = SimpleNamespace(id="file_failed")
    client.vector_stores.files.create_and_poll.return_value = SimpleNamespace(
        id="attached", status="failed"
    )
    settings = SimpleNamespace(
        dry_run=False,
        openai_api_key="test",
        openai_vector_store_id="vs_1",
        openai_vector_store_name="kb",
        chunk_size_tokens=800,
        chunk_overlap_tokens=200,
    )
    manifest = {"1": {"openai_file_id": "old_file"}}
    added = [{"id": "1", "slug": "one", "markdown": "one body"}]

    result = sync_to_vector_store(added, [], manifest, settings, client=client)

    assert result["errors"]
    assert "failed" in result["errors"][0]
    assert result["manifest"] == manifest
    assert result["files_embedded"] == 0
