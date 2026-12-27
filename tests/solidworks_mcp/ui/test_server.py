"""Tests for test ui server."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from solidworks_mcp.ui import server

#: The server only answers to its own names; TestClient's default is "testserver".
BASE_URL = "http://127.0.0.1:8766"


def test_should_log_request_paths() -> None:
    """Test should log request paths."""

    assert server._should_log_request("/api/health") is True
    assert server._should_log_request("/api/ui/state") is True
    assert server._should_log_request("/other") is False


def test_main_invokes_uvicorn(monkeypatch) -> None:
    """Test main invokes uvicorn."""

    called: dict[str, Any] = {}

    def _fake_run(app, host: str, port: int) -> None:
        """Test fake run."""

        called["host"] = host
        called["port"] = port
        called["app"] = app

    monkeypatch.setattr(server.uvicorn, "run", _fake_run)
    server.main()

    assert called["host"] == "127.0.0.1"
    assert called["port"] == 8766
    assert called["app"] is server.app


def test_api_endpoints(monkeypatch) -> None:
    """Test api endpoints."""

    from solidworks_mcp.ui.routers import (
        checkpoint as checkpoint_router,
    )
    from solidworks_mcp.ui.routers import (
        docs as docs_router,
    )
    from solidworks_mcp.ui.routers import (
        llm as llm_router,
    )
    from solidworks_mcp.ui.routers import (
        model as model_router,
    )
    from solidworks_mcp.ui.routers import (
        preview as preview_router,
    )
    from solidworks_mcp.ui.routers import (
        session as session_router,
    )

    async def _a(value: dict[str, Any]) -> dict[str, Any]:
        """Test a."""

        return value

    monkeypatch.setattr(
        session_router, "build_dashboard_state", lambda *a, **k: {"ok": 1}
    )
    monkeypatch.setattr(
        session_router, "build_dashboard_trace_payload", lambda *a, **k: {"trace": 1}
    )
    monkeypatch.setattr(
        session_router, "approve_design_brief", lambda *a, **k: {"approved": 1}
    )
    monkeypatch.setattr(
        session_router, "update_ui_preferences", lambda *a, **k: {"prefs": 1}
    )
    monkeypatch.setattr(
        session_router, "select_workflow_mode", lambda *a, **k: {"workflow": 1}
    )
    monkeypatch.setattr(
        docs_router, "ingest_reference_source", lambda *a, **k: {"ingest": 1}
    )
    monkeypatch.setattr(
        session_router, "accept_family_choice", lambda *a, **k: {"family": 1}
    )
    monkeypatch.setattr(
        session_router, "reconcile_manual_edits", lambda *a, **k: {"reconcile": 1}
    )

    async def _connect(*a, **k):
        """Test connect."""

        return {"connect": 1}

    async def _clarify(*a, **k):
        """Test clarify."""

        return {"clarify": 1}

    async def _inspect(*a, **k):
        """Test inspect."""

        return {"inspect": 1}

    async def _execute(*a, **k):
        """Test execute."""

        return {"execute": 1}

    async def _refresh(*a, **k):
        """Test refresh."""

        return {"refresh": 1}

    monkeypatch.setattr(model_router, "connect_target_model", _connect)
    monkeypatch.setattr(llm_router, "request_clarifications", _clarify)
    monkeypatch.setattr(llm_router, "inspect_family", _inspect)
    monkeypatch.setattr(checkpoint_router, "execute_next_checkpoint", _execute)
    monkeypatch.setattr(preview_router, "refresh_preview", _refresh)

    client = TestClient(server.app, base_url=BASE_URL)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    assert client.get("/api/ui/state").json() == {"ok": 1}
    assert client.get("/api/ui/debug/session").json() == {"trace": 1}

    assert client.post(
        "/api/ui/brief/approve", json={"session_id": "s", "user_goal": "g"}
    ).json() == {"approved": 1}
    assert client.post(
        "/api/ui/preferences/update",
        json={"session_id": "s", "assumptions_text": "a"},
    ).json() == {"prefs": 1}
    assert client.post(
        "/api/ui/workflow/select",
        json={"session_id": "s", "workflow_mode": "new_design"},
    ).json() == {"workflow": 1}
    assert client.post(
        "/api/ui/model/connect",
        json={"session_id": "s", "model_path": "C:/tmp/part.sldprt"},
    ).json() == {"connect": 1}
    assert client.post(
        "/api/ui/rag/ingest",
        json={"session_id": "s", "source_path": "C:/tmp/guide.md"},
    ).json() == {"ingest": 1}
    assert client.post(
        "/api/ui/clarify",
        json={"session_id": "s", "user_goal": "g", "user_answer": "a"},
    ).json() == {"clarify": 1}
    assert client.post(
        "/api/ui/family/inspect", json={"session_id": "s", "user_goal": "g"}
    ).json() == {"inspect": 1}
    assert client.post("/api/ui/family/accept", json={"session_id": "s"}).json() == {
        "family": 1
    }
    assert client.post(
        "/api/ui/checkpoints/execute-next", json={"session_id": "s"}
    ).json() == {"execute": 1}
    assert client.post("/api/ui/preview/refresh", json={"session_id": "s"}).json() == {
        "refresh": 1
    }
    assert client.post(
        "/api/ui/manual-sync/reconcile", json={"session_id": "s"}
    ).json() == {"reconcile": 1}

    viewer = client.get("/api/ui/viewer/prefab-dashboard")
    assert viewer.status_code == 200
    assert "3D Model Viewer" in viewer.text


def test_configure_ui_file_logging_idempotent() -> None:
    """Calling _configure_ui_file_logging a second time returns early (guard branch)."""
    # First call is made at module load time; second call hits the guard.
    server._UI_FILE_SINK_ID = 99  # type: ignore[attr-defined]
    try:
        server._configure_ui_file_logging()  # should be a no-op
    finally:
        server._UI_FILE_SINK_ID = None  # type: ignore[attr-defined]


def test_local_model_probe_endpoint(monkeypatch) -> None:
    """GET /api/ui/local-model/probe returns a JSON probe result."""
    from solidworks_mcp.ui.local_llm import GEMMA_TIERS, LocalModelProbeResult

    spec = GEMMA_TIERS["small"]
    fake_probe = LocalModelProbeResult(
        available=False,
        endpoint="http://127.0.0.1:11434",
        openai_endpoint="http://127.0.0.1:11434/v1",
        tier="small",
        ollama_model=spec.ollama,
        service_model=spec.service,
        label=spec.label,
        vram_gb=0.0,
        ram_gb=8.0,
        pulled_models=[],
        tier_already_pulled=False,
        pull_command="ollama pull gemma4:e2b",
        status_message="Ollama is not running.",
        all_tiers={k: v.label for k, v in GEMMA_TIERS.items()},
    )

    async def _fake_probe(*a, **k):
        """Test fake probe."""

        return fake_probe

    import solidworks_mcp.ui.local_llm as llm_mod

    monkeypatch.setattr(llm_mod, "probe_local_model", _fake_probe)

    client = TestClient(server.app, base_url=BASE_URL)
    resp = client.get("/api/ui/local-model/probe")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is False
    assert data["tier"] == "small"


def test_local_model_pull_endpoint_success(monkeypatch) -> None:
    """POST /api/ui/local-model/pull returns queued=True on success."""
    from solidworks_mcp.ui.local_llm import LocalModelPullResult

    async def _fake_pull(model, endpoint=None):
        """Test fake pull."""

        return LocalModelPullResult(queued=True, model=model)

    import solidworks_mcp.ui.local_llm as llm_mod

    monkeypatch.setattr(llm_mod, "pull_ollama_model", _fake_pull)

    client = TestClient(server.app, base_url=BASE_URL)
    resp = client.post("/api/ui/local-model/pull", json={"model": "gemma4:e2b"})
    assert resp.status_code == 200
    assert resp.json()["queued"] is True


def test_local_model_query_endpoint(monkeypatch) -> None:
    """POST /api/ui/local-model/query returns a LocalAgentResult."""
    from pydantic import BaseModel

    from solidworks_mcp.ui.local_llm import LocalAgentResult, LocalLLMConfig

    class _FreeForm(BaseModel):
        """Test free form."""

        text: str = "SolidWorks answer"

    fake_config = LocalLLMConfig()
    fake_result = LocalAgentResult(success=True, data=_FreeForm(), config=fake_config)

    async def _fake_run(**kwargs):
        """Test fake run."""

        return fake_result

    import solidworks_mcp.ui.local_llm as llm_mod

    monkeypatch.setattr(llm_mod, "run_local_agent", _fake_run)

    client = TestClient(server.app, base_url=BASE_URL)
    resp = client.post(
        "/api/ui/local-model/query",
        json={"prompt": "How do I create a sketch?"},
    )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_local_model_query_endpoint_with_overrides(monkeypatch) -> None:
    """Endpoint applies endpoint and model overrides from payload."""
    from pydantic import BaseModel

    from solidworks_mcp.ui.local_llm import LocalAgentResult, LocalLLMConfig

    class _FreeForm(BaseModel):
        """Test free form."""

        text: str = "ok"

    fake_config = LocalLLMConfig()
    fake_result = LocalAgentResult(success=True, data=_FreeForm(), config=fake_config)

    captured: dict = {}

    async def _fake_run(**kwargs):
        """Test fake run."""

        captured["config"] = kwargs.get("config")
        return fake_result

    import solidworks_mcp.ui.local_llm as llm_mod

    monkeypatch.setattr(llm_mod, "run_local_agent", _fake_run)

    client = TestClient(server.app, base_url=BASE_URL)
    resp = client.post(
        "/api/ui/local-model/query",
        json={
            "prompt": "Test query",
            "endpoint": "http://myhost:11434",
            "model": "gemma4:26b",
        },
    )
    assert resp.status_code == 200
    cfg = captured.get("config")
    assert cfg is not None
    assert cfg.endpoint == "http://myhost:11434"


def test_startup_event_no_knowledge_dir(monkeypatch) -> None:
    """Startup event exits early when the design_knowledge directory doesn't exist."""
    # Using TestClient as context manager triggers lifespan/startup events.
    from pathlib import Path as _Path

    monkeypatch.setattr(_Path, "is_dir", lambda self: False)
    with TestClient(server.app, base_url=BASE_URL):
        pass  # startup ran without error


def test_middleware_logs_non_ui_requests(monkeypatch) -> None:
    """Non-UI paths bypass the logging middleware without error."""
    from solidworks_mcp.ui.routers import session as session_router

    monkeypatch.setattr(
        session_router, "build_dashboard_state", lambda *a, **k: {"ok": 1}
    )
    client = TestClient(server.app, base_url=BASE_URL)
    resp = client.get("/api/ui/state")
    assert resp.status_code == 200


async def test_startup_event_ingests_knowledge(monkeypatch, tmp_path) -> None:
    """Startup event runs full ingest path when design_knowledge dir exists with md files."""
    import solidworks_mcp.agents.vector_rag as vr_mod

    # Track calls
    ingested: list[str] = []
    saved: list[bool] = []

    class _FakeIdx:
        """Test fake idx."""

        chunk_count = 0

        def ingest_text(self, text, source=None, tags=None):
            """Test ingest text."""

            ingested.append(source)
            return 1

        def save(self):
            """Test save."""

            saved.append(True)

        @classmethod
        def load(cls, namespace, rag_dir):
            """Test load."""

            return cls()

    monkeypatch.setattr(vr_mod, "VectorRAGIndex", _FakeIdx)
    await server._startup_ingest_design_knowledge()
    # design_knowledge/solidworks_basics.md should have been ingested
    assert any("solidworks_basics" in (s or "") for s in ingested)
    assert saved


async def test_startup_event_skips_nonempty_index(monkeypatch) -> None:
    """Startup event skips ingest when FAISS index already has chunks."""
    import solidworks_mcp.agents.vector_rag as vr_mod

    ingested: list[str] = []

    class _FakeIdx:
        """Test fake idx."""

        chunk_count = 5  # non-zero → skip

        def ingest_text(self, text, source=None, tags=None):
            """Test ingest text."""

            ingested.append(source)

        def save(self):
            """Test save."""

            pass

        @classmethod
        def load(cls, namespace, rag_dir):
            """Test load."""

            return cls()

    monkeypatch.setattr(vr_mod, "VectorRAGIndex", _FakeIdx)
    await server._startup_ingest_design_knowledge()
    assert not ingested  # debug path taken, no ingest


async def test_startup_event_import_error(monkeypatch) -> None:
    """Startup event swallows ImportError when faiss is unavailable."""
    import solidworks_mcp.agents.vector_rag as vr_mod

    def _raise(*a, **k):
        """Test raise."""

        raise ImportError("no faiss")

    monkeypatch.setattr(
        vr_mod, "VectorRAGIndex", type("X", (), {"load": staticmethod(_raise)})
    )
    # Should not raise
    await server._startup_ingest_design_knowledge()


async def test_startup_event_generic_exception(monkeypatch) -> None:
    """Startup event swallows generic exceptions (non-fatal)."""
    import solidworks_mcp.agents.vector_rag as vr_mod

    def _raise(*a, **k):
        """Test raise."""

        raise RuntimeError("disk full")

    monkeypatch.setattr(
        vr_mod, "VectorRAGIndex", type("X", (), {"load": staticmethod(_raise)})
    )
    await server._startup_ingest_design_knowledge()


def test_middleware_exception_path(monkeypatch) -> None:
    """Middleware exception branch is hit when a route raises inside the logged path."""

    # Mount a route that raises

    @server.app.get("/api/ui/__test_error__")
    async def _error_route():
        """Test error route."""

        raise RuntimeError("intentional middleware test error")

    client = TestClient(server.app, base_url=BASE_URL, raise_server_exceptions=False)
    resp = client.get("/api/ui/__test_error__")
    # The middleware re-raises after logging; TestClient with raise_server_exceptions=False
    # returns 500
    assert resp.status_code == 500


def test_middleware_skips_logging_for_non_ui_path(monkeypatch) -> None:
    """Middleware should return early for paths not starting with /api/ui/. Covers server.py line 227."""
    from fastapi.testclient import TestClient

    @server.app.get("/api/other/endpoint")
    async def _other_route():
        return {"non_ui": True}

    client = TestClient(server.app, base_url=BASE_URL)
    # Path /api/other/endpoint is not /api/health and not /api/ui/...
    # So _should_log_request returns False → line 227 executes
    resp = client.get("/api/other/endpoint")
    assert resp.status_code == 200
    assert resp.json() == {"non_ui": True}


def test_local_model_pull_endpoint_with_endpoint_override(monkeypatch) -> None:
    """Pull endpoint should forward optional endpoint override."""
    import solidworks_mcp.ui.local_llm as llm_mod
    from solidworks_mcp.ui.local_llm import LocalModelPullResult

    captured: dict = {}

    async def _fake_pull(model, endpoint=None):
        captured["endpoint"] = endpoint
        return LocalModelPullResult(queued=True, model=model)

    monkeypatch.setattr(llm_mod, "pull_ollama_model", _fake_pull)

    client = TestClient(server.app, base_url=BASE_URL)
    resp = client.post(
        "/api/ui/local-model/pull",
        json={"model": "gemma4:e2b", "endpoint": "http://myhost:11434"},
    )
    assert resp.status_code == 200
    assert captured["endpoint"] == "http://myhost:11434"


def test_local_model_pull_endpoint_without_endpoint(monkeypatch) -> None:
    """Pull endpoint with no endpoint field should use default (None)."""
    import solidworks_mcp.ui.local_llm as llm_mod
    from solidworks_mcp.ui.local_llm import LocalModelPullResult

    captured: dict = {}

    async def _fake_pull(model, endpoint=None):
        captured["endpoint"] = endpoint
        return LocalModelPullResult(queued=True, model=model)

    monkeypatch.setattr(llm_mod, "pull_ollama_model", _fake_pull)

    client = TestClient(server.app, base_url=BASE_URL)
    resp = client.post("/api/ui/local-model/pull", json={"model": "gemma4:e2b"})
    assert resp.status_code == 200


def test_local_model_query_endpoint_with_local_prefix_model(monkeypatch) -> None:
    """Query endpoint should not prepend 'local:' when model already starts with it."""
    from pydantic import BaseModel as _BaseModel

    import solidworks_mcp.ui.local_llm as llm_mod
    from solidworks_mcp.ui.local_llm import LocalAgentResult, LocalLLMConfig

    class _FreeForm(_BaseModel):
        text: str = "ok"

    captured: dict = {}

    async def _fake_run(**kwargs):
        captured["config"] = kwargs.get("config")
        return LocalAgentResult(success=True, data=_FreeForm(), config=LocalLLMConfig())

    monkeypatch.setattr(llm_mod, "run_local_agent", _fake_run)

    client = TestClient(server.app, base_url=BASE_URL)
    resp = client.post(
        "/api/ui/local-model/query",
        json={"prompt": "hello", "model": "local:gemma4:26b"},
    )
    assert resp.status_code == 200
    cfg = captured.get("config")
    assert cfg is not None
    assert cfg.service_model == "local:gemma4:26b"


def test_configure_ui_file_logging_first_call_creates_sink() -> None:
    """First call to _configure_ui_file_logging with None should add a sink."""
    # Reset the sink ID to simulate first-call scenario in a temp context
    original_sink_id = server._UI_FILE_SINK_ID
    try:
        server._UI_FILE_SINK_ID = None
        # This should execute the sink creation branch
        server._configure_ui_file_logging()
        # After this the ID should be set
        assert server._UI_FILE_SINK_ID is not None
    finally:
        # Clean up - the sink was already created by module import so just restore
        server._UI_FILE_SINK_ID = original_sink_id


@pytest.mark.asyncio
async def test_startup_ingest_skips_an_empty_knowledge_folder(monkeypatch) -> None:
    """No markdown files in design_knowledge -> nothing is indexed."""
    from solidworks_mcp.ui import server as ui_server

    monkeypatch.setattr(ui_server.FilePath, "glob", lambda self, _pattern: iter(()))

    def _no_index(*_a, **_kw):
        raise AssertionError("the RAG index must not be built")

    monkeypatch.setattr("solidworks_mcp.agents.vector_rag.VectorRAGIndex", _no_index)

    assert await ui_server._startup_ingest_design_knowledge() is None


def test_startup_ingest_returns_early_when_no_md_files(monkeypatch, tmp_path):
    """_startup_ingest_design_knowledge should return early when directory has no md files. Covers line 180."""
    from solidworks_mcp.ui import server

    empty_dir = tmp_path / "design_knowledge"
    empty_dir.mkdir()

    mock_dir = MagicMock()
    mock_dir.is_dir = MagicMock(return_value=True)
    mock_dir.glob = MagicMock(return_value=[])  # No .md files → line 180

    with patch.object(server, "FilePath") as mock_fpath:
        mock_instance = MagicMock()
        mock_instance.parent.parent.__truediv__ = MagicMock(return_value=mock_dir)
        mock_fpath.return_value = mock_instance
        server._startup_ingest_design_knowledge()


# ---------------------------------------------------------------------------
# Who may call the API
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/api/health", "/api/ui/state", "/previews/a.png"])
def test_a_foreign_host_is_refused(monkeypatch, path: str) -> None:
    """A page that rebinds its own domain to 127.0.0.1 still sends its own Host."""
    from solidworks_mcp.ui.routers import session as session_router

    called: list[int] = []
    monkeypatch.setattr(
        session_router, "build_dashboard_state", lambda *a, **k: called.append(1) or {}
    )
    client = TestClient(server.app, base_url="http://evil.example:8766")

    resp = client.get(path, headers={"Origin": "http://evil.example:8766"})

    assert resp.status_code == 400
    assert called == []


@pytest.mark.parametrize("host", ["127.0.0.1:8766", "localhost:8766", "localhost"])
def test_this_computers_own_names_are_accepted(host: str) -> None:
    client = TestClient(server.app, base_url=f"http://{host}")

    assert client.get("/api/health").status_code == 200


@pytest.mark.parametrize("origin", ["http://localhost:3000", "https://evil.example"])
def test_no_other_origin_is_allowed_to_call_the_api(origin: str) -> None:
    """No CORS grant, so the browser blocks a page on another origin or port."""
    client = TestClient(server.app, base_url=BASE_URL)

    preflight = client.options(
        "/api/ui/rag/ingest",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    simple = client.get("/api/health", headers={"Origin": origin})

    assert preflight.status_code == 405
    assert "access-control-allow-origin" not in preflight.headers
    assert "access-control-allow-origin" not in simple.headers


@pytest.mark.parametrize("headers", [{}, {"Content-Type": "text/plain"}])
def test_a_body_a_page_can_send_without_a_preflight_is_refused(
    monkeypatch, headers: dict[str, str]
) -> None:
    from solidworks_mcp.ui.routers import session as session_router

    called: list[int] = []
    monkeypatch.setattr(
        session_router, "update_session_notes", lambda *a, **k: called.append(1) or {}
    )
    client = TestClient(server.app, base_url=BASE_URL)

    resp = client.post(
        "/api/ui/notes/update", content=b'{"notes_text": "x"}', headers=headers
    )

    assert resp.status_code == 422
    assert called == []


# ---------------------------------------------------------------------------
# Session ids and namespaces name files
# ---------------------------------------------------------------------------

_POST_ROUTES = [
    ("session", "approve_design_brief", "brief/approve", {}),
    (
        "session",
        "update_ui_preferences",
        "preferences/update",
        {"assumptions_text": "PETG"},
    ),
    (
        "session",
        "select_workflow_mode",
        "workflow/select",
        {"workflow_mode": "new_design"},
    ),
    ("session", "accept_family_choice", "family/accept", {}),
    ("session", "update_session_notes", "notes/update", {}),
    ("session", "save_session_context", "context/save", {}),
    ("session", "load_session_context", "context/load", {}),
    ("session", "reconcile_manual_edits", "manual-sync/reconcile", {}),
    ("model", "connect_target_model", "model/connect", {}),
    ("model", "open_target_model", "model/open", {}),
    ("preview", "refresh_preview", "preview/refresh", {}),
    ("preview", "highlight_feature", "feature/select", {"feature_name": "Boss"}),
    ("llm", "request_clarifications", "clarify", {"user_goal": "a goal"}),
    ("llm", "inspect_family", "family/inspect", {"user_goal": "a goal"}),
    ("llm", "run_go_orchestration", "orchestrate/go", {"user_goal": "a goal"}),
    ("checkpoint", "execute_next_checkpoint", "checkpoints/execute-next", {}),
    ("docs", "fetch_docs_context", "docs/context", {}),
    ("docs", "ingest_reference_source", "rag/ingest", {"source_path": "a.md"}),
]


@pytest.mark.parametrize(("router", "function", "path", "body"), _POST_ROUTES)
def test_every_route_refuses_a_session_id_that_is_a_path(
    monkeypatch, router: str, function: str, path: str, body: dict[str, Any]
) -> None:
    from importlib import import_module

    called: list[str] = []

    def _service(session_id: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        called.append(session_id)
        return {}

    monkeypatch.setattr(
        import_module(f"solidworks_mcp.ui.routers.{router}"), function, _service
    )
    client = TestClient(server.app, base_url=BASE_URL, raise_server_exceptions=False)

    for bad in ("../../escaped", "C:/Users/me/parts", "/tmp/parts"):
        resp = client.post(f"/api/ui/{path}", json={"session_id": bad, **body})
        assert resp.status_code == 422, (path, bad)
    assert called == []


def test_get_routes_refuse_a_session_id_that_is_a_path(monkeypatch) -> None:
    from solidworks_mcp.ui.routers import session as session_router

    called: list[int] = []
    for function in ("build_dashboard_state", "build_dashboard_trace_payload"):
        monkeypatch.setattr(
            session_router, function, lambda *a, **k: called.append(1) or {}
        )
    client = TestClient(server.app, base_url=BASE_URL)

    for path in ("/api/ui/state", "/api/ui/debug/session"):
        resp = client.get(path, params={"session_id": "../../escaped"})
        assert resp.status_code == 422
    assert client.get("/api/ui/viewer/a.b").status_code == 422
    assert called == []


def test_rag_ingest_refuses_a_namespace_that_is_a_path(monkeypatch) -> None:
    from solidworks_mcp.ui.routers import docs as docs_router

    namespaces: list[str] = []
    monkeypatch.setattr(
        docs_router,
        "ingest_reference_source",
        lambda *_a, **k: namespaces.append(k["namespace"]) or {},
    )
    client = TestClient(server.app, base_url=BASE_URL)

    def ingest(namespace: str) -> int:
        body = {"source_path": "a.md", "namespace": namespace}
        return client.post("/api/ui/rag/ingest", json=body).status_code

    assert ingest("../ui_previews/leak") == 422
    assert ingest("C:/Users/me/.claude/settings") == 422
    assert namespaces == []
    assert ingest("my-notes_2") == 200
    assert ingest("  ") == 200  # a cleared box still means the default
    assert namespaces == ["my-notes_2", "engineering-reference"]


# ---------------------------------------------------------------------------
# What the log and the responses may hold
# ---------------------------------------------------------------------------


def test_body_field_names() -> None:
    assert server._body_field_names(b'{"b": "x", "a": {"c": 1}}') == ["a", "b"]
    for body in (b"", b"not-json", b"[1, 2]", b"\xff\xfe"):
        assert server._body_field_names(body) == []


def test_request_log_names_the_fields_and_leaves_out_their_values(monkeypatch) -> None:
    from solidworks_mcp.ui.routers import session as session_router

    monkeypatch.setattr(session_router, "update_session_notes", lambda *a, **k: {})
    monkeypatch.setattr(session_router, "build_dashboard_state", lambda *a, **k: {})
    lines: list[str] = []
    monkeypatch.setattr(
        server.logger,
        "info",
        lambda message, *args: lines.append(message.format(*args)),
    )
    client = TestClient(server.app, base_url=BASE_URL)

    client.post(
        "/api/ui/notes/update",
        json={"session_id": "secret-project", "notes_text": "C:/clients/acme key-123"},
    )
    client.get("/api/ui/state", params={"session_id": "secret-project"})

    log = "\n".join(lines)
    assert '"body_fields": ["notes_text", "session_id"]' in log
    assert '"query_fields": ["session_id"]' in log
    for private in ("secret-project", "acme", "key-123"):
        assert private not in log


def test_tracebacks_do_not_print_variable_values(tmp_path: Path) -> None:
    """Neither the log file nor stderr (which run-ui.ps1 saves) shows a variable."""
    # A file, not "-c": loguru annotates only source lines it can read back.
    probe = tmp_path / "probe.py"
    probe.write_text(
        """
from loguru import logger

import solidworks_mcp.ui.server


def call(api_key):
    raise RuntimeError("[ui.test] failed for " + str(len(api_key)))


try:
    call("-".join(["FAKE", "KEY", "PROBE"]))
except RuntimeError:
    logger.exception("[ui.test] call failed")
logger.complete()
""",
        encoding="utf-8",
    )
    done = subprocess.run(
        [sys.executable, str(probe)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=True,
    )
    log = (tmp_path / server.UI_HTTP_LOG_FILE).read_text(encoding="utf-8")

    # On a CI server loguru colours stderr, which splits the text it prints.
    plain = re.sub(r"\x1b\[[0-9;]*m", "", done.stderr)
    for output in (log, plain):
        assert "[ui.test] call failed" in output
        assert "RuntimeError: [ui.test] failed for 14" in output
        assert "FAKE-KEY-PROBE" not in output


def test_file_logging_keeps_sinks_the_host_program_chose(monkeypatch) -> None:
    """loguru's own sink may be gone already; then only the file sink is added."""
    added: list[dict[str, Any]] = []
    fake = MagicMock()
    fake.remove.side_effect = ValueError("There is no existing handler with id 0")
    fake.add.side_effect = lambda sink, **options: added.append(options) or 7
    monkeypatch.setattr(server, "logger", fake)
    monkeypatch.setattr(server, "_UI_FILE_SINK_ID", None)

    server._configure_ui_file_logging()

    assert server._UI_FILE_SINK_ID == 7
    assert [options["diagnose"] for options in added] == [False]


def test_local_model_query_does_not_return_the_key(monkeypatch) -> None:
    import solidworks_mcp.ui.local_llm as llm_mod

    keys: list[str] = []

    async def _fake_run(**kwargs: Any) -> Any:
        keys.append(kwargs["config"].api_key)
        return llm_mod.LocalAgentResult(
            success=True, data={"text": "ok"}, config=kwargs["config"]
        )

    monkeypatch.setattr(llm_mod, "run_local_agent", _fake_run)
    monkeypatch.setenv("LOCAL_OPENAI_API_KEY", "FAKE-LOCAL-KEY")
    client = TestClient(server.app, base_url=BASE_URL)

    resp = client.post(
        "/api/ui/local-model/query",
        json={"prompt": "hello", "endpoint": "http://myhost:11434"},
    )

    assert resp.status_code == 200
    assert resp.json()["config"]["endpoint"] == "http://myhost:11434"
    assert keys == ["FAKE-LOCAL-KEY"]  # still used for the call itself
    assert "FAKE-LOCAL-KEY" not in resp.text
