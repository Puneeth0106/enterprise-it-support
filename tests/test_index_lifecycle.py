from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.rag import vectorstore


@pytest.fixture
def pinecone(monkeypatch):
    monkeypatch.setattr(vectorstore.settings, "pinecone_api_key", "offline-test")
    client = Mock()
    client.list_indexes.return_value = [{"name": vectorstore.settings.pinecone_index_name}]
    client.describe_index.return_value = SimpleNamespace(
        dimension=1536, status={"ready": True}
    )
    monkeypatch.setattr(vectorstore, "Pinecone", Mock(return_value=client))
    return client


def test_mismatched_index_is_preserved(pinecone):
    pinecone.describe_index.return_value.dimension = 3072
    # Allow the old deletion loop to finish in the simulated baseline.
    pinecone.list_indexes.side_effect = [pinecone.list_indexes.return_value, [], []]
    with pytest.raises(RuntimeError, match="dimension"):
        vectorstore.ensure_index()
    pinecone.delete_index.assert_not_called()
    pinecone.create_index.assert_not_called()
    pinecone.Index.assert_not_called()


def test_ready_index_is_reused(pinecone):
    assert vectorstore.ensure_index() is pinecone.Index.return_value
    pinecone.create_index.assert_not_called()
    pinecone.delete_index.assert_not_called()


def test_new_index_is_opened_only_after_ready(pinecone, monkeypatch):
    pinecone.list_indexes.return_value = []
    pinecone.describe_index.side_effect = [
        {"dimension": 1536, "status": {"ready": False}},
        {"dimension": 1536, "status": {"ready": True}},
    ]
    monkeypatch.setattr(vectorstore.time, "sleep", Mock())
    assert vectorstore.ensure_index() is pinecone.Index.return_value
    assert pinecone.describe_index.call_count == 2
    pinecone.create_index.assert_called_once()
    pinecone.delete_index.assert_not_called()


def test_pending_index_times_out_without_opening_it(pinecone, monkeypatch):
    pinecone.describe_index.return_value.status["ready"] = False
    ticks = iter([0, 120])
    monkeypatch.setattr(vectorstore.time, "monotonic", lambda: next(ticks))
    with pytest.raises(TimeoutError, match="ready"):
        vectorstore.ensure_index()
    pinecone.Index.assert_not_called()
    pinecone.delete_index.assert_not_called()
