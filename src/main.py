"""Main entry point and CLI."""
import typer
from typing import Optional
from pathlib import Path
import os
import sqlite3

from google.genai.errors import APIError
from rich.console import Console

# Import approval CLI
from src.approval import cli as approval_cli
from src.approval.gate import ApprovalGate
from src.agent.core import AgentCore
from src.agent.llm import DEFAULT_GOAL, Planner
from src.db.schema import init_db, get_summary
from src.db.ledger import Ledger

app = typer.Typer(help="🤖 Money Agent - Autonomous AI agent for making money")
console = Console()

# Include approval commands
app.add_typer(approval_cli.app, name="approve", help="Manage action approvals")


@app.callback()
def startup():
    """Initialize database on startup."""
    init_db()


@app.command()
def status() -> None:
    """Show agent status."""
    summary = get_summary()
    balance = Ledger.get_balance()

    console.print("[bold cyan]🤖 Money Agent Status[/bold cyan]")
    console.print(f"  Active Plans: {summary['active_plans']}")
    console.print(f"  Pending Approvals: {summary['pending_approvals']}")
    console.print()
    console.print("[bold cyan]💰 Financial Summary[/bold cyan]")
    console.print(f"  Total Costs: ${balance['total_costs']:.2f}")
    console.print(f"  Total Revenue: ${balance['total_revenue']:.2f}")
    console.print(f"  Net Profit: ${balance['net_profit']:.2f}")


@app.command()
def init() -> None:
    """Initialize agent database."""
    init_db()
    console.print("[green]✓ Database initialized[/green]")


@app.command()
def test_plan() -> None:
    """Create a test plan to verify the system."""
    agent = AgentCore()

    # Create a sample plan
    plan = agent.create_plan(
        domain="web-scraping",
        title="Scrape and Resell Product Data",
        description="Scrape product data from public websites and package it for resale",
        estimated_cost=50.0,
        estimated_revenue=500.0,
        actions=[
            {
                "step": 1,
                "type": "setup",
                "description": "Create scraping script",
                "tool": "file",
                "params": {
                    "operation": "write",
                    "path": "scraper.py",
                    "content": "# Placeholder scraper"
                },
                "cost": 0
            },
            {
                "step": 2,
                "type": "execute",
                "description": "Run scraper on target website",
                "tool": "http",
                "params": {
                    "method": "GET",
                    "url": "https://example.com/api/products"
                },
                "cost": 25.0
            },
            {
                "step": 3,
                "type": "monetize",
                "description": "List data on data marketplace",
                "tool": "http",
                "params": {
                    "method": "POST",
                    "url": "https://example-marketplace.com/api/datasets"
                },
                "cost": 25.0
            }
        ],
        reasoning="High-margin data resale opportunity with minimal operational overhead"
    )

    console.print(f"[green]✓ Test plan created: {plan.id}[/green]")
    console.print(f"  Domain: {plan.domain}")
    console.print(f"  Title: {plan.title}")
    console.print(f"  Est. Cost: ${plan.estimated_cost}")
    console.print(f"  Est. Revenue: ${plan.estimated_revenue}")
    console.print(f"  ROI: {((plan.estimated_revenue - plan.estimated_cost) / plan.estimated_cost * 100):.1f}%")

    # Create actions
    for action_data in plan.actions:
        action = agent.add_action_to_plan(
            plan_id=plan.id,
            step_number=action_data["step"],
            action_type=action_data["type"],
            description=action_data["description"],
            tool_name=action_data["tool"],
            tool_input=action_data["params"],
            estimated_cost=action_data["cost"]
        )
        ApprovalGate.create_approval_request(action.id)
        console.print(f"  → Action {action.id[:8]}: {action.description}")

    console.print()
    console.print("[bold]Next steps:[/bold]")
    console.print(f"  1. Review plan: [cyan]python -m src.main plan show {plan.id}[/cyan]")
    console.print(f"  2. Check pending approvals: [cyan]python -m src.main approve queue[/cyan]")


@app.command()
def plan(
    command: Optional[str] = typer.Argument(None, help="Omit to generate a plan, or use show|list"),
    plan_id: Optional[str] = typer.Argument(None, help="Plan ID"),
) -> None:
    """Generate a Gemini plan or manage existing plans."""
    agent = AgentCore()

    if command is None:
        try:
            data = Planner().generate_plan(DEFAULT_GOAL)
            generated_plan, actions = agent.create_plan_with_actions(data)
        except (ValueError, APIError, sqlite3.Error) as exc:
            console.print(f"Could not generate or save plan: {exc}", markup=False)
            raise typer.Exit(code=1)

        console.print(f"Plan: {generated_plan.title}", markup=False)
        console.print(f"ID: {generated_plan.id}", markup=False)
        console.print(f"Niche: {generated_plan.domain}", markup=False)
        console.print(f"Description: {generated_plan.description}", markup=False)
        console.print(f"Estimated cost: ${generated_plan.estimated_cost:.2f}", markup=False)
        console.print(f"Estimated revenue: ${generated_plan.estimated_revenue:.2f}", markup=False)
        console.print(f"Assumptions and risks: {generated_plan.reasoning}", markup=False)
        console.print("Pending actions (none executed):")
        for action in actions:
            console.print(
                f"  {action.step_number}. {action.description} "
                f"| {action.tool_name} | ${action.estimated_cost:.2f} | {action.id}",
                markup=False,
            )
            if action.cost_justification:
                console.print(f"    Cost justification: {action.cost_justification}", markup=False)
        console.print("Review complete action inputs with: python run.py approve queue")
    elif command == "show" and plan_id:
        try:
            plan = agent.get_plan(plan_id)
            console.print(f"[bold cyan]📋 Plan: {plan.title}[/bold cyan]")
            console.print(f"  ID: {plan.id}")
            console.print(f"  Domain: {plan.domain}")
            console.print(f"  Description: {plan.description}")
            console.print(f"  Est. Cost: ${plan.estimated_cost}")
            console.print(f"  Est. Revenue: ${plan.estimated_revenue}")
            if plan.estimated_cost > 0:
                console.print(f"  ROI: {((plan.estimated_revenue - plan.estimated_cost) / plan.estimated_cost * 100):.1f}%")
            else:
                console.print("  ROI: N/A (zero estimated cost)")
            console.print(f"  Reasoning: {plan.reasoning}")
            console.print(f"  Actions: {len(plan.actions)}")
        except (ValueError, sqlite3.Error) as exc:
            console.print(f"Error: {exc}", markup=False)
            raise typer.Exit(code=1)
    elif command == "list":
        # List plans from DB
        from src.db.schema import get_db_connection
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, title, domain, status, estimated_cost, estimated_revenue FROM plans LIMIT 10")
        plans = cursor.fetchall()
        conn.close()

        if plans:
            console.print("[bold cyan]📋 Recent Plans[/bold cyan]")
            for p in plans:
                roi = ((p[5] - p[4]) / p[4] * 100) if p[4] > 0 else 0
                console.print(f"  {p[0][:8]} | {p[1][:30]} | {p[2]} | {p[3]} | ROI: {roi:.1f}%")
        else:
            console.print("[yellow]No plans found[/yellow]")
    else:
        console.print("[red]Usage: plan | plan show <plan_id> | plan list[/red]")
        raise typer.Exit(code=1)


@app.command()
def ledger(limit: int = 20) -> None:
    """Show recent ledger entries."""
    transactions = Ledger.get_transactions(limit)
    balance = Ledger.get_balance()

    console.print("[bold cyan]📊 Ledger[/bold cyan]")
    console.print(f"  Total Costs: ${balance['total_costs']:.2f}")
    console.print(f"  Total Revenue: ${balance['total_revenue']:.2f}")
    console.print(f"  Net Profit: ${balance['net_profit']:.2f}")
    console.print()

    if transactions:
        console.print("[bold]Recent Transactions:[/bold]")
        for t in transactions[:10]:
            ttype = "[green]+[/green]" if t["transaction_type"] == "revenue" else "[red]-[/red]"
            console.print(f"  {ttype} ${t['amount']:.2f} | {t['category']} | {t['description']}")
    else:
        console.print("[yellow]No transactions[/yellow]")


if __name__ == "__main__":
    app()
