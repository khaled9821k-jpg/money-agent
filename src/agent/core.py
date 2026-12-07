"""Core agent loop and state management."""
import uuid
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path

from ..db.schema import get_db_connection, init_db


class Plan:
    """Represents an execution plan."""

    def __init__(self, domain: str, title: str, description: str, 
                 estimated_cost: float, estimated_revenue: float,
                 actions: List[Dict], reasoning: str = ""):
        self.id = str(uuid.uuid4())
        self.domain = domain
        self.title = title
        self.description = description
        self.estimated_cost = estimated_cost
        self.estimated_revenue = estimated_revenue
        self.actions = actions
        self.reasoning = reasoning
        self.status = "draft"
        self.created_at = datetime.now().isoformat()

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "domain": self.domain,
            "title": self.title,
            "description": self.description,
            "estimated_cost": self.estimated_cost,
            "estimated_revenue": self.estimated_revenue,
            "actions": self.actions,
            "reasoning": self.reasoning,
            "status": self.status,
            "created_at": self.created_at,
        }

    def save(self, conn: Optional[sqlite3.Connection] = None) -> None:
        """Save plan to database."""
        if conn is None:
            with closing(get_db_connection()) as connection, connection:
                self.save(connection)
            return
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO plans 
            (id, domain, title, description, estimated_cost, estimated_revenue, 
             status, plan_json, reasoning)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            self.id, self.domain, self.title, self.description,
            self.estimated_cost, self.estimated_revenue,
            self.status, json.dumps(self.to_dict()), self.reasoning
        ))

    @staticmethod
    def load(plan_id: str) -> 'Plan':
        """Load plan from database."""
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT plan_json FROM plans WHERE id = ?", (plan_id,))
        result = cursor.fetchone()
        conn.close()

        if not result:
            raise ValueError(f"Plan {plan_id} not found")

        data = json.loads(result[0])
        plan = Plan(
            domain=data["domain"],
            title=data["title"],
            description=data["description"],
            estimated_cost=data["estimated_cost"],
            estimated_revenue=data["estimated_revenue"],
            actions=data["actions"],
            reasoning=data.get("reasoning", ""),
        )
        plan.id = data["id"]
        plan.status = data["status"]
        return plan


class Action:
    """Represents a single executable action within a plan."""

    def __init__(self, plan_id: str, step_number: int, action_type: str,
                 description: str, tool_name: str, tool_input: Dict,
                 estimated_cost: float = 0, cost_justification: Optional[Dict[str, str]] = None):
        self.id = str(uuid.uuid4())
        self.plan_id = plan_id
        self.step_number = step_number
        self.action_type = action_type
        self.description = description
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.estimated_cost = estimated_cost
        self.cost_justification = cost_justification
        self.status = "pending"
        self.approval_status = "pending_approval"
        self.result = None
        self.error = None

    def save(self, conn: Optional[sqlite3.Connection] = None) -> None:
        """Save action to database."""
        if conn is None:
            with closing(get_db_connection()) as connection, connection:
                self.save(connection)
            return
        cursor = conn.cursor()

        cursor.execute("""
            INSERT OR REPLACE INTO actions
            (id, plan_id, step_number, action_type, description, tool_name,
             tool_input, status, approval_status, cost, cost_justification)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            self.id, self.plan_id, self.step_number, self.action_type,
            self.description, self.tool_name, json.dumps(self.tool_input),
            self.status, self.approval_status, self.estimated_cost,
            json.dumps(self.cost_justification) if self.cost_justification is not None else None
        ))

    def mark_executed(self, result: Dict) -> None:
        """Mark action as executed."""
        self.status = "executed"
        self.result = result
        self.executed_at = datetime.now().isoformat()

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE actions
            SET status = ?, result = ?, executed_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (self.status, json.dumps(result), self.id))

        conn.commit()
        conn.close()

    def mark_failed(self, error: str) -> None:
        """Mark action as failed."""
        self.status = "failed"
        self.error = error

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE actions
            SET status = ?, error = ?
            WHERE id = ?
        """, (self.status, error, self.id))

        conn.commit()
        conn.close()

    @staticmethod
    def get_pending_approval() -> List['Action']:
        """Get all actions pending approval."""
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, plan_id, step_number, action_type, description,
                   tool_name, tool_input, approval_status, cost, cost_justification
            FROM actions
            WHERE approval_status = 'pending_approval'
            ORDER BY created_at ASC
        """)

        actions = []
        for row in cursor.fetchall():
            action = Action(
                plan_id=row[1],
                step_number=row[2],
                action_type=row[3],
                description=row[4],
                tool_name=row[5],
                tool_input=json.loads(row[6]),
                estimated_cost=row[8],
                cost_justification=json.loads(row[9]) if row[9] else None
            )
            action.id = row[0]
            action.approval_status = row[7]
            actions.append(action)

        conn.close()
        return actions


class AgentCore:
    """Main agent loop and orchestration."""

    def __init__(self):
        init_db()
        self.current_plan: Plan = None

    def create_plan(self, domain: str, title: str, description: str,
                   estimated_cost: float, estimated_revenue: float,
                   actions: List[Dict], reasoning: str = "") -> Plan:
        """Create a new execution plan."""
        plan = Plan(domain, title, description, estimated_cost, 
                   estimated_revenue, actions, reasoning)
        plan.save()
        return plan

    def create_plan_with_actions(self, data: Dict[str, Any]) -> Tuple[Plan, List[Action]]:
        """Save a generated plan and its approval requests atomically."""
        from ..approval.gate import ApprovalGate

        plan = Plan(**data)
        actions = [
            Action(plan_id=plan.id, **action_data)
            for action_data in data["actions"]
        ]
        with closing(get_db_connection()) as conn, conn:
            plan.save(conn)
            for action in actions:
                action.save(conn)
                ApprovalGate.create_approval_request(action.id, conn)
        return plan, actions

    def get_plan(self, plan_id: str) -> Plan:
        """Get a plan by ID."""
        return Plan.load(plan_id)

    def add_action_to_plan(self, plan_id: str, step_number: int,
                           action_type: str, description: str,
                           tool_name: str, tool_input: Dict,
                           estimated_cost: float = 0) -> Action:
        """Add an action to a plan."""
        action = Action(plan_id, step_number, action_type, description,
                       tool_name, tool_input, estimated_cost)
        action.save()
        return action

    def get_pending_approvals(self) -> List[Action]:
        """Get all actions pending approval."""
        return Action.get_pending_approval()

    def get_agent_state(self) -> Dict:
        """Get current agent state."""
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT COUNT(*) FROM plans WHERE status = 'active'
        """)
        active_plans = cursor.fetchone()[0]

        cursor.execute("""
            SELECT COUNT(*) FROM actions WHERE approval_status = 'pending_approval'
        """)
        pending_approvals = cursor.fetchone()[0]

        cursor.execute("""
            SELECT COUNT(*) FROM actions WHERE status = 'executed'
        """)
        completed_actions = cursor.fetchone()[0]

        conn.close()

        return {
            "active_plans": active_plans,
            "pending_approvals": pending_approvals,
            "completed_actions": completed_actions,
            "timestamp": datetime.now().isoformat(),
        }
