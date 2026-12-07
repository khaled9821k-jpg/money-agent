import sqlite3
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from google.genai.errors import APIError
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

import src.agent.execution as execution
import src.agent.llm as llm
import src.dashboard as dashboard
import src.db.schema as schema
from src.agent.core import AgentCore
from src.agent.tools import HTTPTool
from src.approval.gate import ApprovalGate
from src.db.ledger import Ledger


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "dashboard.db")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("DASHBOARD_ACCESS_CODE", raising=False)
    with TestClient(
        dashboard.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1234)
    ) as test_client:
        login = test_client.post(
            "/api/login", headers={"Origin": "http://127.0.0.1:8000"},
            json={"code": dashboard.app.state.access_code},
        )
        assert login.status_code == 200
        test_client.headers["X-Dashboard-Session"] = login.json()["session_token"]
        yield test_client


@pytest.fixture
def headers(client):
    token = client.get("/api/session").json()["csrf_token"]
    return {"Origin": "http://127.0.0.1:8000", "X-CSRF-Token": token}


def plan_data(path):
    return {
        "domain": "templates",
        "title": "A test plan",
        "description": "Create a template",
        "estimated_cost": 2,
        "estimated_revenue": 20,
        "reasoning": "Estimated sales are uncertain.",
        "actions": [
            {
                "step_number": 1, "action_type": "write", "description": "Append a draft",
                "tool_name": "file",
                "tool_input": {"operation": "append", "path": str(path), "content": "draft"},
                "estimated_cost": 2,
                "cost_justification": {
                    "expense": "One print proof",
                    "amount_basis": "1 proof at $2",
                    "necessity": "A printed proof is required to inspect the physical layout.",
                    "free_alternative": "A screen preview cannot show the paper finish.",
                },
            },
            {
                "step_number": 2, "action_type": "write", "description": "Prepare follow-up",
                "tool_name": "file",
                "tool_input": {"operation": "write", "path": str(path), "content": "follow-up"},
                "estimated_cost": 0,
            },
        ],
    }


def generate(client, headers, monkeypatch, tmp_path):
    planner = MagicMock()
    planner.generate_plan.return_value = plan_data("draft.txt")
    monkeypatch.setattr(dashboard, "Planner", lambda: planner)
    response = client.post("/api/plans", headers=headers, json={})
    assert response.status_code == 200
    planner.generate_plan.assert_called_once_with(dashboard.DEFAULT_GOAL)
    return client.get("/api/state").json()["pending"]


def test_dashboard_generation_uses_gemini_fallback(client, headers, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "gemini-2.5-flash")
    monkeypatch.setattr(llm.time, "sleep", MagicMock())
    fake = MagicMock()
    fake.models.generate_content.side_effect = [
        APIError(503, {"error": {"status": "UNAVAILABLE"}}),
        APIError(503, {"error": {"status": "UNAVAILABLE"}}),
        MagicMock(text=json.dumps(plan_data("draft.txt"))),
    ]
    monkeypatch.setattr("google.genai.Client", lambda **kwargs: fake)
    response = client.post("/api/plans", headers=headers, json={"goal": "Build an accessible store guide"})
    assert response.status_code == 200
    assert len(client.get("/api/state").json()["pending"]) == 2
    assert not (tmp_path / "outputs" / "draft.txt").exists()
    assert fake.models.generate_content.call_args.kwargs["model"] == "gemini-2.5-flash"
    assert "Goal: Build an accessible store guide" in fake.models.generate_content.call_args.kwargs["contents"]


@pytest.mark.parametrize("body,expected", [
    ({}, dashboard.DEFAULT_GOAL),
    ({"goal": ""}, dashboard.DEFAULT_GOAL),
    ({"goal": "  \n  "}, dashboard.DEFAULT_GOAL),
    ({"goal": "  Create a local marketing guide  "}, "Create a local marketing guide"),
])
def test_dashboard_passes_goal_or_default(client, headers, monkeypatch, body, expected):
    planner = MagicMock()
    planner.generate_plan.return_value = plan_data("draft.txt")
    monkeypatch.setattr(dashboard, "Planner", lambda: planner)
    assert client.post("/api/plans", headers=headers, json=body).status_code == 200
    planner.generate_plan.assert_called_once_with(expected)
    assert len(client.get("/api/state").json()["pending"]) == 2


def test_dashboard_rejects_oversized_goal_without_calling_planner(client, headers, monkeypatch):
    planner = MagicMock()
    monkeypatch.setattr(dashboard, "Planner", planner)
    assert client.post("/api/plans", headers=headers, json={"goal": "x" * 2001}).status_code == 422
    planner.assert_not_called()


def test_dashboard_plan_without_body_keeps_default_goal(client, headers, monkeypatch):
    planner = MagicMock()
    planner.generate_plan.return_value = plan_data("draft.txt")
    monkeypatch.setattr(dashboard, "Planner", lambda: planner)
    assert client.post("/api/plans", headers=headers).status_code == 200
    planner.generate_plan.assert_called_once_with(dashboard.DEFAULT_GOAL)


def test_dashboard_repairs_invalid_http_action_with_file_deliverable(client, headers, monkeypatch):
    invalid = plan_data("draft.txt")
    invalid["actions"][1]["tool_name"] = "http"
    invalid["actions"][1]["tool_input"] = {"method": "GET", "url": "http://openlibrary.org/search"}
    safe = plan_data("draft.txt")
    fake = MagicMock()
    fake.generate.side_effect = [json.dumps(invalid), json.dumps(safe)]
    monkeypatch.setattr(llm, "LLMClient", lambda: fake)
    response = client.post("/api/plans", headers=headers, json={"goal": "Prepare a useful guide"})
    assert response.status_code == 200
    assert fake.generate.call_count == 2
    assert "only file actions" in fake.generate.call_args.kwargs.get("prompt", fake.generate.call_args.args[0])
    pending = client.get("/api/state").json()["pending"]
    assert len(pending) == 2
    assert all(action["tool_name"] == "file" for action in pending)


def test_dashboard_reports_unrepairable_url_without_saving(client, headers, monkeypatch):
    invalid = plan_data("draft.txt")
    invalid["actions"][1]["tool_name"] = "http"
    invalid["actions"][1]["tool_input"] = {"method": "GET", "url": "https://user:secret@openlibrary.org"}
    fake = MagicMock()
    fake.generate.return_value = json.dumps(invalid)
    monkeypatch.setattr(llm, "LLMClient", lambda: fake)
    response = client.post("/api/plans", headers=headers, json={})
    assert response.status_code == 502
    assert "valid plan" in response.json()["detail"]
    assert "secret" not in response.json()["detail"]
    assert fake.generate.call_count == 2
    assert client.get("/api/state").json()["pending"] == []


def test_generate_review_execute_and_reject(client, headers, tmp_path, monkeypatch):
    pending = generate(client, headers, monkeypatch, tmp_path)
    assert len(pending) == 2
    assert pending[0]["plan_title"] == "A test plan"
    assert pending[0]["domain"] == "templates"
    assert "draft.txt" in pending[0]["tool_input"]
    assert pending[0]["cost_justification"]["amount_basis"] == "1 proof at $2"
    assert not (tmp_path / "outputs" / "draft.txt").exists()

    action = pending[0]
    response = client.post(
        f"/api/actions/{action['action_id']}/execute",
        headers=headers, json={"fingerprint": action["fingerprint"]},
    )
    assert response.status_code == 200
    assert (tmp_path / "outputs" / "draft.txt").read_text() == "draft"
    assert client.get("/api/outputs").json()["files"] == [{"path": "draft.txt", "size": 5}]
    assert client.post(
        f"/api/actions/{action['action_id']}/execute",
        headers=headers, json={"fingerprint": action["fingerprint"]},
    ).status_code == 409
    assert (tmp_path / "outputs" / "draft.txt").read_text() == "draft"

    rejected = pending[1]
    assert client.post(
        f"/api/actions/{rejected['action_id']}/reject",
        headers=headers, json={"fingerprint": rejected["fingerprint"], "reason": "  "},
    ).status_code == 422
    assert client.post(
        f"/api/actions/{rejected['action_id']}/reject",
        headers=headers, json={"fingerprint": rejected["fingerprint"], "reason": "Not needed"},
    ).status_code == 200

    Ledger.record_cost(action["action_id"], 3, "service", "Actual cost")
    Ledger.record_revenue(action["action_id"], 10, "sales", "Actual revenue")
    state = client.get("/api/state").json()
    assert state["output_directory"] == str((tmp_path / "outputs").resolve())
    assert state["pending"] == []
    assert state["balance"]["total_costs"] == 3
    assert state["balance"]["total_revenue"] == 10
    assert state["balance"]["net_profit"] == 7
    assert len(state["transactions"]) == 2
    history = {item["id"]: item for item in state["history"]}
    assert history[action["action_id"]]["status"] == "executed"
    assert history[rejected["action_id"]]["approval_status"] == "rejected"
    assert history[rejected["action_id"]]["error"] == "Not needed"
    assert history[rejected["action_id"]]["decided_at"]


def test_output_listing_preview_and_download(client, tmp_path):
    root = tmp_path / "outputs"
    (root / "nested").mkdir(parents=True)
    name = "nested/report \u00e9.txt"
    content = "A useful report\n<script>not executable</script>"
    (root / "nested" / "report \u00e9.txt").write_bytes(content.encode("utf-8"))
    (root / "binary.dat").write_bytes(b"\x00\xff\x10")
    files = client.get("/api/outputs").json()["files"]
    assert [item["path"] for item in files] == ["binary.dat", name]
    preview = client.get("/api/outputs/preview", params={"path": name})
    assert preview.status_code == 200
    assert preview.json() == {"content": content, "encoding": "utf-8", "truncated": False}
    binary = client.get("/api/outputs/preview", params={"path": "binary.dat"})
    assert binary.json() == {"content": "00 ff 10", "encoding": "hex", "truncated": False}
    download = client.get("/api/outputs/download", params={"path": name})
    assert download.content == content.encode("utf-8")
    assert download.headers["content-type"] == "application/octet-stream"
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["cache-control"] == "no-store"
    assert client.get("/api/outputs/download", params={"path": "binary.dat"}).content == b"\x00\xff\x10"


def test_output_preview_is_bounded_at_utf8_boundary(client, tmp_path):
    root = tmp_path / "outputs"
    root.mkdir()
    content = "a" * (dashboard.PREVIEW_LIMIT - 1) + "\u20ac" + "end"
    (root / "large.txt").write_text(content, encoding="utf-8")
    preview = client.get("/api/outputs/preview", params={"path": "large.txt"}).json()
    assert preview["truncated"] is True
    assert preview["encoding"] == "utf-8"
    assert preview["content"] == "a" * (dashboard.PREVIEW_LIMIT - 1)
    assert client.get("/api/outputs/download", params={"path": "large.txt"}).content == content.encode("utf-8")


def test_output_endpoints_require_dashboard_session(client, tmp_path):
    root = tmp_path / "outputs"
    root.mkdir()
    (root / "file.txt").write_text("private", encoding="utf-8")
    for path in ("/api/outputs", "/api/outputs/preview?path=file.txt", "/api/outputs/download?path=file.txt"):
        assert client.get(path, headers={"X-Dashboard-Session": "invalid"}).status_code == 401


@pytest.mark.parametrize("path", ["../outside.txt", "folder/../../outside.txt", "/outside.txt", "C:\\outside.txt", "\0"])
def test_output_endpoints_reject_traversal_and_absolute_paths(client, tmp_path, path):
    (tmp_path / "outside.txt").write_text("private", encoding="utf-8")
    for endpoint in ("/api/outputs/preview", "/api/outputs/download"):
        assert client.get(endpoint, params={"path": path}).status_code == 400


def test_outputs_skip_links_and_reject_direct_access(client, tmp_path):
    root = tmp_path / "outputs"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("private", encoding="utf-8")
    os.link(outside, root / "hardlink.txt")
    try:
        (root / "link.txt").symlink_to(outside)
        (root / "linked-dir").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pass
    assert client.get("/api/outputs").json()["files"] == []
    for name in ("hardlink.txt", "link.txt", "linked-dir/outside.txt"):
        for endpoint in ("/api/outputs/preview", "/api/outputs/download"):
            assert client.get(endpoint, params={"path": name}).status_code in (400, 404)


def test_output_empty_missing_and_directory_paths(client, tmp_path):
    assert client.get("/api/outputs").json()["files"] == []
    assert client.get("/api/outputs/preview", params={"path": "missing.txt"}).status_code == 404
    (tmp_path / "outputs" / "folder").mkdir(parents=True)
    assert client.get("/api/outputs/preview", params={"path": "folder"}).status_code == 400


def test_linked_output_root_is_rejected(client, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "file.txt").write_text("private", encoding="utf-8")
    try:
        (tmp_path / "outputs").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Creating directory symlinks requires additional permissions")
    assert client.get("/api/outputs").status_code == 500
    assert client.get("/api/outputs/preview", params={"path": "file.txt"}).status_code == 400
    assert client.get("/api/outputs/download", params={"path": "file.txt"}).status_code == 400


@pytest.mark.parametrize("change", ["action", "plan", "cost"])
def test_changed_action_requires_fresh_review(client, headers, tmp_path, monkeypatch, change):
    action = generate(client, headers, monkeypatch, tmp_path)[0]
    with schema.get_db_connection() as conn:
        if change == "action":
            conn.execute("UPDATE actions SET description = 'Changed' WHERE id = ?", (action["action_id"],))
        elif change == "plan":
            conn.execute("UPDATE plans SET reasoning = 'Changed'")
        else:
            justification = dict(action["cost_justification"])
            justification["necessity"] = "Changed cost explanation"
            conn.execute(
                "UPDATE actions SET cost_justification = ? WHERE id = ?",
                (json.dumps(justification), action["action_id"]),
            )
    response = client.post(
        f"/api/actions/{action['action_id']}/execute",
        headers=headers, json={"fingerprint": action["fingerprint"]},
    )
    assert response.status_code == 409
    assert not (tmp_path / "outputs" / "draft.txt").exists()
    refreshed = client.get("/api/state").json()["pending"][0]
    if change == "cost":
        assert refreshed["cost_justification"]["necessity"] == "Changed cost explanation"
    else:
        assert refreshed["action_description" if change == "action" else "plan_reasoning"] == "Changed"


def test_dashboard_rejects_placeholder_plans_before_saving(client, headers, tmp_path, monkeypatch):
    data = plan_data("draft.txt")
    data["actions"][1]["tool_name"] = "http"
    data["actions"][1]["tool_input"] = {"method": "GET", "url": "https://httpbin.org/get"}
    fake_client = MagicMock()
    fake_client.generate.return_value = json.dumps(data)
    monkeypatch.setattr("src.agent.llm.LLMClient", lambda: fake_client)
    response = client.post("/api/plans", headers=headers, json={})
    assert response.status_code == 502
    assert "placeholder endpoints are not allowed" in response.json()["detail"]
    assert client.get("/api/state").json()["pending"] == []
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0


def test_legacy_pending_action_gets_request_when_user_approves(client, headers, tmp_path):
    agent = AgentCore()
    plan = agent.create_plan("templates", "Legacy plan", "Test", 0, 0, [])
    output = tmp_path / "outputs" / "legacy.txt"
    action = agent.add_action_to_plan(
        plan.id, 1, "write", "Save draft", "file",
        {"operation": "write", "path": str(output), "content": "draft"},
    )
    pending = client.get("/api/state").json()["pending"]
    assert len(pending) == 1
    assert pending[0]["approval_id"] is None
    assert not output.exists()
    response = client.post(
        f"/api/actions/{action.id}/execute", headers=headers,
        json={"fingerprint": pending[0]["fingerprint"]},
    )
    assert response.status_code == 200
    assert output.read_text() == "draft"
    with schema.get_db_connection() as conn:
        assert conn.execute(
            "SELECT status FROM approvals WHERE action_id = ?", (action.id,)
        ).fetchone()[0] == "approved"


def test_failed_action_is_audited_and_cannot_be_retried(client, headers, tmp_path, monkeypatch):
    action = generate(client, headers, monkeypatch, tmp_path)[0]
    registry = MagicMock()
    registry.execute.return_value = {"success": False, "error": "Tool failed"}
    monkeypatch.setattr(execution, "get_registry", lambda: registry)
    path = f"/api/actions/{action['action_id']}/execute"
    data = {"fingerprint": action["fingerprint"]}
    assert client.post(path, headers=headers, json=data).status_code == 502
    assert client.post(path, headers=headers, json=data).status_code == 409
    registry.execute.assert_called_once()
    history = client.get("/api/state").json()["history"]
    assert history[0]["status"] == "failed"
    assert history[0]["error"] == "Tool failed"


def test_execution_gate_failure_rolls_back_approval(client, headers, tmp_path, monkeypatch):
    action = generate(client, headers, monkeypatch, tmp_path)[0]
    registry = MagicMock()
    monkeypatch.setattr(execution, "get_registry", lambda: registry)
    monkeypatch.setattr(ApprovalGate, "can_execute", lambda action_id, conn=None: False)
    with pytest.raises(ValueError, match="not approved for execution"):
        execution.approve_and_execute(action["action_id"], action["fingerprint"])
    registry.execute.assert_not_called()
    with schema.get_db_connection() as conn:
        row = conn.execute(
            """SELECT ac.status, ac.approval_status, ap.status AS request_status
               FROM actions ac JOIN approvals ap ON ap.action_id = ac.id WHERE ac.id = ?""",
            (action["action_id"],),
        ).fetchone()
        assert tuple(row) == ("pending", "pending_approval", "pending")


def test_concurrent_execution_is_claimed_only_once(client, headers, tmp_path, monkeypatch):
    action = generate(client, headers, monkeypatch, tmp_path)[0]
    entered, release = threading.Event(), threading.Event()
    registry = MagicMock()

    def run_tool(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return {"success": True}

    registry.execute.side_effect = run_tool
    monkeypatch.setattr(execution, "get_registry", lambda: registry)
    path = f"/api/actions/{action['action_id']}/execute"
    data = {"fingerprint": action["fingerprint"]}
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, path, headers=headers, json=data)
        try:
            assert entered.wait(5)
            assert client.post(path, headers=headers, json=data).status_code == 409
        finally:
            release.set()
        assert first.result().status_code == 200
    registry.execute.assert_called_once()


def test_local_origin_and_csrf_required(client, headers, monkeypatch):
    planner = MagicMock()
    monkeypatch.setattr(dashboard, "Planner", planner)
    assert client.post("/api/plans", json={}).status_code == 403
    assert client.post("/api/plans", headers={**headers, "Origin": "http://evil.example"}, json={}).status_code == 403
    assert client.get("/api/session", headers={"Host": "evil.example"}).status_code == 403
    planner.assert_not_called()
    with TestClient(dashboard.app, base_url="http://127.0.0.1:8000", client=("192.0.2.1", 1234)) as remote:
        assert remote.get("/api/state").status_code == 403


def test_access_code_is_required(tmp_path, monkeypatch):
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("DASHBOARD_ACCESS_CODE", raising=False)
    with TestClient(
        dashboard.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1234)
    ) as unauthenticated:
        assert unauthenticated.get("/api/state").status_code == 401
        assert unauthenticated.get("/api/session").status_code == 401
        assert unauthenticated.post(
            "/api/login", headers={"Origin": "http://evil.example"},
            json={"code": dashboard.app.state.access_code},
        ).status_code == 403
        assert unauthenticated.post(
            "/api/login", headers={"Origin": "http://127.0.0.1:8000"},
            json={"code": "wrong"},
        ).status_code == 401
        assert unauthenticated.get("/api/state").status_code == 401


@pytest.mark.parametrize("public_flag", ["", "true"])
def test_no_configured_code_keeps_remote_access_local_only(tmp_path, monkeypatch, public_flag):
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("DASHBOARD_ACCESS_CODE", raising=False)
    monkeypatch.setenv("ALLOW_PUBLIC_DASHBOARD", public_flag)
    with TestClient(dashboard.app, base_url="https://dashboard.example.org", client=("192.0.2.1", 1234)) as remote:
        assert remote.get("/").status_code == 403
        assert remote.post("/api/login", headers={"Origin": "https://dashboard.example.org"},
                           json={"code": dashboard.app.state.access_code}).status_code == 403


def test_configured_code_allows_remote_https_with_auth_and_csrf(tmp_path, monkeypatch):
    code = "a-long-random-looking-test-code-0123456789"
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DASHBOARD_ACCESS_CODE", code)
    origin = {"Origin": "https://dashboard.example.org"}
    with TestClient(dashboard.app, base_url="https://dashboard.example.org", client=("192.0.2.1", 1234)) as remote:
        assert remote.get("/").status_code == 200
        assert remote.get("/assets/dashboard.js").status_code == 200
        assert remote.get("/api/state").status_code == 401
        assert remote.post("/api/login", headers={"Origin": "https://other.example.org"}, json={"code": code}).status_code == 403
        assert remote.post("/api/login", headers=origin, json={"code": "wrong"}).status_code == 401
        login = remote.post("/api/login", headers=origin, json={"code": code})
        assert login.status_code == 200
        remote.headers["X-Dashboard-Session"] = login.json()["session_token"]
        assert remote.get("/api/state").status_code == 200
        assert remote.post("/api/plans", headers=origin).status_code == 403
        csrf = remote.get("/api/session").json()["csrf_token"]
        assert remote.post("/api/actions/unknown/reject", headers={**origin, "X-CSRF-Token": csrf},
                           json={"fingerprint": "a" * 64, "reason": "No"}).status_code == 409
        assert remote.get("http://dashboard.example.org/").status_code == 403


@pytest.mark.parametrize("peer, expected", [("127.0.0.1", 200), ("192.0.2.1", 403)])
def test_remote_development_trusts_forwarded_https_only_from_proxy(tmp_path, monkeypatch, peer, expected):
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DASHBOARD_ACCESS_CODE", "a-long-random-looking-test-code-0123456789")
    proxy = ProxyHeadersMiddleware(dashboard.app, trusted_hosts="127.0.0.1")
    with TestClient(proxy, base_url="http://dashboard.example.org", client=(peer, 1234)) as remote:
        assert remote.get("/", headers={"X-Forwarded-Proto": "https"}).status_code == expected


def test_http_tool_does_not_follow_unapproved_redirects(monkeypatch):
    response = MagicMock(status_code=302, text="redirect", headers={"Location": "https://other.example"})
    request = MagicMock(return_value=response)
    monkeypatch.setattr("src.agent.tools.requests.get", request)
    result = HTTPTool("http", "test").execute(method="GET", url="https://example.com")
    assert result["success"] is False
    assert request.call_args.kwargs["allow_redirects"] is False


@pytest.mark.parametrize("url", [
    "http://openlibrary.org", "https://user:password@openlibrary.org",
    "https://openlibrary.org:99999", "https://bad host.org",
    "https://-invalid.org", "https://openlibrary.org\\@evil.org",
    "https://openlibrary.org/invalid%2", "https://openlibrary.org..",
])
def test_http_tool_rejects_invalid_or_insecure_urls_before_request(monkeypatch, url):
    monkeypatch.setenv("APP_ENV", "development")
    request = MagicMock()
    monkeypatch.setattr("src.agent.tools.requests.get", request)
    result = HTTPTool("http", "test").execute(method="GET", url=url)
    assert result["success"] is False
    assert "HTTPS" in result["error"]
    request.assert_not_called()


def test_legacy_http_action_is_audited_as_failed_without_request(client, headers, monkeypatch):
    request = MagicMock()
    monkeypatch.setattr("src.agent.tools.requests.get", request)
    agent = AgentCore()
    plan = agent.create_plan("templates", "Legacy plan", "Test", 0, 0, [])
    action = agent.add_action_to_plan(
        plan.id, 1, "research", "Research", "http",
        {"method": "GET", "url": "http://openlibrary.org/search"},
    )
    pending = client.get("/api/state").json()["pending"][0]
    path = f"/api/actions/{action.id}/execute"
    decision = {"fingerprint": pending["fingerprint"]}
    assert client.post(path, headers=headers, json=decision).status_code == 502
    assert client.post(path, headers=headers, json=decision).status_code == 409
    request.assert_not_called()
    history = client.get("/api/state").json()["history"]
    assert history[0]["status"] == "failed"
    assert "HTTPS" in history[0]["error"]


def test_existing_database_migrates_approval_timestamps(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TABLE actions (
            id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, step_number INTEGER NOT NULL,
            action_type TEXT NOT NULL, description TEXT NOT NULL, tool_name TEXT NOT NULL,
            tool_input TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            approval_status TEXT NOT NULL DEFAULT 'pending_approval',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, executed_at TIMESTAMP,
            result TEXT, error TEXT, cost REAL DEFAULT 0
        )""")
        conn.execute("""INSERT INTO actions
            (id, plan_id, step_number, action_type, description, tool_name, tool_input)
            VALUES ('action', 'plan', 1, 'write', 'Existing', 'file', '{}')""")
        conn.execute("""CREATE TABLE approvals (
            id TEXT PRIMARY KEY, action_id TEXT NOT NULL, status TEXT NOT NULL,
            approved_by TEXT DEFAULT 'user', notes TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("INSERT INTO approvals (id, action_id, status) VALUES ('old', 'action', 'rejected')")
    monkeypatch.setattr(schema, "DB_PATH", path)
    schema.init_db()
    schema.init_db()
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT id, decided_at FROM approvals").fetchone()["id"] == "old"
        row = conn.execute("SELECT description, cost_justification FROM actions").fetchone()
        assert row["description"] == "Existing"
        assert row["cost_justification"] is None


@pytest.mark.parametrize("code", ["", "weak", "a" * 32, "abcdefghijklmno pqrstuvwxyz0123456"])
def test_production_requires_strong_access_code(tmp_path, monkeypatch, code):
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DASHBOARD_ACCESS_CODE", code)
    monkeypatch.setenv("DASHBOARD_ORIGIN", "https://dashboard.example.org")
    with pytest.raises(ValueError, match="DASHBOARD_ACCESS_CODE"):
        with TestClient(dashboard.app):
            pass


@pytest.mark.parametrize("origin", ["", "http://dashboard.example.org", "https://dashboard.example.org/path", "https://user@dashboard.example.org"])
def test_production_requires_https_origin(tmp_path, monkeypatch, origin):
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DASHBOARD_ACCESS_CODE", "a-long-random-looking-test-code-0123456789")
    monkeypatch.setenv("DASHBOARD_ORIGIN", origin)
    with pytest.raises(ValueError, match="DASHBOARD_ORIGIN"):
        with TestClient(dashboard.app):
            pass


def test_production_auth_origin_csrf_and_throttle(tmp_path, monkeypatch, capsys):
    code = "a-long-random-looking-test-code-0123456789"
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DASHBOARD_ACCESS_CODE", code)
    monkeypatch.setenv("DASHBOARD_ORIGIN", "https://dashboard.example.org")
    origin = {"Origin": "https://dashboard.example.org"}
    with TestClient(dashboard.app, base_url="https://dashboard.example.org") as c:
        assert c.get("/healthz").status_code == 200
        assert c.get("/api/state").status_code == 401
        assert c.get("/api/state", headers={"Host": "other.example.org"}).status_code == 403
        assert c.get("http://dashboard.example.org/api/state").status_code == 403
        assert c.post("/api/login", headers={"Origin": "https://other.example.org"}, json={"code": code}).status_code == 403
        login = c.post("/api/login", headers=origin, json={"code": code})
        assert login.status_code == 200
        c.headers["X-Dashboard-Session"] = login.json()["session_token"]
        csrf = c.get("/api/session").json()["csrf_token"]
        assert c.post("/api/plans", headers=origin).status_code == 403
        assert c.post("/api/actions/unknown/reject", headers={**origin, "X-CSRF-Token": csrf},
                      json={"fingerprint": "a" * 64, "reason": "No"}).status_code == 409
        for _ in range(5):
            assert c.post("/api/login", headers=origin, json={"code": "wrong"}).status_code == 401
        assert c.post("/api/login", headers=origin, json={"code": code}).status_code == 429
    assert code not in capsys.readouterr().out


def test_production_http_allowlist_is_required(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("HTTP_ALLOWED_HOSTS", raising=False)
    request = MagicMock(return_value=MagicMock(status_code=200, text="ok", headers={}))
    monkeypatch.setattr("src.agent.tools.requests.get", request)
    tool = HTTPTool("http", "test")
    assert not tool.execute(method="GET", url="https://trusted.org/path")["success"]
    monkeypatch.setenv("HTTP_ALLOWED_HOSTS", "trusted.org")
    for url in ("http://trusted.org/path", "https://sub.trusted.org", "https://trusted.org:444", "https://user@trusted.org"):
        assert not tool.execute(method="GET", url=url)["success"]
    request.assert_not_called()
    assert tool.execute(method="GET", url="https://trusted.org/path")["success"]
    request.assert_called_once()


@pytest.mark.parametrize("peer, expected", [("127.0.0.1", 200), ("192.0.2.1", 403)])
def test_forwarded_https_is_trusted_only_from_configured_proxy(tmp_path, monkeypatch, peer, expected):
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DASHBOARD_ACCESS_CODE", "a-long-random-looking-test-code-0123456789")
    monkeypatch.setenv("DASHBOARD_ORIGIN", "https://dashboard.example.org")
    proxy = ProxyHeadersMiddleware(dashboard.app, trusted_hosts="127.0.0.1")
    with TestClient(proxy, base_url="http://dashboard.example.org", client=(peer, 1234)) as c:
        response = c.get("/", headers={"X-Forwarded-Proto": "https"})
        assert response.status_code == expected
