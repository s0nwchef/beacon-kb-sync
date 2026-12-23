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
        gemini_store_name=None,
        chunk_size_tokens=800,
        chunk_overlap_tokens=200,
    )
    result = sync_to_vector_store([], [], {}, settings, client=client)
    client.assert_not_called()
    assert result["files_embedded"] == 0
    assert result["chunks_embedded"] == 0


def test_uploads_only_delta_with_chunking_config_and_cleans_old_doc():
    client = MagicMock()
    client.file_search_stores.list.return_value = SimpleNamespace(
        data=[SimpleNamespace(name="fileSearchStores/kb", display_name="kb")]
    )
    client.file_search_stores.upload_to_file_search_store.side_effect = [
        SimpleNamespace(done=True, response=SimpleNamespace(document_name="doc_1")),
        SimpleNamespace(done=True, response=SimpleNamespace(document_name="doc_2")),
    ]
    settings = SimpleNamespace(
        dry_run=False,
        gemini_api_key="test",
        gemini_store_name=None,
        gemini_store_display_name="kb",
        chunk_size_tokens=800,
        chunk_overlap_tokens=200,
    )
    added = [{"id": "1", "slug": "one", "markdown": "one body"}]
    updated = [{"id": "2", "slug": "two", "markdown": "two body"}]
    manifest = {"2": {"remote_file_id": "doc_old"}}

    result = sync_to_vector_store(added, updated, manifest, settings, client=client)

    assert client.file_search_stores.upload_to_file_search_store.call_count == 2
    for call in client.file_search_stores.upload_to_file_search_store.call_args_list:
        assert call.kwargs["file_search_store_name"] == "fileSearchStores/kb"
        assert call.kwargs["config"]["chunking_config"] == {
            "white_space_config": {
                "max_tokens_per_chunk": 800,
                "max_overlap_tokens": 200,
            }
        }
    client.file_search_stores.documents.delete.assert_called_once_with(
        name="doc_old", config={"force": True}
    )
    assert result["files_embedded"] == 2
    assert result["chunks_embedded"] >= 2
    assert result["manifest"]["1"]["remote_file_id"] == "doc_1"
    assert result["manifest"]["2"]["remote_file_id"] == "doc_2"


def test_failed_operation_records_error_without_updating_manifest():
    client = MagicMock()
    client.file_search_stores.list.return_value = SimpleNamespace(data=[
        SimpleNamespace(name="fileSearchStores/kb", display_name="kb")
    ])
    client.file_search_stores.upload_to_file_search_store.return_value = SimpleNamespace(
        done=True, error=SimpleNamespace(message="upload failed")
    )
    settings = SimpleNamespace(
        dry_run=False,
        gemini_api_key="test",
        gemini_store_name="fileSearchStores/kb",
        gemini_store_display_name="kb",
        chunk_size_tokens=800,
        chunk_overlap_tokens=200,
    )
    manifest = {"1": {"remote_file_id": "old_doc"}}
    added = [{"id": "1", "slug": "one", "markdown": "one body"}]

    result = sync_to_vector_store(added, [], manifest, settings, client=client)

    assert result["errors"]
    assert "failed" in result["errors"][0]
    assert result["manifest"] == manifest
    assert result["files_embedded"] == 0
