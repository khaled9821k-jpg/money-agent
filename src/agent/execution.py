"""Approval-gated execution for an individual action."""
import json
import logging
from contextlib import closing
from typing import Any, Dict

from ..approval.gate import ApprovalGate
from ..db.schema import get_db_connection
from .tools import get_registry

logger = logging.getLogger(__name__)


def _finish_action(action_id: str, status: str, result: Dict[str, Any], error: str = "") -> None:
    with closing(get_db_connection()) as conn, conn:
        updated = conn.execute(
            """UPDATE actions SET status = ?, result = ?, error = ?,
               executed_at = CURRENT_TIMESTAMP
               WHERE id = ? AND status = 'executing' AND approval_status = 'approved'""",
            (status, json.dumps(result), error or None, action_id),
        )
        if updated.rowcount != 1:
            raise RuntimeError("Could not record action outcome; do not retry without checking the audit trail")


def approve_and_execute(action_id: str, fingerprint: str) -> Dict[str, Any]:
    """Approve the reviewed action and execute it at most once."""
    action = ApprovalGate.decide_pending(action_id, fingerprint)
    if action is None:
        raise RuntimeError("Approval did not claim the action")
    try:
        tool_input = json.loads(action["tool_input"])
        if not isinstance(tool_input, dict):
            raise ValueError("Action tool input must be an object")
        result = get_registry().execute(action["tool_name"], **tool_input)
        if not isinstance(result, dict) or not isinstance(result.get("success"), bool):
            raise ValueError("Tool returned an invalid result")
    except Exception as exc:
        logger.exception("Action %s failed during execution", action_id)
        _finish_action(action_id, "failed", {}, str(exc))
        raise

    if result["success"]:
        _finish_action(action_id, "executed", result)
    else:
        error = result.get("error")
        if not error:
            error = (f"Tool returned HTTP {result['status_code']}"
                     if "status_code" in result else "Tool returned an unsuccessful result")
        error = str(error)
        _finish_action(action_id, "failed", result, error)
    return result
