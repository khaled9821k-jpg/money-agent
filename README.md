# 🤖 Money Agent - Autonomous AI-Powered Money-Making Agent

A standalone autonomous AI agent that identifies profitable niches, creates complete execution plans, and executes them—all with hard-enforced human approval gates for external and financial actions.

## Overview

Money Agent is designed to:

1. **Identify Opportunities**: Autonomously research and choose viable money-making niches
2. **Create Plans**: Design complete, actionable execution plans with cost/revenue estimates
3. **Request Approval**: Pause before any external or financial action and wait for human approval
4. **Execute Safely**: Only proceed with approved actions, with full tracking and accounting
5. **Track Financials**: Maintain a complete ledger of costs and revenue

## Architecture

### Core Components

- **Agent Core** (`src/agent/core.py`): Main agent loop, plan creation, and action management
- **Approval Gate** (`src/approval/gate.py`): Hard-enforced approval system with state machine
- **Ledger** (`src/db/ledger.py`): Financial accounting and transaction tracking
- **Database** (`src/db/schema.py`): SQLite-based persistent state
- **CLI** (`src/approval/cli.py`, `src/main.py`): User interface for approvals and control

### Data Flow

```
Agent Research → Plan Creation → Action Registration → Approval Queue → User Review
                                                              ↓
                                                        [PENDING APPROVAL]
                                                              ↓
                                       User Approve/Reject → Action Execution
                                                              ↓
                                           Result Logging + Ledger Update
```

## Project Structure

```
money-agent/
├── src/
│   ├── agent/
│   │   ├── core.py          # Agent loop and plan management
│   │   └── tools.py         # Tool registry and built-in tools
│   ├── approval/
│   │   ├── gate.py          # Approval gate logic
│   │   └── cli.py           # CLI for approvals
│   ├── db/
│   │   ├── schema.py        # Database schema and init
│   │   └── ledger.py        # Financial ledger
│   └── main.py              # CLI entry point
├── tests/
│   ├── test_agent.py        # Agent core tests
│   ├── test_approval.py     # Approval gate tests
│   └── test_ledger.py       # Ledger tests
├── data/
│   └── agent.db             # SQLite database (auto-created)
├── requirements.txt
├── .env.example
└── README.md
```

## Setup

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Initialize Database

```bash
python -m src.main init
```

### 3. Set Environment Variables

```bash
cp .env.example .env
# Edit .env with your Gemini API key and preferences
```

## Usage

### Local Web Dashboard

Start the dashboard from the project directory:

```powershell
.\venv\Scripts\python.exe -m uvicorn src.dashboard:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 and enter the access code printed in the server
terminal. Unless `DASHBOARD_ACCESS_CODE` is set, a temporary code is generated
on each restart and access is restricted to localhost. A configured strong code
also enables remote HTTPS access in development; protect it like a password.
`ALLOW_PUBLIC_DASHBOARD=true` alone cannot enable remote access without a
configured code. Use production mode for a public deployment.

Choose **Generate New Plan** and optionally enter a goal; a blank goal uses
the default first-cycle objective. Gemini may make one additional request to
replace a plan containing an invalid or disallowed HTTP action with file
deliverables; each request may incur charges. Then review each action's complete tool input before choosing
**Approve & Execute** or entering a reason and rejecting it. Approval executes
that one action immediately; generated plans do not execute automatically.
HTTP redirects are not followed automatically; review the destination before
approving another request.
HTTP actions require valid HTTPS URLs without embedded credentials, including
previously saved actions. Invalid existing actions fail instead of executing.
The **Generated files / outputs** section previews UTF-8 text (or binary data
as hex) and downloads files from `DATA_DIR/outputs`. Previews are limited to
the first 256 KiB; downloads contain the complete file. Linked files and
directories are not exposed.
If execution is interrupted, an action may remain marked `executing`: check
the external outcome before taking any further action. Estimates are not
automatically recorded as actual costs or revenue in the ledger.

### Generate a Gemini Plan

```bash
python run.py plan
```

Gemini chooses a niche and generates a plan with estimated costs and revenue.
The estimates are not guarantees. Actions are saved for approval, not executed.
Review them with `python run.py approve queue`; Gemini API usage may incur charges.
On 503 errors, the planner retries with bounded exponential backoff and then
tries the ordered `GEMINI_FALLBACK_MODELS` list. See `CONFIG.md` for defaults,
limits, and how to disable fallback.
Known test and placeholder endpoints are rejected, and paid actions must
explain their cost and free alternatives. Validation cannot prove that a
real-looking endpoint exists or that an estimate is accurate; verify both
before approving. Existing actions are not modified.

### Cloud deployment (Render)

The included `render.yaml` deploys one Docker web service with a 1 GB persistent
disk. Render charges for the selected paid service and disk; check current
pricing before deploying. Other providers need an equivalent persistent volume,
HTTPS proxy, and the same environment variables.

1. Put the project in a private Git repository and connect it to Render.
   Never commit `.env`, keys, databases, or generated files.
2. In Render, create a **Blueprint** from that repository. The blueprint sets
   `APP_ENV=production`, `DATA_DIR=/data`, and `DATABASE_PATH=/data/agent.db`.
3. Enter `GEMINI_API_KEY`, a unique random `DASHBOARD_ACCESS_CODE`, the public
   HTTPS `DASHBOARD_ORIGIN` (for example `https://your-service.onrender.com`,
   with no path or trailing slash), and `FORWARDED_ALLOW_IPS` in Render's
   environment settings. Generate the access code locally with
   `python -c "import secrets; print(secrets.token_urlsafe(32))"` and keep it
   private. Codes must be 32–256 printable ASCII characters without spaces,
   with at least 12 distinct characters. The length check alone does not ensure
   randomness.
4. **Verify the proxy trust boundary before exposing the service.**
   Set `FORWARDED_ALLOW_IPS` to the verified source IPs or CIDR ranges of your
   provider's TLS-terminating proxies, separated by commas. Only those peers
   may supply `X-Forwarded-Proto`; production rejects non-HTTPS requests and
   wrong hosts. Do not use `*` unless the platform guarantees that *only*
   trusted proxies can connect to the app port, including over private networks.
   If your provider cannot supply or enforce a safe proxy boundary, do not
   deploy this configuration publicly; use a provider or private gateway that
   can. The default trusts loopback only. Public IP restrictions or an
   identity-aware proxy are recommended as additional protection.
   Remote development access also requires HTTPS and the same trusted-proxy
   configuration, but production additionally requires the fixed
   `DASHBOARD_ORIGIN` and applies the production HTTP-action restrictions.
5. Deploy, confirm the disk is mounted, and open the exact HTTPS URL configured
   in `DASHBOARD_ORIGIN`. If Render assigns a different URL after creation,
   update that variable and redeploy. `/healthz` is an unauthenticated health
   check; the dashboard and API require the access code. Five failed login
   attempts temporarily block all logins for five minutes.

The container reads `PORT` and binds `0.0.0.0`; its default command is
`python -m src.server`. It starts as root only to make the data directory
writable, then drops to UID/GID 10001 before serving. Existing files on an
imported disk must already be readable and writable by UID 10001. The mounted
volume must be private to the service; do not allow untrusted users or
processes to modify it.

Generated file actions read and write only under `DATA_DIR/outputs`; their
paths are relative to that directory, which the dashboard displays before
approval. Older actions pointing elsewhere will fail rather than access files
outside it. Production HTTP actions are disabled by default; to permit them,
set `HTTP_ALLOWED_HOSTS` to a comma-separated list of exact trusted hostnames.
Only HTTPS on port 443 is permitted, and redirects are not followed. Trust
only hosts whose DNS and services you consider safe: this allowlist is not a
network sandbox and does not prevent DNS rebinding or protect internal networks
from an allowed host. Restrict outbound access separately where possible.

Keep one service instance and one worker: sessions and login throttling are
in-memory, and SQLite plus one disk is not a horizontally scaled database.
Only paths on the mounted disk persist across redeployments. Use provider disk
snapshots and independent backups; take a consistent SQLite backup using its
backup API (or stop the service before copying the database and output
directory). Test restoration before relying on backups. Restoring a snapshot
can restore older approval states: inspect any pending or `executing` actions
and their real-world outcomes before acting.

### Create a Test Plan

```bash
python -m src.main test-plan
```

This creates a sample plan with multiple actions waiting for approval.

### Check Agent Status

```bash
python -m src.main status
```

Shows current plans, pending approvals, and financial summary.

### View Pending Approvals Queue

```bash
python -m src.main approve queue
```

Lists all actions waiting for your approval with estimated costs.

### Inspect an Action

```bash
python -m src.main approve detail <action_id>
```

Shows full details of an action including tool input and cost.

### Approve an Action

```bash
python -m src.main approve approve <action_id> -n "looks good"
```

Marks action as approved. It will execute once the agent runs.

### Reject an Action

```bash
python -m src.main approve reject <action_id> -r "too risky"
```

Rejects the action and prevents execution.

### View Financial Ledger

```bash
python -m src.main ledger
```

Shows all costs, revenue, and net profit.

### Run Tests

```bash
pytest tests/
```

Runs all unit tests with temporary database.

## Approval Gate System

The approval gate is **hard-enforced in code** and cannot be bypassed:

1. **Every action starts in `pending_approval` state**
2. **Agents cannot execute actions unless `approval_status == 'approved'`**
3. **CLI commands enforce the approval check**
4. **Database constraints prevent state transitions without approval**

### State Machine

```
[Draft Plan]
     ↓
[Actions Created: pending_approval]
     ↓
  [User Reviews]
     ↓
  Approve ──→ [approved] ──→ [executed]
     ↓
  Reject ──→ [rejected]
```

## Database Schema

### Plans Table
- `id`: UUID (PRIMARY KEY)
- `domain`: Target niche (e.g., "web-scraping", "content-marketing")
- `title`: Plan title
- `description`: Full description
- `estimated_cost`: Projected costs in USD
- `estimated_revenue`: Projected revenue in USD
- `status`: "draft", "active", "completed", "paused"
- `plan_json`: Full plan as JSON for versioning
- `reasoning`: Why this plan was chosen

### Actions Table
- `id`: UUID (PRIMARY KEY)
- `plan_id`: Foreign key to plans
- `step_number`: Order within plan
- `action_type`: "research", "setup", "execute", "monetize", etc.
- `description`: What this action does
- `tool_name`: Which tool to use (e.g., "http", "file")
- `tool_input`: JSON parameters for the tool
- `status`: "pending", "executed", "failed"
- `approval_status`: **"pending_approval", "approved", "rejected"** (KEY!)
- `result`: Execution result JSON
- `error`: Error message if failed
- `cost`: Actual cost incurred

### Approvals Table
- `id`: UUID (PRIMARY KEY)
- `action_id`: Foreign key to actions
- `status`: "pending", "approved", "rejected"
- `notes`: User notes/reasoning
- `created_at`: When approval was requested

### Ledger Table
- `id`: UUID (PRIMARY KEY)
- `action_id`: Foreign key to actions
- `transaction_type`: "cost" or "revenue"
- `amount`: Amount in USD
- `category`: Cost category (e.g., "api-calls", "storage", "labor")
- `description`: Transaction details

## Configuration

Create a `.env` file based on `.env.example`:

```env
# Gemini Configuration
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-3.5-flash-lite

# Agent Configuration
AGENT_EXCLUDED_DOMAINS=crypto,gambling,adult,illegal,weapons
AGENT_MAX_COST_PER_PLAN=5000
AGENT_MIN_ROI=100

# Database
DATA_DIR=data
# DATABASE_PATH=data/agent.db  # Defaults to DATA_DIR/agent.db if unset

# Cloud only (see deployment instructions above)
APP_ENV=development
# DASHBOARD_ACCESS_CODE=<random-code>
# DASHBOARD_ORIGIN=https://your-dashboard-host
# FORWARDED_ALLOW_IPS=<trusted-proxy-addresses>
# HTTP_ALLOWED_HOSTS=<trusted-hosts>
```

## Example Workflow

### 1. Agent chooses a niche and creates a plan

Agent identifies "technical copywriting for SaaS" as a niche with:
- Estimated cost: $200 (research + tools)
- Estimated revenue: $2,000 (5 high-ticket clients @ $400 each)
- ROI: 900%

### 2. Agent breaks down into actions

```
Action 1: Research competitors (Free)
Action 2: Create portfolio website (File tool, $0)
Action 3: Set up cold email sequences (HTTP calls, $50 API cost)
Action 4: Post on LinkedIn (HTTP + File tools, $0)
Action 5: Create case studies (File tool, $100 third-party service)
```

### 3. You review pending approvals

```
$ python -m src.main approve queue

⏳ Pending Approvals Queue
┌──────────┬─────────────────────────┬──────────┬────────┬──────────┐
│ ID       │ Action                  │ Plan     │ Cost   │ Tool     │
├──────────┼─────────────────────────┼──────────┼────────┼──────────┤
│ 3f4a2b1c │ Set up email sequences  │ Copywr.. │ $50.00 │ http     │
│ 2e3c4d5a │ Create case studies     │ Copywr.. │ $100.0 │ file     │
└──────────┴─────────────────────────┴──────────┴────────┴──────────┘
```

### 4. You approve each action

```bash
$ python -m src.main approve approve 3f4a2b1c -n "looks good"
✓ Approved action 3f4a2b1c

$ python -m src.main approve approve 2e3c4d5a -n "approved"
✓ Approved action 2e3c4d5a
```

### 5. Agent executes approved actions

Agent runs only the approved actions, tracking results and costs in the ledger.

### 6. You track financials

```bash
$ python -m src.main ledger

💰 Financial Summary
  Total Costs: $150.00
  Total Revenue: $0.00 (pending completion)
  Net Profit: -$150.00

Recent Transactions:
  - $50.00 | api-calls | Email service provider setup
  - $100.00 | services | Portfolio website hosting
```

## Security Considerations

### Hard-Enforced Approval Gate

The approval mechanism is **hard-enforced in code**:

1. **Database constraint**: `approval_status` must be "approved" to execute
2. **Code check**: `ApprovalGate.can_execute()` verified before any tool execution
3. **Atomic transactions**: Approval and execution are separate, traceable steps
4. **No auto-approval**: Only explicit user approval via CLI/API

### No Dangerous Defaults

- No action is approved by default
- No automatic execution of financial transactions
- All costs are estimated before approval
- Full audit trail in database

### Supported Exclusions

Built-in blocked domains (can be customized in `.env`):
- Crypto/blockchain schemes
- Gambling or betting
- Adult content
- Illegal activities
- Weapons/explosives
- Pyramid schemes

## Extending the System

### Add a Custom Tool

```python
from src.agent.tools import Tool, get_registry

class MyCustomTool(Tool):
    def __init__(self):
        super().__init__("my-tool", "Description of my tool")

    def execute(self, **kwargs):
        # Your implementation
        return {"success": True, "result": "..."}

# Register it
get_registry().register(MyCustomTool())
```

### Add a Custom Niche Researcher

Extend the agent to research specific niches and create plans automatically.

### Integrate with External APIs

The HTTP tool supports REST APIs subject to the production allowlist above.
Extend tools.py to add specialized integrations (Stripe, etc.).

## Monitoring

The system provides multiple monitoring points:

- **CLI**: `python -m src.main status`
- **Database**: Query `data/agent.db` directly with sqlite3
- **Logs**: All actions logged to database with timestamps
- **Ledger**: Full financial audit trail

## Running Tests

```bash
# All tests
pytest tests/

# Specific test file
pytest tests/test_approval.py

# With coverage
pytest --cov=src tests/

# Verbose output
pytest -v tests/
```

## Troubleshooting

### "PendingApproval state blocking execution"

This is working as intended! Actions must be explicitly approved in CLI before execution.

### Database locked error

SQLite will lock if multiple processes access simultaneously. Use connection pooling for concurrent access.

### Gemini API rate limits

Adjust batch sizes and add delays between requests in the agent loop.

## Future Enhancements

- [ ] Webhook-based approval notifications
- [ ] Multi-user approval workflows
- [ ] Automatic plan execution after threshold approval
- [ ] Advanced portfolio optimization
- [ ] Real-time monitoring dashboard
- [ ] Approval analytics and audit reports

## License

MIT

## Support

For issues or questions, check the database schema and test files for usage examples.
