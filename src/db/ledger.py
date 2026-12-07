"""Ledger system for financial accounting and tracking."""
import uuid
from datetime import datetime
from typing import List, Dict
from .schema import get_db_connection


class Ledger:
    """Financial ledger for tracking costs and revenue."""

    @staticmethod
    def record_cost(action_id: str, amount: float, category: str, description: str) -> str:
        """Record a cost transaction."""
        ledger_id = str(uuid.uuid4())
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO ledger (id, action_id, transaction_type, amount, category, description)
            VALUES (?, ?, 'cost', ?, ?, ?)
        """, (ledger_id, action_id, amount, category, description))

        conn.commit()
        conn.close()
        return ledger_id

    @staticmethod
    def record_revenue(action_id: str, amount: float, category: str, description: str) -> str:
        """Record a revenue transaction."""
        ledger_id = str(uuid.uuid4())
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO ledger (id, action_id, transaction_type, amount, category, description)
            VALUES (?, ?, 'revenue', ?, ?, ?)
        """, (ledger_id, action_id, amount, category, description))

        conn.commit()
        conn.close()
        return ledger_id

    @staticmethod
    def get_balance() -> Dict:
        """Get current financial balance."""
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT SUM(amount) FROM ledger WHERE transaction_type = 'cost'")
        total_costs = cursor.fetchone()[0] or 0.0

        cursor.execute("SELECT SUM(amount) FROM ledger WHERE transaction_type = 'revenue'")
        total_revenue = cursor.fetchone()[0] or 0.0

        cursor.execute("""
            SELECT category, SUM(amount) as total 
            FROM ledger 
            WHERE transaction_type = 'cost'
            GROUP BY category
        """)
        costs_by_category = {row[0]: row[1] for row in cursor.fetchall()}

        cursor.execute("""
            SELECT category, SUM(amount) as total 
            FROM ledger 
            WHERE transaction_type = 'revenue'
            GROUP BY category
        """)
        revenue_by_category = {row[0]: row[1] for row in cursor.fetchall()}

        conn.close()

        return {
            "total_costs": total_costs,
            "total_revenue": total_revenue,
            "net_profit": total_revenue - total_costs,
            "costs_by_category": costs_by_category,
            "revenue_by_category": revenue_by_category,
        }

    @staticmethod
    def get_transactions(limit: int = 50) -> List[Dict]:
        """Get recent transactions."""
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, action_id, transaction_type, amount, category, description, created_at
            FROM ledger
            ORDER BY created_at DESC
            LIMIT ?
        """, (limit,))

        transactions = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return transactions
