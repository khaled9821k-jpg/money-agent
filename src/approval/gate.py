"""Approval gate system - enforces human approval before external actions."""
import uuid
import sqlite3
import hashlib
import json
from contextlib import closing
from datetime import datetime
from typing import List, Dict, Optional
from ..db.schema import get_db_connection


def approval_fingerprint(approval: Dict) -> str:
    """Bind a decision to the action and plan details shown to the user."""
    fields = (
        "approval_id", "action_id", "action_description", "tool_name",
        "tool_input", "estimated_cost", "plan_title", "domain", "step_number",
        "plan_description", "plan_estimated_cost", "plan_estimated_revenue", "plan_reasoning",
        "cost_justification",
    )
    details = {field: approval[field] for field in fields}
    encoded = json.dumps(details, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class PendingConflict(ValueError):
    """The reviewed approval is no longer available or has changed."""


class ApprovalGate:
    """Hard-enforced approval gate for external/financial actions."""

    @staticmethod
    def create_approval_request(action_id: str, conn: Optional[sqlite3.Connection] = None) -> str:
        """Create a new approval request for an action."""
        if conn is None:
            with closing(get_db_connection()) as connection, connection:
                return ApprovalGate.create_approval_request(action_id, connection)
        approval_id = str(uuid.uuid4())
        cursor = conn.cursor()

        # Mark action as pending approval
        cursor.execute("""
            UPDATE actions SET approval_status = 'pending_approval'
            WHERE id = ? AND status = 'pending' AND approval_status = 'pending_approval'
        """, (action_id,))
        if cursor.rowcount != 1:
            raise ValueError("Action is not pending approval")
        if cursor.execute(
            "SELECT 1 FROM approvals WHERE action_id = ? AND status = 'pending'", (action_id,)
        ).fetchone():
            raise ValueError("Action already has a pending approval request")

        # Create approval record
        cursor.execute("""
            INSERT INTO approvals (id, action_id, status)
            VALUES (?, ?, 'pending')
        """, (approval_id, action_id))

        return approval_id

    @staticmethod
    def get_pending_approvals(conn: Optional[sqlite3.Connection] = None) -> List[Dict]:
        """Get all pending approval requests."""
        return [
            item for item in ApprovalGate.get_pending_actions(conn)
            if item["approval_id"] is not None
        ]

    @staticmethod
    def get_pending_actions(conn: Optional[sqlite3.Connection] = None) -> List[Dict]:
        """Get pending actions, including ones without an approval request yet."""
        if conn is None:
            with closing(get_db_connection()) as connection:
                return ApprovalGate.get_pending_actions(connection)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT a.id, ac.id, COALESCE(a.status, 'pending'),
                   COALESCE(a.created_at, ac.created_at),
                   ac.description, ac.tool_name, ac.tool_input, ac.cost,
                   p.title as plan_title, p.domain, ac.step_number,
                   p.description, p.estimated_cost, p.estimated_revenue, p.reasoning,
                   ac.cost_justification
            FROM actions ac
            JOIN plans p ON ac.plan_id = p.id
            LEFT JOIN approvals a ON a.action_id = ac.id AND a.status = 'pending'
            WHERE ac.status = 'pending' AND ac.approval_status = 'pending_approval'
            ORDER BY ac.created_at ASC, ac.rowid ASC, a.rowid ASC
        """)

        approvals = []
        for row in cursor.fetchall():
            approval = {
                "approval_id": row[0],
                "action_id": row[1],
                "status": row[2],
                "created_at": row[3],
                "action_description": row[4],
                "tool_name": row[5],
                "tool_input": row[6],
                "estimated_cost": row[7],
                "plan_title": row[8],
                "domain": row[9],
                "step_number": row[10],
                "plan_description": row[11],
                "plan_estimated_cost": row[12],
                "plan_estimated_revenue": row[13],
                "plan_reasoning": row[14],
                "cost_justification": json.loads(row[15]) if row[15] else None,
            }
            approval["fingerprint"] = approval_fingerprint(approval)
            approvals.append(approval)

        return approvals

    @staticmethod
    def approve_action(action_id: str, notes: str = "", conn: Optional[sqlite3.Connection] = None) -> None:
        """Approve an action for execution."""
        if conn is None:
            with closing(get_db_connection()) as connection, connection:
                return ApprovalGate.approve_action(action_id, notes, connection)
        cursor = conn.cursor()

        # Update action approval status
        cursor.execute("""
            UPDATE actions SET approval_status = 'approved'
            WHERE id = ? AND status = 'pending' AND approval_status = 'pending_approval'
        """, (action_id,))
        if cursor.rowcount != 1:
            raise ValueError("Action is not pending approval")

        # Update approval record
        cursor.execute("""
            UPDATE approvals SET status = 'approved', notes = ?, decided_at = CURRENT_TIMESTAMP
            WHERE action_id = ? AND status = 'pending'
        """, (notes, action_id))

    @staticmethod
    def reject_action(action_id: str, reason: str = "", conn: Optional[sqlite3.Connection] = None) -> None:
        """Reject an action."""
        if conn is None:
            with closing(get_db_connection()) as connection, connection:
                return ApprovalGate.reject_action(action_id, reason, connection)
        cursor = conn.cursor()

        # Update action approval status
        cursor.execute("""
            UPDATE actions SET approval_status = 'rejected', error = ?
            WHERE id = ? AND status = 'pending' AND approval_status = 'pending_approval'
        """, (reason, action_id))
        if cursor.rowcount != 1:
            raise ValueError("Action is not pending approval")

        # Update approval record
        cursor.execute("""
            UPDATE approvals SET status = 'rejected', notes = ?, decided_at = CURRENT_TIMESTAMP
            WHERE action_id = ? AND status = 'pending'
        """, (reason, action_id))

    @staticmethod
    def is_approved(action_id: str) -> bool:
        """Check if an action is approved."""
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT approval_status FROM actions WHERE id = ?
        """, (action_id,))

        result = cursor.fetchone()
        conn.close()

        return result and result[0] == 'approved'

    @staticmethod
    def can_execute(action_id: str, conn: Optional[sqlite3.Connection] = None) -> bool:
        """Check if an action can be executed (approved and not yet executed)."""
        if conn is None:
            with closing(get_db_connection()) as connection:
                return ApprovalGate.can_execute(action_id, connection)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT status, approval_status FROM actions WHERE id = ?
        """, (action_id,))

        result = cursor.fetchone()
        return bool(result and result[0] == 'pending' and result[1] == 'approved')

    @staticmethod
    def decide_pending(action_id: str, fingerprint: str, reason: Optional[str] = None) -> Optional[Dict]:
        """Reject or approve and exclusively claim the exact reviewed action."""
        with closing(get_db_connection()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            pending = [
                item for item in ApprovalGate.get_pending_actions(conn)
                if item["action_id"] == action_id
            ]
            if len(pending) != 1 or pending[0]["fingerprint"] != fingerprint:
                raise PendingConflict("Action is no longer pending or has changed; refresh and review it again")
            if pending[0]["approval_id"] is None:
                ApprovalGate.create_approval_request(action_id, conn)
            if reason is not None:
                ApprovalGate.reject_action(action_id, reason, conn)
                return None
            ApprovalGate.approve_action(action_id, conn=conn)
            if not ApprovalGate.can_execute(action_id, conn):
                raise ValueError("Action is not approved for execution")
            updated = conn.execute(
                "UPDATE actions SET status = 'executing' "
                "WHERE id = ? AND status = 'pending' AND approval_status = 'approved'",
                (action_id,),
            )
            if updated.rowcount != 1:
                raise ValueError("Action could not be claimed for execution")
            return pending[0]
