"""Tests for approval gate."""
import pytest
import tempfile
from pathlib import Path

from src.approval.gate import ApprovalGate
from src.db.schema import init_db, get_db_connection
from src.agent.core import AgentCore, Plan, Action


@pytest.fixture
def temp_db():
    """Create temporary database for tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        import src.db.schema
        src.db.schema.DB_PATH = db_path
        init_db()
        yield db_path


def test_approval_gate_pending(temp_db):
    """Test that actions start in pending_approval state."""
    agent = AgentCore()
    plan = agent.create_plan(
        domain="test",
        title="Test Plan",
        description="Test description",
        estimated_cost=100.0,
        estimated_revenue=1000.0,
        actions=[]
    )

    action = agent.add_action_to_plan(
        plan_id=plan.id,
        step_number=1,
        action_type="test",
        description="Test action",
        tool_name="http",
        tool_input={"method": "GET", "url": "http://example.com"},
        estimated_cost=50.0
    )

    # Check approval status
    assert not ApprovalGate.is_approved(action.id)
    assert not ApprovalGate.can_execute(action.id)


def test_approval_gate_approve(temp_db):
    """Test approving an action."""
    agent = AgentCore()
    plan = agent.create_plan(
        domain="test",
        title="Test Plan",
        description="Test",
        estimated_cost=100.0,
        estimated_revenue=1000.0,
        actions=[]
    )

    action = agent.add_action_to_plan(
        plan_id=plan.id,
        step_number=1,
        action_type="test",
        description="Test action",
        tool_name="http",
        tool_input={},
        estimated_cost=50.0
    )

    # Approve the action
    ApprovalGate.approve_action(action.id, "looks good")

    # Check approval status
    assert ApprovalGate.is_approved(action.id)
    assert ApprovalGate.can_execute(action.id)


def test_approval_gate_reject(temp_db):
    """Test rejecting an action."""
    agent = AgentCore()
    plan = agent.create_plan(
        domain="test",
        title="Test Plan",
        description="Test",
        estimated_cost=100.0,
        estimated_revenue=1000.0,
        actions=[]
    )

    action = agent.add_action_to_plan(
        plan_id=plan.id,
        step_number=1,
        action_type="test",
        description="Test action",
        tool_name="http",
        tool_input={},
        estimated_cost=50.0
    )

    # Reject the action
    ApprovalGate.reject_action(action.id, "too risky")

    # Check approval status
    assert not ApprovalGate.is_approved(action.id)
    assert not ApprovalGate.can_execute(action.id)


def test_get_pending_approvals(temp_db):
    """Test retrieving pending approvals."""
    agent = AgentCore()
    plan = agent.create_plan(
        domain="test",
        title="Test Plan",
        description="Test",
        estimated_cost=100.0,
        estimated_revenue=1000.0,
        actions=[]
    )

    # Create multiple actions
    action_ids = []
    for i in range(3):
        action = agent.add_action_to_plan(
            plan_id=plan.id,
            step_number=i + 1,
            action_type="test",
            description=f"Test action {i+1}",
            tool_name="http",
            tool_input={},
            estimated_cost=10.0
        )
        ApprovalGate.create_approval_request(action.id)
        action_ids.append(action.id)

    # Approve one
    ApprovalGate.approve_action(action_ids[0])

    # Get pending
    pending = ApprovalGate.get_pending_approvals()
    assert {approval["action_id"] for approval in pending} == set(action_ids[1:])


def test_sample_plan_creates_approval_requests(temp_db):
    """The sample plan's actions should appear in the approval queue."""
    from src.main import test_plan

    test_plan()

    pending = ApprovalGate.get_pending_approvals()
    assert len(pending) == 3
    assert {approval["action_id"] for approval in pending} == {
        action.id for action in AgentCore().get_pending_approvals()
    }
