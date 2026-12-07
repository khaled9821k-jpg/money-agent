# Money Agent - Setup & Quick Start Guide

## Prerequisites

Before running the Money Agent, ensure you have:

1. **Python 3.9+** installed (download from python.org)
2. **pip** (usually installed with Python)
3. **Gemini API Key** (from aistudio.google.com/apikey)
4. **Git** (optional, for version control)

## Installation Steps

### 1. Set Up Python Environment

```bash
# Navigate to project directory
cd money-agent

# Create a virtual environment (recommended)
python -m venv venv

# Activate virtual environment
# On Windows:
venv\Scripts\activate
# On macOS/Linux:
source venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment

```bash
# Copy the example .env file
cp .env.example .env

# Edit .env with your settings
# Replace your-gemini-api-key-here with your actual GEMINI_API_KEY
```

### 4. Initialize Database

```bash
python run.py init
```

## Local Web Dashboard

From the project directory on Windows, run:

```powershell
.\venv\Scripts\python.exe -m uvicorn src.dashboard:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 and enter the access code shown in the server
terminal. Keep the code private and don't expose the server outside localhost.
Use **Generate New Plan** to call Gemini, then review the complete tool inputs
before approving and executing or rejecting each action. Generation does not
execute actions. A stopped server may leave an action marked `executing`; check
its external outcome before attempting any recovery.

The ledger shows recorded transactions, not the plan's cost or revenue
estimates. Estimates are not automatically entered as actual transactions.

## Generate a Plan

### Create and Review Your First Plan

```bash
python run.py plan
```

Gemini chooses a niche and generates a plan. The command displays speculative
cost and revenue estimates and saves each action for approval; it does not
execute the actions. Gemini API usage may incur charges.

The planner rejects known test and placeholder endpoints and requires each paid
action to explain its expense, price basis, necessity, and free alternatives.
These checks do not verify that a real-looking URL exists or that estimates and
justifications are accurate. Review them before approval. Existing actions are
not changed by the new validation.

For an offline sample instead, run `python run.py test-plan`.

### Check What's Pending Approval

```bash
python run.py approve queue
```

The queue shows each full action ID, description, tool input and estimated cost.

### Review a Specific Action

```bash
# Replace ACTION_ID with an actual ID from the queue
python run.py approve detail ACTION_ID

# Shows action details including tool input and cost
```

### Approve or Reject Actions

```bash
# APPROVE an action (it can now be executed)
python run.py approve approve ACTION_ID --notes "looks good"

# REJECT an action (it will be skipped)
python run.py approve reject ACTION_ID --reason "too expensive"
```

### View Your Status

```bash
python run.py status

# Output:
# 🤖 Money Agent Status
#   Active Plans: 1
#   Pending Approvals: 1
# 
# 💰 Financial Summary
#   Total Costs: $0.00
#   Total Revenue: $0.00
#   Net Profit: $0.00
```

### View Financial Ledger

```bash
python run.py ledger

# Output:
# 📊 Ledger
#   Total Costs: $50.00
#   Total Revenue: $0.00
#   Net Profit: -$50.00
# 
# Recent Transactions:
#   - $25.00 | api-calls | External API request
#   - $25.00 | services | Third-party service fee
```

## Understanding the Approval Gate

The key safety feature of Money Agent is its **hard-enforced approval gate**:

1. **Every action starts PENDING** - cannot be executed
2. **You review in CLI** - check costs, descriptions, and reasoning
3. **You explicitly APPROVE** - only then can it run
4. **OR you REJECT** - it's skipped and marked as rejected

This is **not bypassed by code** - it's enforced at the database level.

```
[Action Created]
       ↓
[Waiting for Approval] ← YOU ARE HERE
       ↓
   Your Choice
   ├─→ Approve → [Ready to Execute]
   └─→ Reject  → [Skipped]
```

## Project Layout

```
money-agent/
├── src/                    # Main code
│   ├── agent/
│   │   ├── core.py        # Agent logic & plans
│   │   └── tools.py       # Available tools (HTTP, File, etc.)
│   ├── approval/
│   │   ├── gate.py        # Approval enforcement
│   │   └── cli.py         # Approval UI commands
│   ├── db/
│   │   ├── schema.py      # Database tables
│   │   └── ledger.py      # Financial tracking
│   └── main.py            # CLI entry point
├── tests/                  # Test suite
├── data/
│   └── agent.db           # SQLite database (created automatically)
├── requirements.txt        # Python dependencies
├── .env.example            # Configuration template
├── README.md              # Full documentation
└── run.py                 # Quick start script
```

## Common Commands Cheat Sheet

```bash
# System
python run.py init              # Initialize database
python run.py status            # Show current status
python run.py test-plan         # Create a sample plan

# Review & Approve
python run.py approve queue     # List pending actions
python run.py approve detail ID # View action details
python run.py approve approve ID # Approve an action
python run.py approve reject ID # Reject an action

# Management
python run.py plan list         # List all plans
python run.py plan show ID      # View plan details
python run.py ledger            # Show financial ledger

# Testing
pytest tests/                   # Run all tests
pytest tests/test_approval.py   # Test approval system
```

## Example Workflow

### Scenario: Agent finds a content marketing opportunity

**Step 1:** Agent researches and creates a plan
```
Domain: Content Marketing
Title: AI-Assisted Blog Content
Cost: $200 | Revenue: $2,000 | ROI: 900%
```

**Step 2:** You view pending actions
```bash
$ python run.py approve queue
# Shows 5 actions, mostly research (free) + 1 paid API call ($100)
```

**Step 3:** You review and approve
```bash
$ python run.py approve detail action-123
# Shows full plan details, tool input, estimated costs

$ python run.py approve approve action-123
# ✓ Approved - action can now execute
```

**Step 4:** CLI approval records your decision without executing the action.
In the dashboard, **Approve & Execute** approves and runs that single action.

**Step 5:** You track results
```bash
$ python run.py ledger
# Shows $200 spent, revenue pending from client deliverables
```

## Troubleshooting

### "Module not found" error
```bash
# Ensure virtual environment is activated and dependencies installed
source venv/bin/activate  # macOS/Linux
venv\Scripts\activate     # Windows
pip install -r requirements.txt
```

### "Database locked" error
- Close other database access
- Restart the application

### "Gemini API key error"
- Check `.env` file has `GEMINI_API_KEY` set correctly
- Ensure key is active in aistudio.google.com

### "No pending approvals" when you expected some
- Check database was initialized: `python run.py init`
- Create test plan first: `python run.py test-plan`

## Next Steps

1. ✅ Install Python and dependencies
2. ✅ Create `.env` with your Gemini API key
3. ✅ Run `python run.py init`
4. ✅ Run `python run.py test-plan` to create a sample
5. ✅ Review with `python run.py approve queue`
6. ✅ Practice approving/rejecting actions
7. ✅ Run tests: `pytest tests/`
8. ✅ Read full README.md for architecture details

## Support

- Check **README.md** for full documentation
- Review **test files** in `tests/` for usage examples
- Database is at `data/agent.db` (can query directly with sqlite3)
- All actions logged in database with timestamps

---

**You're ready to build an autonomous AI-powered money-making agent!** 🚀
