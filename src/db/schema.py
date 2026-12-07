"""Database schema and initialization."""
import sqlite3
from pathlib import Path
from typing import Optional
from datetime import datetime
from ..config import database_path

DB_PATH = database_path()


def get_db_connection() -> sqlite3.Connection:
    """Get or create database connection."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Initialize database schema."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # Plans table - execution plans created by the agent
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS plans (
            id TEXT PRIMARY KEY,
            domain TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            estimated_cost REAL NOT NULL,
            estimated_revenue REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            plan_json TEXT NOT NULL,
            reasoning TEXT
        )
    """)

    # Actions table - individual executable steps
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS actions (
            id TEXT PRIMARY KEY,
            plan_id TEXT NOT NULL,
            step_number INTEGER NOT NULL,
            action_type TEXT NOT NULL,
            description TEXT NOT NULL,
            tool_name TEXT NOT NULL,
            tool_input TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            approval_status TEXT NOT NULL DEFAULT 'pending_approval',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            executed_at TIMESTAMP,
            result TEXT,
            error TEXT,
            cost REAL DEFAULT 0,
            cost_justification TEXT,
            FOREIGN KEY (plan_id) REFERENCES plans(id)
        )
    """)
    action_columns = {row[1] for row in cursor.execute("PRAGMA table_info(actions)")}
    if "cost_justification" not in action_columns:
        cursor.execute("ALTER TABLE actions ADD COLUMN cost_justification TEXT")

    # Approvals table - tracks approval decisions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS approvals (
            id TEXT PRIMARY KEY,
            action_id TEXT NOT NULL,
            status TEXT NOT NULL,
            approved_by TEXT DEFAULT 'user',
            notes TEXT,
            decided_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (action_id) REFERENCES actions(id)
        )
    """)
    approval_columns = {row[1] for row in cursor.execute("PRAGMA table_info(approvals)")}
    if "decided_at" not in approval_columns:
        cursor.execute("ALTER TABLE approvals ADD COLUMN decided_at TIMESTAMP")

    # Ledger table - financial accounting
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ledger (
            id TEXT PRIMARY KEY,
            action_id TEXT,
            transaction_type TEXT NOT NULL,
            amount REAL NOT NULL,
            currency TEXT DEFAULT 'USD',
            category TEXT NOT NULL,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (action_id) REFERENCES actions(id)
        )
    """)

    # Agent state table - tracks overall agent state
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS agent_state (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


def get_summary() -> dict:
    """Get database summary stats."""
    conn = get_db_connection()
    cursor = conn.cursor()

    summary = {}

    cursor.execute("SELECT COUNT(*) FROM plans WHERE status = 'active'")
    summary["active_plans"] = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM actions WHERE approval_status = 'pending_approval'")
    summary["pending_approvals"] = cursor.fetchone()[0]

    cursor.execute("SELECT SUM(amount) FROM ledger WHERE transaction_type = 'cost'")
    result = cursor.fetchone()[0]
    summary["total_costs"] = result if result else 0.0

    cursor.execute("SELECT SUM(amount) FROM ledger WHERE transaction_type = 'revenue'")
    result = cursor.fetchone()[0]
    summary["total_revenue"] = result if result else 0.0

    conn.close()

    summary["net_profit"] = summary["total_revenue"] - summary["total_costs"]

    return summary
