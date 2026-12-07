"""Tests for ledger."""
import pytest
import tempfile
from pathlib import Path

from src.db.ledger import Ledger
from src.db.schema import init_db, get_db_connection
from src.agent.core import AgentCore


@pytest.fixture
def temp_db():
    """Create temporary database for tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        import src.db.schema
        src.db.schema.DB_PATH = db_path
        init_db()
        yield db_path


def test_record_cost(temp_db):
    """Test recording a cost."""
    ledger_id = Ledger.record_cost(
        action_id="test-action-1",
        amount=50.0,
        category="api-calls",
        description="Gemini API calls"
    )

    assert ledger_id is not None
    balance = Ledger.get_balance()
    assert balance["total_costs"] == 50.0


def test_record_revenue(temp_db):
    """Test recording revenue."""
    ledger_id = Ledger.record_revenue(
        action_id="test-action-1",
        amount=500.0,
        category="sales",
        description="Product sales"
    )

    assert ledger_id is not None
    balance = Ledger.get_balance()
    assert balance["total_revenue"] == 500.0


def test_net_profit(temp_db):
    """Test net profit calculation."""
    Ledger.record_cost("action-1", 100.0, "costs", "Initial cost")
    Ledger.record_revenue("action-2", 500.0, "revenue", "Sales")

    balance = Ledger.get_balance()
    assert balance["total_costs"] == 100.0
    assert balance["total_revenue"] == 500.0
    assert balance["net_profit"] == 400.0


def test_costs_by_category(temp_db):
    """Test categorizing costs."""
    Ledger.record_cost("action-1", 50.0, "api", "API calls")
    Ledger.record_cost("action-2", 30.0, "storage", "Storage")
    Ledger.record_cost("action-3", 20.0, "api", "More API calls")

    balance = Ledger.get_balance()
    assert balance["costs_by_category"]["api"] == 70.0
    assert balance["costs_by_category"]["storage"] == 30.0


def test_get_transactions(temp_db):
    """Test retrieving transactions."""
    Ledger.record_cost("action-1", 50.0, "api", "Test cost")
    Ledger.record_revenue("action-2", 500.0, "sales", "Test revenue")

    transactions = Ledger.get_transactions(limit=10)
    assert len(transactions) == 2
    assert any(t["transaction_type"] == "cost" for t in transactions)
    assert any(t["transaction_type"] == "revenue" for t in transactions)
