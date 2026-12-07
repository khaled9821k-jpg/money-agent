"""CLI interface for approvals and agent control."""
import typer
from typing import Optional
from rich.console import Console
from rich.panel import Panel
import json

from .gate import ApprovalGate
from ..db.schema import get_summary
from ..db.ledger import Ledger

app = typer.Typer()
console = Console()


@app.command()
def status() -> None:
    """Show agent status and pending approvals."""
    summary = get_summary()
    balance = Ledger.get_balance()

    console.print(Panel("🤖 Money Agent Status", expand=False))
    console.print(f"[bold]Active Plans:[/bold] {summary['active_plans']}")
    console.print(f"[bold]Pending Approvals:[/bold] {summary['pending_approvals']}")
    console.print()

    console.print(Panel("💰 Financial Summary", expand=False))
    console.print(f"[bold]Total Costs:[/bold] ${balance['total_costs']:.2f}")
    console.print(f"[bold]Total Revenue:[/bold] ${balance['total_revenue']:.2f}")
    console.print(f"[bold]Net Profit:[/bold] [green]${balance['net_profit']:.2f}[/green]" 
                  if balance['net_profit'] >= 0 else 
                  f"[bold]Net Profit:[/bold] [red]${balance['net_profit']:.2f}[/red]")
    console.print()

    if summary['pending_approvals'] > 0:
        console.print(Panel("⚠️  Pending Approvals Waiting for Review", expand=False))


@app.command()
def approve(action_id: str, notes: str = "") -> None:
    """Approve a pending action."""
    try:
        ApprovalGate.approve_action(action_id, notes)
        console.print(f"[green]✓ Approved action {action_id}[/green]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command()
def reject(action_id: str, reason: str = "") -> None:
    """Reject a pending action."""
    try:
        ApprovalGate.reject_action(action_id, reason)
        console.print(f"[yellow]✗ Rejected action {action_id}[/yellow]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command()
def queue() -> None:
    """Display pending approval queue."""
    pending = ApprovalGate.get_pending_approvals()

    if not pending:
        console.print("[green]No pending approvals![/green]")
        return

    console.print("[bold]Pending Approvals Queue[/bold]")
    for approval in pending:
        console.print()
        console.print(
            f"Action ID: {approval['action_id']}\n"
            f"Plan: {approval['plan_title']} ({approval['domain']})\n"
            f"Step {approval['step_number']}: {approval['action_description']}\n"
            f"Tool: {approval['tool_name']} | Estimated cost: ${approval['estimated_cost']:.2f}\n"
            f"Cost justification: {json.dumps(approval['cost_justification'], ensure_ascii=False) if approval['cost_justification'] else 'Not provided'}\n"
            f"Tool input: {approval['tool_input']}",
            markup=False,
        )

    console.print()
    console.print("Approve: python run.py approve approve <action_id>")
    console.print("Reject:  python run.py approve reject <action_id> --reason <reason>")


@app.command()
def detail(action_id: str) -> None:
    """Show detailed approval details."""
    pending = ApprovalGate.get_pending_approvals()
    approval = next((a for a in pending if a["action_id"] == action_id), None)

    if not approval:
        console.print(f"[red]Action {action_id} not found in pending queue[/red]")
        return

    console.print(Panel(f"📋 Action Details", expand=False))
    console.print(f"[bold]Action ID:[/bold] {approval['action_id']}")
    console.print(f"[bold]Plan:[/bold] {approval['plan_title']}")
    console.print(f"[bold]Domain:[/bold] {approval['domain']}")
    console.print(f"[bold]Description:[/bold] {approval['action_description']}")
    console.print(f"[bold]Tool:[/bold] {approval['tool_name']}")
    console.print(f"[bold]Estimated Cost:[/bold] ${approval['estimated_cost']:.2f}")
    console.print(f"Cost justification: {json.dumps(approval['cost_justification'], ensure_ascii=False) if approval['cost_justification'] else 'Not provided'}", markup=False)
    console.print()
    console.print("[bold]Tool Input:[/bold]")
    try:
        tool_input = json.loads(approval["tool_input"])
        console.print_json(data=tool_input)
    except:
        console.print(approval["tool_input"])


if __name__ == "__main__":
    app()
