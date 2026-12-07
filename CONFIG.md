# Configuration Guide

## Environment Variables

Create a `.env` file in the project root with these settings:

```env
# ============================================================================
# Gemini Configuration
# ============================================================================
GEMINI_API_KEY=your-gemini-api-key-here
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODELS=gemini-2.5-flash,gemini-2.5-flash-lite,gemini-3.5-flash-lite
GEMINI_MAX_TOKENS=8192
GEMINI_TEMPERATURE=0.7

# ============================================================================
# Agent Configuration
# ============================================================================
# Domains to block (comma-separated)
AGENT_EXCLUDED_DOMAINS=crypto,gambling,adult,illegal,weapons

# Maximum cost allowed per plan (USD)
AGENT_MAX_COST_PER_PLAN=5000

# Minimum ROI required (percentage)
AGENT_MIN_ROI=100

# Minimum monthly revenue target (USD)
AGENT_MIN_REVENUE_TARGET=1000

# ============================================================================
# Approval Configuration
# ============================================================================
# Require approval for costs above this threshold (USD)
REQUIRE_APPROVAL_FOR_COSTS_ABOVE=10

# Auto-approve actions with zero cost (true/false)
AUTO_APPROVE_ZERO_COST_ACTIONS=false

# Approval timeout in days (0 = no timeout)
APPROVAL_TIMEOUT_DAYS=0

# ============================================================================
# Database Configuration
# ============================================================================
DATABASE_PATH=data/agent.db
DATABASE_BACKUP_PATH=data/backups/

# ============================================================================
# Ledger Configuration
# ============================================================================
# Default currency
LEDGER_CURRENCY=USD

# Cost categories (comma-separated)
LEDGER_COST_CATEGORIES=api-calls,storage,services,tools,labor,marketing

# Revenue categories (comma-separated)
LEDGER_REVENUE_CATEGORIES=sales,consulting,products,affiliates,licensing

# ============================================================================
# Logging Configuration
# ============================================================================
LOG_LEVEL=INFO
LOG_FILE=logs/agent.log
LOG_MAX_SIZE_MB=10
LOG_BACKUP_COUNT=5

# ============================================================================
# Execution Configuration
# ============================================================================
# Max parallel actions to execute
MAX_PARALLEL_ACTIONS=1

# Request timeout in seconds
REQUEST_TIMEOUT=30

# Retry failed actions (true/false)
RETRY_FAILED_ACTIONS=true

# Max retries per action
MAX_RETRIES=3

# ============================================================================
# Notification Configuration (Optional)
# ============================================================================
# Email notifications when approvals needed
NOTIFICATIONS_ENABLED=false
NOTIFICATION_EMAIL=your-email@example.com
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=

# Slack notifications
SLACK_WEBHOOK_URL=

# ============================================================================
# Monitoring & Metrics
# ============================================================================
# Track metrics (true/false)
METRICS_ENABLED=true
METRICS_FILE=data/metrics.json

# Save execution logs
SAVE_EXECUTION_LOGS=true
EXECUTION_LOGS_DIR=data/logs/executions/
```

## Configuration Sections

### Gemini Configuration

```env
# API Key from https://aistudio.google.com/apikey
GEMINI_API_KEY=your-gemini-api-key

# Model selection
GEMINI_MODEL=gemini-2.5-pro    # Best quality, higher cost
# or
GEMINI_MODEL=gemini-3.5-flash-lite  # Default

# Maximum tokens per request (includes Gemini thinking tokens)
GEMINI_MAX_TOKENS=8192

# Temperature (0-1): lower = more consistent, higher = more creative
GEMINI_TEMPERATURE=0.7
```

For HTTP 503, the planner makes up to two attempts per model with exponential
backoff (starting at 0.5 seconds and capped at 4 seconds), then tries the
comma-separated `GEMINI_FALLBACK_MODELS` in order. Duplicate names are skipped;
set the variable to an empty value to disable model fallback. A fallback model
that returns 404 is skipped after a 503. Other errors, including 429 quota and
authentication errors, are reported immediately. If no model succeeds, the
error is reported and no plan is saved. Model availability and pricing depend
on your account; retries can increase latency and API usage.

### Agent Configuration

**Excluded Domains:**
```env
# Domains the agent will NOT pursue
AGENT_EXCLUDED_DOMAINS=crypto,gambling,adult,illegal,weapons,mlm,dropshipping
```

**Cost & ROI Settings:**
```env
# Maximum budget per plan
AGENT_MAX_COST_PER_PLAN=5000

# Minimum acceptable ROI (percentage)
AGENT_MIN_ROI=100

# Minimum monthly revenue target
AGENT_MIN_REVENUE_TARGET=1000
```

### Approval Configuration

**Cost Thresholds:**
```env
# Actions costing more than this require approval
REQUIRE_APPROVAL_FOR_COSTS_ABOVE=10

# Zero-cost actions are automatically approved
AUTO_APPROVE_ZERO_COST_ACTIONS=false
```

**Approval Workflow:**
```env
# Approval expires after N days (0 = no expiry)
APPROVAL_TIMEOUT_DAYS=7
```

### Database Configuration

```env
# SQLite database location
DATABASE_PATH=data/agent.db

# Backup directory
DATABASE_BACKUP_PATH=data/backups/
```

### Ledger Configuration

```env
# Default currency for all transactions
LEDGER_CURRENCY=USD

# Cost categories
LEDGER_COST_CATEGORIES=api-calls,storage,services,tools,labor,marketing

# Revenue categories
LEDGER_REVENUE_CATEGORIES=sales,consulting,products,affiliates,licensing
```

### Execution Configuration

```env
# How many actions can run in parallel
MAX_PARALLEL_ACTIONS=1

# API request timeout
REQUEST_TIMEOUT=30

# Automatically retry failed actions
RETRY_FAILED_ACTIONS=true

# Maximum retries per action
MAX_RETRIES=3
```

### Logging Configuration

```env
# Log level: DEBUG, INFO, WARNING, ERROR, CRITICAL
LOG_LEVEL=INFO

# Log file path
LOG_FILE=logs/agent.log

# Maximum log file size in MB
LOG_MAX_SIZE_MB=10

# Number of backup log files to keep
LOG_BACKUP_COUNT=5
```

## Example Configurations

### Conservative (Small Budget, High Safety)

```env
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-3.5-flash-lite
AGENT_MAX_COST_PER_PLAN=500
AGENT_MIN_ROI=200
REQUIRE_APPROVAL_FOR_COSTS_ABOVE=10
AUTO_APPROVE_ZERO_COST_ACTIONS=false
MAX_PARALLEL_ACTIONS=1
APPROVAL_TIMEOUT_DAYS=0
```

### Aggressive (Large Budget, Speed)

```env
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-2.5-pro
AGENT_MAX_COST_PER_PLAN=10000
AGENT_MIN_ROI=50
REQUIRE_APPROVAL_FOR_COSTS_ABOVE=100
AUTO_APPROVE_ZERO_COST_ACTIONS=true
MAX_PARALLEL_ACTIONS=3
APPROVAL_TIMEOUT_DAYS=1
```

### Production (High Reliability)

```env
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-2.5-pro
AGENT_MAX_COST_PER_PLAN=5000
AGENT_MIN_ROI=100
REQUIRE_APPROVAL_FOR_COSTS_ABOVE=25
AUTO_APPROVE_ZERO_COST_ACTIONS=false
MAX_PARALLEL_ACTIONS=2
APPROVAL_TIMEOUT_DAYS=3
LOG_LEVEL=INFO
METRICS_ENABLED=true
SAVE_EXECUTION_LOGS=true
NOTIFICATIONS_ENABLED=true
NOTIFICATION_EMAIL=admin@example.com
```

## Environment Setup

### Step 1: Create .env File

```bash
cp .env.example .env
```

### Step 2: Get Your Gemini API Key

1. Go to https://aistudio.google.com/apikey
2. Create a new API key
3. Copy the key
4. Paste into `.env`:

```env
GEMINI_API_KEY=your-gemini-api-key
```

### Step 3: Adjust Other Settings

Based on your preferences:

```env
# Use the default model
GEMINI_MODEL=gemini-3.5-flash-lite

# Want best quality? Use gemini-2.5-pro
GEMINI_MODEL=gemini-2.5-pro

# Conservative or aggressive?
AGENT_MAX_COST_PER_PLAN=500    # Start small
AGENT_MIN_ROI=200               # Play it safe

# How much to spend before needing approval?
REQUIRE_APPROVAL_FOR_COSTS_ABOVE=10
```

### Step 4: Verify Configuration

```bash
# Initialize database with your config
python run.py init

# Check status
python run.py status

# Run test plan
python run.py test-plan
```

## Loading Configuration at Runtime

The system automatically loads `.env` using `python-dotenv`:

```python
from dotenv import load_dotenv
import os

load_dotenv()

gemini_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")  # Default fallback
max_cost = float(os.getenv("AGENT_MAX_COST_PER_PLAN", "5000"))
```

## Overriding Settings

### Via Environment Variables

```bash
# Temporarily override a setting
export AGENT_MAX_COST_PER_PLAN=1000
python run.py test-plan

# This plan won't exceed $1000
```

### Via Code

```python
import os

# Override at runtime
os.environ["AGENT_MAX_COST_PER_PLAN"] = "2000"

from src.agent.core import AgentCore
agent = AgentCore()
# Now uses $2000 max per plan
```

## Security Best Practices

### 1. Never Commit .env

```bash
# Add to .gitignore
echo ".env" >> .gitignore
```

### 2. Keep API Keys Secret

```env
# ✅ GOOD - Stored safely in .env
GEMINI_API_KEY=your-gemini-api-key

# ❌ BAD - Never hardcode keys in code
# API_KEY = "AIza..."
```

### 3. Use Restricted API Keys

In Google AI Studio / Google Cloud console:
- Restrict keys to the Generative Language API
- Set usage quotas
- Use separate keys for development/production

### 4. Rotate Keys Regularly

```bash
# Every 3-6 months
# 1. Generate new key on platform
# 2. Update .env
# 3. Revoke old key
```

### 5. Environment-Specific Configs

```bash
# .env.development
GEMINI_MODEL=gemini-3.5-flash-lite
AGENT_MAX_COST_PER_PLAN=100
LOG_LEVEL=DEBUG

# .env.production
GEMINI_MODEL=gemini-2.5-pro
AGENT_MAX_COST_PER_PLAN=5000
LOG_LEVEL=WARNING
```

## Troubleshooting Configuration

### "Gemini API key error"

```bash
# Check if key is set
python -c "
import os
from dotenv import load_dotenv
load_dotenv()
print('API Key set:', bool(os.getenv('GEMINI_API_KEY')))
"

# If False, check .env file is in project root
```

### "GEMINI_API_KEY not found"

```bash
# 1. Verify .env exists
ls -la .env

# 2. Check format (no quotes around value)
# ✅ GOOD
GEMINI_API_KEY=xxxxx

# ❌ BAD
GEMINI_API_KEY="xxxxx"
GEMINI_API_KEY='xxxxx'

# 3. Reload environment
# Delete any .env.bak or similar files
rm .env.bak
```

### "Database locked"

Increase timeout or reduce parallel actions:

```env
# Reduce from default
MAX_PARALLEL_ACTIONS=1
REQUEST_TIMEOUT=60
```

### "Approval timeout errors"

Increase timeout or disable it:

```env
# Increase from 7 days to 14
APPROVAL_TIMEOUT_DAYS=14

# Or disable timeout
APPROVAL_TIMEOUT_DAYS=0
```

## Configuration for Different Use Cases

### Content Marketing

```env
GEMINI_MODEL=gemini-2.5-pro
AGENT_MAX_COST_PER_PLAN=1000
AGENT_MIN_ROI=150
LEDGER_REVENUE_CATEGORIES=content-sales,affiliate,sponsorships
```

### Web Scraping & Data Sales

```env
GEMINI_MODEL=gemini-3.5-flash-lite
AGENT_MAX_COST_PER_PLAN=5000
AGENT_MIN_ROI=100
REQUIRE_APPROVAL_FOR_COSTS_ABOVE=50
```

### SaaS Development

```env
GEMINI_MODEL=gemini-2.5-pro
AGENT_MAX_COST_PER_PLAN=10000
AGENT_MIN_ROI=50
LEDGER_COST_CATEGORIES=development,infrastructure,marketing,support
LEDGER_REVENUE_CATEGORIES=subscriptions,one-time-sales,add-ons
```

### Affiliate Marketing

```env
GEMINI_MODEL=gemini-3.5-flash-lite
AGENT_MAX_COST_PER_PLAN=500
AGENT_MIN_ROI=200
AUTO_APPROVE_ZERO_COST_ACTIONS=true
LEDGER_REVENUE_CATEGORIES=affiliate-commissions
```

---

## Quick Reference

| Setting | Purpose | Example |
|---------|---------|---------|
| `GEMINI_API_KEY` | Your API credentials | `AIza...` |
| `GEMINI_MODEL` | Which Gemini model to use | `gemini-3.5-flash-lite` |
| `AGENT_MAX_COST_PER_PLAN` | Maximum budget per plan | `5000` |
| `AGENT_MIN_ROI` | Minimum acceptable return | `100` |
| `REQUIRE_APPROVAL_FOR_COSTS_ABOVE` | Approval threshold | `10` |
| `AUTO_APPROVE_ZERO_COST_ACTIONS` | Auto-approve free actions | `false` |
| `MAX_PARALLEL_ACTIONS` | Concurrent executions | `1` |
| `DATABASE_PATH` | Where to store data | `data/agent.db` |
| `LOG_LEVEL` | Logging verbosity | `INFO` |

---

For more details, see:
- **QUICKSTART.md** - Setup guide
- **README.md** - Full documentation
- **ARCHITECTURE.md** - Technical design
