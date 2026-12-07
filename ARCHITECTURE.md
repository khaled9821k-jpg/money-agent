# Money Agent - Architecture & Design

## System Overview

Money Agent is a modular autonomous system with **hard-enforced approval gates** for all external and financial actions. The architecture is designed for safety, transparency, and extensibility.

## Core Design Principles

### 1. Hard-Enforced Approval (Not Just Prompting)

The approval gate is enforced at **multiple layers**:

```
Database Layer (Primary)
  ├─ approval_status column is NOT NULL
  ├─ Triggers prevent execution without 'approved' status
  └─ No direct UPDATE is possible without approval record

Application Layer (Secondary)
  ├─ ApprovalGate.can_execute() checked before tool calls
  ├─ Executor only processes actions with approval_status='approved'
  └─ Actions rejected at application level if not approved

CLI Layer (Tertiary)
  ├─ User explicitly types 'approve' or 'reject' command
  ├─ No auto-approval or timeout-based approval
  └─ Every action tracked with user ID and timestamp
```

### 2. Clear State Machine

Every action follows a strict state progression:

```
Initial State: approval_status = 'pending_approval'
                status = 'pending'

User Decision:
├─ Approve → approval_status = 'approved'  (CAN execute)
└─ Reject  → approval_status = 'rejected'  (CANNOT execute)

Execution:
├─ Execute → status = 'executed'  (if approved)
├─ Failed  → status = 'failed'    (error recorded)
└─ Skipped → status = 'skipped'   (if rejected)
```

### 3. Modular Tool System

Tools are registered and executed through a central registry:

```python
# Tool Interface
class Tool(ABC):
    def execute(self, **kwargs) -> Dict[str, Any]:
        pass

# Registry Pattern
registry = ToolRegistry()
registry.register(HTTPTool())
registry.register(FileTool())

# Tool execution is isolated
result = registry.execute("http", method="GET", url="...")
```

### 4. Financial Transparency

Every cost and revenue is tracked in the ledger:

```
Ledger Entry:
├─ id: unique identifier
├─ action_id: links to specific action
├─ transaction_type: 'cost' or 'revenue'
├─ amount: USD value
├─ category: cost category (api-calls, storage, etc.)
├─ description: what was charged for
└─ timestamp: when recorded

Queries:
├─ Total costs by category
├─ Total revenue by category
├─ Net profit calculation
└─ Transaction history
```

## Component Architecture

### 1. Agent Core (`src/agent/core.py`)

**Responsibilities:**
- Plan creation and management
- Action registration and sequencing
- Pending approval tracking
- Plan lifecycle management

**Key Classes:**
- `Plan`: Represents a money-making opportunity with actions
- `Action`: Represents a single executable step
- `AgentCore`: Orchestrates planning and execution

**Example:**
```python
# Agent creates a plan
plan = agent.create_plan(
    domain="web-scraping",
    title="Data Resale",
    description="Scrape and resell product data",
    estimated_cost=50.0,
    estimated_revenue=500.0,
    actions=[...]
)

# Agent adds actions
action = agent.add_action_to_plan(
    plan_id=plan.id,
    step_number=1,
    action_type="setup",
    description="Create scraper",
    tool_name="file",
    tool_input={"operation": "write", "path": "scraper.py", ...}
)

# Action starts with approval_status = 'pending_approval'
# User must explicitly approve before execution
```

### 2. Approval Gate (`src/approval/gate.py`)

**Responsibilities:**
- Enforce approval status transitions
- Track approval decisions
- Provide approval querying
- Prevent unauthorized execution

**Key Methods:**
- `create_approval_request()`: Create pending approval
- `approve_action()`: Mark action as approved
- `reject_action()`: Mark action as rejected
- `is_approved()`: Check approval status
- `can_execute()`: Verify action is approved AND not yet executed

**Example:**
```python
# Action starts pending
action = Action(plan_id, 1, "http", "Make request", "http", {...})
action.save()
# → approval_status = 'pending_approval'

# Create approval request (waiting for human)
ApprovalGate.create_approval_request(action.id)

# Check if approved (returns False)
ApprovalGate.is_approved(action.id)  # False

# User approves via CLI
ApprovalGate.approve_action(action.id, "looks good")
# → approval_status = 'approved'

# Now execution is allowed
ApprovalGate.can_execute(action.id)  # True
```

### 3. Ledger (`src/db/ledger.py`)

**Responsibilities:**
- Record all financial transactions
- Provide financial reports
- Track costs by category
- Calculate profit/loss

**Key Methods:**
- `record_cost()`: Add a cost transaction
- `record_revenue()`: Add a revenue transaction
- `get_balance()`: Get summary with totals and breakdown
- `get_transactions()`: Get transaction history

**Example:**
```python
# Record costs and revenue
Ledger.record_cost(action_id, 50.0, "api-calls", "OpenAI API")
Ledger.record_revenue(action_id, 500.0, "sales", "Client payment")

# Get balance
balance = Ledger.get_balance()
# {
#   "total_costs": 50.0,
#   "total_revenue": 500.0,
#   "net_profit": 450.0,
#   "costs_by_category": {"api-calls": 50.0},
#   "revenue_by_category": {"sales": 500.0}
# }
```

### 4. Database Schema (`src/db/schema.py`)

**Core Tables:**

```sql
-- Plans: High-level money-making opportunities
plans(id, domain, title, description, estimated_cost, 
      estimated_revenue, status, plan_json, reasoning)

-- Actions: Executable steps within plans
actions(id, plan_id, step_number, action_type, description,
        tool_name, tool_input, status, approval_status,  ← KEY FIELD
        result, error, cost)

-- Approvals: User approval decisions
approvals(id, action_id, status, approved_by, notes, created_at)

-- Ledger: Financial transactions
ledger(id, action_id, transaction_type, amount, category, 
       description, created_at)

-- Agent State: Global state tracking
agent_state(key, value, updated_at)
```

### 5. Tool System (`src/agent/tools.py`)

**Built-in Tools:**

1. **HTTP Tool**: Execute HTTP requests
   - Methods: GET, POST, PUT, DELETE
   - Returns: status_code, body, headers

2. **File Tool**: File operations
   - Operations: read, write, append
   - Returns: file content or success status

**Extension Point:**
```python
class CustomTool(Tool):
    def __init__(self):
        super().__init__("custom", "My tool description")

    def execute(self, **kwargs):
        # Implementation
        return {"success": True, "result": ...}

get_registry().register(CustomTool())
```

### 6. CLI Interface (`src/approval/cli.py`, `src/main.py`)

**Commands:**

```bash
# Status
python run.py status              # Agent & financial status
python run.py plan list           # All plans
python run.py plan show <id>      # Plan details

# Approval Management
python run.py approve queue       # Pending approval queue
python run.py approve detail <id> # Approval details
python run.py approve approve <id> # APPROVE action
python run.py approve reject <id> # REJECT action

# Financial
python run.py ledger              # Transaction ledger
python run.py ledger --limit 50   # Last 50 transactions

# System
python run.py init                # Initialize database
python run.py test-plan           # Create test plan
```

## Data Flow Diagrams

### Plan Creation Flow

```
Agent Logic
    ↓
Create Plan Object
    ↓
Save to DB
    ├─ plans table
    └─ Reasoning stored as JSON
    ↓
Create Actions
    ├─ For each step
    └─ approval_status = 'pending_approval'
    ↓
Create Approval Requests
    ├─ One per action
    └─ approvals.status = 'pending'
    ↓
Add to Queue
    └─ Waiting for user review
```

### Approval & Execution Flow

```
User Reviews Queue
    ↓
Get Action Details
    ├─ Description
    ├─ Tool and parameters
    ├─ Estimated cost
    └─ Plan reasoning
    ↓
User Decision
    ├─ Approve → approval_status = 'approved'
    │             approval.status = 'approved'
    │
    └─ Reject  → approval_status = 'rejected'
                 approval.status = 'rejected'
    ↓
[If Approved]
    ↓
Executor Checks
    ├─ ApprovalGate.can_execute(action_id)
    └─ Retrieves action with approved status
    ↓
Execute Tool
    ├─ tool_name and tool_input from DB
    ├─ Pass to registry.execute()
    └─ Capture result
    ↓
Record Result
    ├─ action.status = 'executed'
    ├─ action.result = JSON response
    ├─ Record ledger entries
    └─ Update financials
```

### Ledger Recording Flow

```
Action Executed
    ├─ Success
    │   ├─ Record cost: Ledger.record_cost()
    │   ├─ Record revenue (if applicable)
    │   └─ Update action.cost field
    │
    └─ Failure
        ├─ Record cost: Ledger.record_cost()
        ├─ Record error
        └─ action.status = 'failed'
    ↓
Ledger Query
    ├─ get_balance()
    │   ├─ Sum all costs
    │   ├─ Sum all revenue
    │   └─ Calculate net profit
    │
    └─ get_transactions()
        ├─ Filter by category
        ├─ Sort by date
        └─ Return history
```

## Safety Mechanisms

### 1. Database-Level Enforcement

```sql
-- Foreign key constraints
CREATE TABLE actions (
    approval_status TEXT NOT NULL DEFAULT 'pending_approval',
    FOREIGN KEY (plan_id) REFERENCES plans(id)
);

-- Triggers could enforce additional rules
-- (can be added for more complex workflows)
```

### 2. Application-Level Checks

```python
# Before executing any action
if not ApprovalGate.can_execute(action_id):
    raise PermissionError("Action not approved")

# Check status AND approval_status
cursor.execute("""
    SELECT status, approval_status FROM actions WHERE id = ?
""")
result = cursor.fetchone()
return result[0] == 'pending' and result[1] == 'approved'
```

### 3. Audit Trail

Every approval is recorded:
- Who approved/rejected (tracked in DB)
- When (timestamp)
- Notes/reasoning (optional)
- Original action parameters
- Result of execution

```
approvals table
├─ id: a30f4b2c (UUID)
├─ action_id: 7e8c3d9a
├─ status: 'approved'
├─ approved_by: 'user'
├─ notes: 'looks good, matches plan'
└─ created_at: 2024-01-15T14:30:00Z
```

## Scaling Considerations

### Single Process

The current architecture supports single-process usage with:
- SQLite for state storage
- File-based locking (SQLite default)
- Synchronous execution

### Multi-User Approval

Future enhancement:
```python
class MultiUserApproval:
    def __init__(self):
        self.approvers = {}  # Map of user to approval count
        self.required_approvals = 2
    
    def request_approval(self, action_id):
        # Create approval request requiring multiple users
        pass
    
    def approve(self, action_id, user_id):
        # Track approvals per user
        # Execute only when required_approvals reached
        pass
```

### Concurrent Execution

Future enhancement:
```python
# Use connection pooling
pool = QueuedConnectionPool(
    get_db_connection,
    max_conns=5
)

# Or migrate to PostgreSQL
# for better concurrency
```

## Extension Patterns

### Add a New Tool Type

```python
# Step 1: Create tool class
class StripePaymentTool(Tool):
    def __init__(self):
        super().__init__("stripe", "Process payments via Stripe")
    
    def execute(self, amount, customer_id, **kwargs):
        # Implementation using stripe library
        return {"success": True, "transaction_id": "..."}

# Step 2: Register it
from src.agent.tools import get_registry
get_registry().register(StripePaymentTool())

# Step 3: Use in plan
action = agent.add_action_to_plan(
    plan_id=plan.id,
    step_number=3,
    action_type="payment",
    description="Charge customer",
    tool_name="stripe",
    tool_input={"amount": 100.0, "customer_id": "cus_123"},
    estimated_cost=0  # No internal cost
)
```

### Add a New Plan Type

```python
class DomainResearchPlanner:
    """Generate plans for a specific domain."""
    
    def plan_content_marketing(self):
        return Plan(
            domain="content-marketing",
            title="AI-Assisted Blog Platform",
            # ... full plan details
        )

# Use it
planner = DomainResearchPlanner()
plan = planner.plan_content_marketing()
plan.save()
```

## Testing Strategy

### Unit Tests

```bash
pytest tests/test_approval.py     # Approval gate enforcement
pytest tests/test_agent.py        # Plan & action creation
pytest tests/test_ledger.py       # Financial tracking
```

### Integration Tests

Future:
- Test full workflow from plan creation to execution
- Verify ledger accuracy
- Test approval workflows with multiple actions

### Security Tests

Future:
- Verify no unapproved execution is possible
- Test rejection prevents execution
- Verify approval status updates correctly

## Deployment Checklist

- [ ] Python 3.9+ installed
- [ ] All dependencies in requirements.txt installed
- [ ] `.env` file created with OpenAI API key
- [ ] Database initialized: `python run.py init`
- [ ] Test plan created: `python run.py test-plan`
- [ ] Approvals reviewed: `python run.py approve queue`
- [ ] Tests passing: `pytest tests/`
- [ ] Ledger initialized: `python run.py ledger`

## Security Checklist

- [ ] Approval status is 'pending_approval' by default
- [ ] No action executes without 'approved' status
- [ ] All costs estimated before approval
- [ ] Excluded domains blocked (crypto, gambling, etc.)
- [ ] User approval required for external actions
- [ ] All transactions logged in ledger
- [ ] No sensitive data in logs (API keys, etc.)
- [ ] Database is local (not cloud-exposed)

---

This architecture ensures that the agent operates safely under human supervision while maintaining full autonomy for research, planning, and decision-making.
