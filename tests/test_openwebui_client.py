import httpx
import pytest

from src.openwebui_client import OpenWebUIClient


def _client() -> OpenWebUIClient:
    return OpenWebUIClient(
        base_url="https://openwebui.example.com",
        api_key="test-key",
        service_user_id="test-user",
    )


def test_wait_for_file_processing_polls_until_completed(monkeypatch):
    client = _client()
    statuses = iter(["pending", "processing", "completed"])

    def get_status(method, url, **kwargs):
        assert method == "GET"
        assert url == "/api/v1/files/file-id"
        return httpx.Response(200, json={"data": {"status": next(statuses)}})

    monkeypatch.setattr(client, "_request_with_retry", get_status)
    monkeypatch.setattr("src.openwebui_client.time.sleep", lambda _: None)

    try:
        client.wait_for_file_processing("file-id", timeout_seconds=5)
    finally:
        client.close()


def test_wait_for_file_processing_raises_with_processing_error(monkeypatch):
    client = _client()

    def get_status(method, url, **kwargs):
        return httpx.Response(
            200,
            json={"data": {"status": "failed", "error": "empty content"}},
        )

    monkeypatch.setattr(client, "_request_with_retry", get_status)

    try:
        with pytest.raises(RuntimeError, match="empty content"):
            client.wait_for_file_processing("file-id", timeout_seconds=5)
    finally:
        client.close()

def _kb_responses(owners: dict[str, int | str | None]):
    """Fake GET /api/v1/knowledge/{id}: owners maps kb_id -> user_id, or status code for errors."""
    def get(url, **kwargs):
        kb_id = url.rsplit("/", 1)[-1]
        value = owners[kb_id]
        request = httpx.Request("GET", f"https://openwebui.example.com{url}")
        if isinstance(value, int):
            return httpx.Response(value, request=request, text="not found")
        return httpx.Response(200, request=request, json={"id": kb_id, "user_id": value})
    return get


def test_verify_service_user_passes_when_owner_matches(monkeypatch):
    client = _client()
    monkeypatch.setattr(client._client, "get", _kb_responses({"kb1": "test-user", "kb2": "test-user"}))
    try:
        client.verify_service_user({"kb1", "kb2"})
    finally:
        client.close()


def test_verify_service_user_raises_on_foreign_owner(monkeypatch):
    client = _client()
    monkeypatch.setattr(client._client, "get", _kb_responses({"kb1": "test-user", "kb2": "someone-else"}))
    try:
        with pytest.raises(ValueError, match="kb2 owned by 'someone-else'"):
            client.verify_service_user({"kb1", "kb2"})
    finally:
        client.close()


def test_verify_service_user_skips_deleted_knowledge_base(monkeypatch):
    client = _client()
    monkeypatch.setattr(client._client, "get", _kb_responses({"kb1": "test-user", "gone": 404}))
    try:
        client.verify_service_user({"kb1", "gone"})
    finally:
        client.close()


def test_verify_service_user_skips_without_recorded_kbs(monkeypatch):
    client = _client()

    def fail(url, **kwargs):
        raise AssertionError("no request expected when no KBs are recorded")

    monkeypatch.setattr(client._client, "get", fail)
    try:
        client.verify_service_user(set())
    finally:
        client.close()
