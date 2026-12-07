import json
import sqlite3
from unittest.mock import MagicMock

import pytest
from dotenv import load_dotenv
from google.genai.errors import APIError
from typer.testing import CliRunner

import src.agent.llm as llm
import src.db.schema as schema
from src.approval.gate import ApprovalGate
from src.main import app


@pytest.fixture
def gemini_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(schema, "DB_PATH", tmp_path / "test.db")
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    monkeypatch.setattr(llm, "load_dotenv", lambda: load_dotenv(env_file))
    monkeypatch.setenv("GEMINI_API_KEY", "temporary")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_FALLBACK_MODELS", raising=False)
    monkeypatch.delenv("GEMINI_MAX_TOKENS", raising=False)
    monkeypatch.delenv("GEMINI_TEMPERATURE", raising=False)
    client = MagicMock()
    factory = MagicMock(return_value=client)
    monkeypatch.setattr("google.genai.Client", factory)
    client.factory = factory
    return client


@pytest.fixture
def plan_data():
    return {
        "domain": "digital templates",
        "title": "Sell a planning template",
        "description": "Create a template for small businesses.",
        "estimated_cost": 0,
        "estimated_revenue": 100,
        "reasoning": "Revenue assumes five sales; demand is uncertain.",
        "actions": [
            {
                "step_number": 1,
                "action_type": "create",
                "description": "Write the template",
                "tool_name": "file",
                "tool_input": {"operation": "write", "path": "template.txt", "content": "Marketing checklist for independent shops."},
                "estimated_cost": 0,
            },
            {
                "step_number": 2,
                "action_type": "research",
                "description": "Research the market",
                "tool_name": "http",
                "tool_input": {"method": "GET", "url": "https://openlibrary.org/search.json?title=marketing"},
                "estimated_cost": 0,
            },
        ],
    }


def test_plan_command_saves_and_displays_pending_actions(gemini_setup, plan_data):
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    runner = CliRunner()
    result = runner.invoke(app, ["plan"])
    assert result.exit_code == 0, result.output
    gemini_setup.factory.assert_called_once_with(api_key="test-key")
    assert "Sell a planning template" in result.output
    assert "Estimated revenue: $100.00" in result.output
    call = gemini_setup.models.generate_content.call_args
    assert call.kwargs["model"] == "gemini-3.5-flash-lite"
    assert call.kwargs["config"].response_mime_type == "application/json"
    assert "Choose a viable money-making niche" in call.kwargs["contents"]

    pending = ApprovalGate.get_pending_approvals()
    assert len(pending) == 2
    assert [action["step_number"] for action in pending] == [1, 2]
    with schema.get_db_connection() as conn:
        rows = conn.execute("SELECT status, approval_status FROM actions").fetchall()
        assert [(row["status"], row["approval_status"]) for row in rows] == [
            ("pending", "pending_approval"), ("pending", "pending_approval")
        ]
    queue = runner.invoke(app, ["approve", "queue"])
    assert queue.exit_code == 0, queue.output
    for action in pending:
        assert action["action_id"] in queue.output
        assert action["action_description"] in queue.output
    assert "template.txt" in queue.output
    assert "python run.py approve approve" in queue.output

    with schema.get_db_connection() as conn:
        plan_id = conn.execute("SELECT id FROM plans").fetchone()[0]
    shown = runner.invoke(app, ["plan", "show", plan_id])
    assert shown.exit_code == 0
    assert "ROI: N/A" in shown.output
    approved = runner.invoke(app, ["approve", "approve", pending[0]["action_id"]])
    assert approved.exit_code == 0
    remaining = ApprovalGate.get_pending_approvals()
    assert [action["action_id"] for action in remaining] == [pending[1]["action_id"]]


def api_error(code, status):
    return APIError(code, {"error": {"status": status, "message": "offline test"}})


def test_unavailable_model_can_recover_on_retry(gemini_setup, monkeypatch):
    sleep = MagicMock()
    monkeypatch.setattr(llm.time, "sleep", sleep)
    gemini_setup.models.generate_content.side_effect = [
        api_error(503, "UNAVAILABLE"), MagicMock(text="recovered"),
    ]
    assert llm.LLMClient().generate("offline") == "recovered"
    assert [call.kwargs["model"] for call in gemini_setup.models.generate_content.call_args_list] == [
        "gemini-3.5-flash-lite", "gemini-3.5-flash-lite",
    ]
    sleep.assert_called_once_with(0.5)


def test_unavailable_model_retries_with_backoff_and_falls_back(gemini_setup, plan_data, monkeypatch):
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite, gemini-2.5-flash, gemini-2.5-flash, gemini-2.5-flash-lite")
    sleep = MagicMock()
    monkeypatch.setattr(llm.time, "sleep", sleep)
    gemini_setup.models.generate_content.side_effect = [
        api_error(503, "UNAVAILABLE"), api_error(503, "UNAVAILABLE"),
        api_error(404, "NOT_FOUND"), MagicMock(text=json.dumps(plan_data)),
    ]
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code == 0, result.output
    calls = gemini_setup.models.generate_content.call_args_list
    assert [call.kwargs["model"] for call in calls] == [
        "gemini-3.5-flash-lite", "gemini-3.5-flash-lite",
        "gemini-2.5-flash", "gemini-2.5-flash-lite",
    ]
    assert [call.args[0] for call in sleep.call_args_list] == [0.5, 1.0]
    assert len(ApprovalGate.get_pending_approvals()) == 2
    assert all(call.kwargs["config"].response_mime_type == "application/json" for call in calls)


def test_repeated_unavailability_is_bounded_and_saves_nothing(gemini_setup, monkeypatch):
    sleep = MagicMock()
    monkeypatch.setattr(llm.time, "sleep", sleep)
    gemini_setup.models.generate_content.side_effect = api_error(503, "UNAVAILABLE")
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "503" in result.output
    assert gemini_setup.models.generate_content.call_count == 6
    assert [call.args[0] for call in sleep.call_args_list] == [0.5, 1.0, 2.0, 4.0, 4.0]
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0


def test_empty_fallback_configuration_retries_only_primary(gemini_setup, monkeypatch):
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "")
    sleep = MagicMock()
    monkeypatch.setattr(llm.time, "sleep", sleep)
    gemini_setup.models.generate_content.side_effect = api_error(503, "UNAVAILABLE")
    with pytest.raises(APIError) as error:
        llm.LLMClient().generate("offline")
    assert error.value.code == 503
    assert gemini_setup.models.generate_content.call_count == 2
    sleep.assert_called_once_with(0.5)


@pytest.mark.parametrize("code,status", [(400, "INVALID_ARGUMENT"), (401, "UNAUTHENTICATED"), (403, "PERMISSION_DENIED"), (404, "NOT_FOUND"), (429, "RESOURCE_EXHAUSTED"), (500, "INTERNAL")])
def test_other_api_errors_are_not_retried(gemini_setup, monkeypatch, code, status):
    sleep = MagicMock()
    monkeypatch.setattr(llm.time, "sleep", sleep)
    gemini_setup.models.generate_content.side_effect = api_error(code, status)
    with pytest.raises(APIError) as error:
        llm.LLMClient().generate("offline")
    assert error.value.code == code
    assert gemini_setup.models.generate_content.call_count == 1
    sleep.assert_not_called()


def test_unavailable_last_fallback_preserves_original_503(gemini_setup, monkeypatch):
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "unsupported")
    monkeypatch.setattr(llm.time, "sleep", MagicMock())
    gemini_setup.models.generate_content.side_effect = [
        api_error(503, "UNAVAILABLE"), api_error(503, "UNAVAILABLE"), api_error(404, "NOT_FOUND"),
    ]
    with pytest.raises(APIError) as error:
        llm.LLMClient().generate("offline")
    assert error.value.code == 503


@pytest.mark.parametrize("bad_response", [
    "not json",
    '{"domain": "incomplete"}',
    None,
])
def test_invalid_response_saves_nothing(gemini_setup, bad_response):
    gemini_setup.models.generate_content.return_value.text = bad_response
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "Could not generate or save plan" in result.output
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM actions").fetchone()[0] == 0


@pytest.mark.parametrize("path", ["../outside.txt", "folder/../../outside.txt", "C:\\outside.txt"])
def test_generated_file_paths_cannot_escape_output_directory(gemini_setup, plan_data, path):
    plan_data["actions"][0]["tool_input"]["path"] = path
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0


def test_generated_production_http_actions_follow_allowlist(gemini_setup, plan_data, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("HTTP_ALLOWED_HOSTS", raising=False)
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "HTTP_ALLOWED_HOSTS" in result.output
    prompt = gemini_setup.models.generate_content.call_args.kwargs["contents"]
    assert "Use file actions if no host is allowed" in prompt


def test_invalid_action_input_is_rejected(gemini_setup, plan_data):
    plan_data["actions"][0]["tool_input"] = {"operation": "write"}
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "file actions require" in result.output
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0


@pytest.mark.parametrize("url", [
    "https://httpbin.org/get",
    "https://api.EXAMPLE.COM./products",
    "https://www.example.org/page",
    "https://postman-echo.com/get",
    "https://service.test/endpoint",
    "https://openlibrary.org/sandbox/action",
    "https://openlibrary.org/books/%7Bid%7D",
    "https://openlibrary.org/search?q=YOUR_API_KEY",
    "https://user@openlibrary.org/search",
    "http://127.0.0.1/api",
])
def test_test_and_placeholder_endpoints_are_rejected(gemini_setup, plan_data, url):
    plan_data["actions"][1]["tool_input"]["url"] = url
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "Could not generate or save plan" in result.output
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0


def test_placeholder_url_in_deliverable_is_rejected(gemini_setup, plan_data):
    plan_data["actions"][0]["tool_input"]["content"] = "Read https://example.com/guide"
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "placeholder endpoints are not allowed" in result.output


@pytest.mark.parametrize("content", ["  ", "# Placeholder scraper"])
def test_file_action_requires_real_content(gemini_setup, plan_data, content):
    plan_data["actions"][0]["tool_input"]["content"] = content
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "nonempty deliverable content" in " ".join(result.output.split())


@pytest.mark.parametrize("justification", [
    None,
    {"expense": "Listing", "amount_basis": "1 listing at $5"},
    {
        "expense": "One listing",
        "amount_basis": "1 listing at $4",
        "necessity": "The marketplace requires a listing fee.",
        "free_alternative": "Free marketplaces cannot reach the target audience.",
    },
    {
        "expense": "One listing",
        "amount_basis": "   5   ",
        "necessity": "The marketplace requires a listing fee.",
        "free_alternative": "Free marketplaces cannot reach the target audience.",
    },
])
def test_paid_action_requires_complete_matching_justification(gemini_setup, plan_data, justification):
    plan_data["estimated_cost"] = 5
    plan_data["actions"][0]["estimated_cost"] = 5
    plan_data["actions"][0]["cost_justification"] = justification
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0


def test_paid_justification_is_saved_for_review(gemini_setup, plan_data):
    justification = {
        "expense": "One marketplace listing",
        "amount_basis": "1 listing at $5",
        "necessity": "The selected marketplace requires a listing fee.",
        "free_alternative": "Free marketplaces cannot reach the target audience.",
    }
    plan_data["estimated_cost"] = 5
    plan_data["actions"][0]["estimated_cost"] = 5
    plan_data["actions"][0]["cost_justification"] = justification
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    runner = CliRunner()
    result = runner.invoke(app, ["plan"])
    assert result.exit_code == 0, result.output
    pending = ApprovalGate.get_pending_approvals()
    assert pending[0]["cost_justification"] == justification
    queue = runner.invoke(app, ["approve", "queue"])
    queue_text = " ".join(queue.output.split())
    assert "1 listing at $5" in queue_text
    assert "Free marketplaces cannot reach the target audience" in queue_text


def test_inconsistent_estimated_cost_is_rejected(gemini_setup, plan_data):
    plan_data["actions"][0]["estimated_cost"] = 5
    plan_data["actions"][0]["cost_justification"] = {
        "expense": "One marketplace listing",
        "amount_basis": "1 listing at $5",
        "necessity": "The selected marketplace requires a listing fee.",
        "free_alternative": "Free marketplaces cannot reach the target audience.",
    }
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "total estimated cost must equal" in result.output
    with schema.get_db_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0


def test_approval_failure_rolls_back_whole_plan(gemini_setup, plan_data, monkeypatch):
    gemini_setup.models.generate_content.return_value.text = json.dumps(plan_data)
    original = ApprovalGate.create_approval_request
    calls = 0

    def fail_second(action_id, conn=None):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise sqlite3.IntegrityError("test failure")
        return original(action_id, conn)

    monkeypatch.setattr(ApprovalGate, "create_approval_request", fail_second)
    result = CliRunner().invoke(app, ["plan"])
    assert result.exit_code != 0
    assert "test failure" in result.output
    with schema.get_db_connection() as conn:
        for table in ("plans", "actions", "approvals"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
