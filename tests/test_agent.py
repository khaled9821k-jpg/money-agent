"""Tests for agent core."""
import pytest
import tempfile
from pathlib import Path

from src.agent.core import AgentCore, Plan, Action
from src.db.schema import init_db


@pytest.fixture
def temp_db():
    """Create temporary database for tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        import src.db.schema
        src.db.schema.DB_PATH = db_path
        init_db()
        yield db_path


def test_plan_creation(temp_db):
    """Test creating a plan."""
    agent = AgentCore()
    plan = agent.create_plan(
        domain="web-scraping",
        title="Scrape Product Data",
        description="Scrape and resell product data",
        estimated_cost=50.0,
        estimated_revenue=500.0,
        actions=[]
    )

    assert plan.id is not None
    assert plan.domain == "web-scraping"
    assert plan.title == "Scrape Product Data"
    assert plan.status == "draft"


def test_plan_save_and_load(temp_db):
    """Test saving and loading a plan."""
    agent = AgentCore()
    plan = agent.create_plan(
        domain="web-scraping",
        title="Test Plan",
        description="Test",
        estimated_cost=100.0,
        estimated_revenue=1000.0,
        actions=[]
    )

    # Load the plan
    loaded_plan = agent.get_plan(plan.id)
    assert loaded_plan.id == plan.id
    assert loaded_plan.title == plan.title
    assert loaded_plan.domain == plan.domain


def test_action_creation(temp_db):
    """Test creating an action."""
    agent = AgentCore()
    plan = agent.create_plan(
        domain="test",
        title="Test",
        description="Test",
        estimated_cost=100.0,
        estimated_revenue=1000.0,
        actions=[]
    )

    action = agent.add_action_to_plan(
        plan_id=plan.id,
        step_number=1,
        action_type="http",
        description="Make a request",
        tool_name="http",
        tool_input={"method": "GET", "url": "http://example.com"},
        estimated_cost=25.0
    )

    assert action.id is not None
    assert action.tool_name == "http"
    assert action.status == "pending"
    assert action.approval_status == "pending_approval"


def test_get_pending_approvals(temp_db):
    """Test getting pending approvals."""
    agent = AgentCore()
    plan = agent.create_plan(
        domain="test",
        title="Test",
        description="Test",
        estimated_cost=100.0,
        estimated_revenue=1000.0,
        actions=[]
    )

    # Add actions
    for i in range(2):
        agent.add_action_to_plan(
            plan_id=plan.id,
            step_number=i + 1,
            action_type="test",
            description=f"Action {i+1}",
            tool_name="http",
            tool_input={},
            estimated_cost=10.0
        )

    pending = agent.get_pending_approvals()
    assert len(pending) == 2


def test_agent_state(temp_db):
    """Test getting agent state."""
    agent = AgentCore()
    state = agent.get_agent_state()

    assert "active_plans" in state
    assert "pending_approvals" in state
    assert "completed_actions" in state
    assert state["active_plans"] == 0
    assert state["pending_approvals"] == 0
