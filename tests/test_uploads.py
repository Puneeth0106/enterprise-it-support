from concurrent.futures import ThreadPoolExecutor
import asyncio
from io import BytesIO
from types import SimpleNamespace
from threading import Barrier
from unittest.mock import Mock

import pytest
from docx import Document
from fastapi.testclient import TestClient
from fastapi import HTTPException, UploadFile

from app.api import routes
from app.main import app


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    config = routes.settings.model_dump()
    config.update(admin_api_key="test-admin", upload_dir=str(tmp_path / "uploads"),
                  max_upload_bytes=128)
    monkeypatch.setattr(routes, "settings", SimpleNamespace(**config))
    store = Mock(side_effect=lambda docs: [str(i) for i in range(len(docs))])
    monkeypatch.setattr(routes, "add_documents", store)
    # Upload tests do not require app startup or provider credentials.
    return TestClient(app, raise_server_exceptions=False), store, tmp_path / "uploads"


def send(client, body=b"Use the company VPN.", filename="policy.txt", key="test-admin"):
    return client.post("/api/ingest", headers={"x-admin-key": key},
                       files={"file": (filename, body)})


def assert_clean(root):
    assert not root.exists() or not list(root.iterdir())


@pytest.mark.parametrize("filename", ["policy.txt", "policy.md"])
def test_real_text_parsing_and_cleanup(uploads, filename):
    client, store, root = uploads
    response = send(client, filename=filename)
    assert response.status_code == 200
    assert response.json()["chunks"] == 1
    chunks = store.call_args.args[0]
    assert chunks[0].page_content == "Use the company VPN."
    assert chunks[0].metadata["source"] == filename
    assert_clean(root)


def test_real_docx_parsing_and_cleanup(uploads, monkeypatch):
    client, store, root = uploads
    monkeypatch.setattr(routes.settings, "max_upload_bytes", 100_000, raising=False)
    doc = Document()
    doc.add_paragraph("Enroll in company MFA.")
    buf = BytesIO()
    doc.save(buf)
    assert send(client, buf.getvalue(), "mfa.docx").status_code == 200
    assert store.call_args.args[0][0].page_content == "Enroll in company MFA."
    assert_clean(root)


@pytest.mark.parametrize("body,status", [(b"x" * 128, 200), (b"x" * 129, 413)])
def test_upload_size_boundary(uploads, body, status):
    client, store, root = uploads
    assert send(client, body).status_code == status
    assert store.call_count == (status == 200)
    assert_clean(root)


@pytest.mark.parametrize("body", [b"", b" \n\t"])
def test_empty_documents_do_not_reach_provider(uploads, body):
    client, store, root = uploads
    assert send(client, body).status_code == 422
    store.assert_not_called()
    assert_clean(root)


def test_parse_failure_cleans_staging(uploads):
    client, store, root = uploads
    assert send(client, b"not a docx", "broken.docx").status_code == 422
    store.assert_not_called()
    assert_clean(root)


def test_provider_failure_cleans_staging(uploads):
    client, store, root = uploads
    store.side_effect = RuntimeError("provider-private-detail")
    response = send(client)
    assert response.status_code == 502
    assert "provider-private-detail" not in response.text
    assert_clean(root)


@pytest.mark.parametrize("key,filename,status", [
    ("bad-key", "policy.txt", 401), ("test-admin", "policy.exe", 400),
])
def test_rejected_requests_do_not_stage_files(uploads, key, filename, status):
    client, store, root = uploads
    assert send(client, key=key, filename=filename).status_code == status
    store.assert_not_called()
    assert_clean(root)


def test_same_name_concurrent_uploads_are_isolated(uploads, monkeypatch):
    client, store, root = uploads
    original = routes.load_file
    barrier = Barrier(2, timeout=10)
    paths = []

    def load(path):
        paths.append(path)
        barrier.wait()
        return original(path)

    monkeypatch.setattr(routes, "load_file", load)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda body: send(client, body), [b"first", b"second"]))
    assert [r.status_code for r in responses] == [200, 200]
    assert len(set(paths)) == 2
    assert {call.args[0][0].page_content for call in store.call_args_list} == {"first", "second"}
    assert_clean(root)


def test_large_upload_stops_after_bounded_reads_and_closes_input(uploads):
    _, store, root = uploads
    routes.settings.max_upload_bytes = 70_000

    class CountingFile(BytesIO):
        reads = []

        def read(self, size=-1):
            self.reads.append(size)
            return super().read(size)

    stream = CountingFile(b"x" * 300_000)
    upload = UploadFile(filename="large.txt", file=stream)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.ingest(upload, "test-admin"))
    assert exc.value.status_code == 413
    assert stream.reads == [65_536, 65_536]
    assert stream.closed
    store.assert_not_called()
    assert_clean(root)


@pytest.mark.parametrize("filename", ["../../policy.txt", r"C:\private\policy.txt"])
def test_client_paths_become_basename_labels(uploads, filename):
    client, store, root = uploads
    response = send(client, filename=filename)
    assert response.status_code == 200
    assert response.json()["file"] == "policy.txt"
    assert store.call_args.args[0][0].metadata["source"] == "policy.txt"
    assert_clean(root)
