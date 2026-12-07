# 🚀 Money Agent - Complete Setup Guide

## ⚠️ Python Not Detected

Python is not currently installed on your system. Here's how to fix this:

---

## Step 1: Install Python 3.11+ (Required)

### Option A: Official Python Installation (Recommended)
1. Go to https://www.python.org/downloads/
2. Download Python 3.11 or 3.12 (latest stable)
3. Run the installer
4. **IMPORTANT:** Check "Add Python to PATH" during installation
5. Restart your terminal/PowerShell after installation

### Option B: Windows Store
1. Open Microsoft Store
2. Search for "Python 3.11" or "Python 3.12"
3. Install the official Python app
4. Restart PowerShell

### Option C: Chocolatey (if installed)
```powershell
choco install python
```

### Verify Installation
After installation, test in a NEW PowerShell window:
```powershell
python --version
# Should show: Python 3.11.x or higher
```

---

## Step 2: Create Virtual Environment (Recommended)

```powershell
# Navigate to project
cd "C:\Users\khaled2\OneDrive\سطح المكتب\money-agent"

# Create virtual environment
python -m venv venv

# Activate it (Windows PowerShell)
venv\Scripts\Activate.ps1

# If you get "script execution disabled" error:
# Run this ONCE:
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
# Then try again:
venv\Scripts\Activate.ps1
```

**You should see `(venv)` in your prompt after activation.**

---

## Step 3: Install Project Dependencies

```powershell
# Make sure you're in the project directory and venv is activated

# Install all dependencies
pip install -r requirements.txt

# Verify installation
pip list
# Should show: openai, typer, pydantic, python-dotenv, requests, pytest
```

---

## Step 4: Configure Environment Variables

### Create .env File
```powershell
# Copy the example file
cp .env.example .env

# Open .env in your editor
notepad .env
```

### Add Your OpenAI API Key

Edit `.env` and find this line:
```env
OPENAI_API_KEY=sk-your-api-key-here
```

Replace `sk-your-api-key-here` with your actual API key.

**Where to get your API key:**
1. Go to https://platform.openai.com/api-keys
2. Click "Create new secret key"
3. Copy the key (starts with `sk-`)
4. Paste into `.env`
5. Save the file

### Other Important Settings
```env
# Keep these defaults for first run
OPENAI_MODEL=gpt-3.5-turbo
AGENT_MAX_COST_PER_PLAN=5000
REQUIRE_APPROVAL_FOR_COSTS_ABOVE=10
AUTO_APPROVE_ZERO_COST_ACTIONS=false
DATABASE_PATH=data/agent.db
```

---

## Step 5: Initialize Database

```powershell
python run.py init

# Output should show:
# ✓ Database initialized
```

This creates `data/agent.db` with the schema.

---

## Step 6: Create First Test Plan

```powershell
python run.py test-plan

# Output shows:
# ✓ Test plan created: 3f4a2b1c-...
# → Domain: web-scraping
# → Title: Scrape and Resell Product Data
# → Estimated Cost: $50.00
# → Estimated Revenue: $500.00
# → 3 actions waiting for approval
```

---

## Step 7: View Pending Approvals

```powershell
python run.py approve queue

# Output shows a table of pending actions
```

---

## Step 8: Inspect an Action

```powershell
# Replace the ID with an actual action ID from the queue
python run.py approve detail <action_id>

# Example:
# python run.py approve detail 3f4a2b1c
```

---

## Step 9: Approve an Action

```powershell
# Approve it
python run.py approve approve <action_id> -n "looks good"

# Example:
# python run.py approve approve 3f4a2b1c -n "testing"
```

---

## 🔑 API Keys Needed in `.env`

### **REQUIRED:**
```env
OPENAI_API_KEY=sk-...
```
- **Purpose:** Powers the agent's planning and decision-making
- **Cost:** Pay-as-you-go (usually cents per test)
- **Get it:** https://platform.openai.com/api-keys
- **Free tier available:** Yes (with $5 free credits initially)

### **OPTIONAL (Advanced):**
```env
# If you want email notifications when approvals needed:
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=your-app-password  # NOT your Gmail password!

# If you want Slack notifications:
SLACK_WEBHOOK_URL=https://hooks.slack.com/...
```

For now, **only the OpenAI API key is required.**

---

## 💰 Cost Expectations

**Test Phase (What You're About to Do):**
- Creating test plan: ~$0.01 (1 API call)
- Running agent: ~$0.05 (5 API calls)
- **Total first run: ~$0.10**

**Monthly Estimate (If Running Regularly):**
- 10 plans/day: ~$3/month
- 50 plans/day: ~$15/month
- 100+ plans/day: Monitor usage

**How to Control Costs:**
1. Use `gpt-3.5-turbo` (cheaper) instead of `gpt-4`
2. Set `AGENT_MAX_COST_PER_PLAN=1000` (limits plan costs)
3. Monitor with `python run.py ledger`

---

## ✅ Verification Checklist

Before proceeding, verify:
- [ ] Python 3.11+ installed (`python --version`)
- [ ] Virtual environment activated (see `(venv)` in prompt)
- [ ] Dependencies installed (`pip list` shows openai, typer, etc.)
- [ ] `.env` file created with OpenAI API key
- [ ] Database initialized (`data/agent.db` exists)
- [ ] Can run `python run.py status` without errors

---

## 🆘 Troubleshooting

### "Python not found"
- Restart PowerShell after installation
- Verify "Add Python to PATH" was checked during install
- Check installation: Go to `C:\Program Files\Python311\python.exe`

### "pip: command not found"
- Activate virtual environment: `venv\Scripts\Activate.ps1`
- Or reinstall Python

### "Script execution disabled" error
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### "OPENAI_API_KEY not found"
1. Check `.env` file exists in project root
2. Check format: `OPENAI_API_KEY=sk-xxxxx` (no quotes!)
3. Verify key starts with `sk-`
4. Restart PowerShell after creating `.env`

### "Database locked" error
- Restart PowerShell
- Reduce `MAX_PARALLEL_ACTIONS` in `.env`

### "Module not found" error
```powershell
# Activate venv and reinstall
venv\Scripts\Activate.ps1
pip install -r requirements.txt --upgrade
```

---

## 🎯 Next Steps After Setup

1. ✅ Install Python
2. ✅ Activate virtual environment
3. ✅ Install dependencies
4. ✅ Create `.env` with API key
5. ✅ Run `python run.py init`
6. ✅ Run `python run.py test-plan`
7. → Check approvals: `python run.py approve queue`
8. → Inspect action: `python run.py approve detail <id>`
9. → Approve action: `python run.py approve approve <id>`
10. → View results: `python run.py status`

---

## 📚 Documentation

After setup, read:
1. **INDEX.md** - Navigation guide
2. **QUICKSTART.md** - Workflow examples
3. **README.md** - Full feature set

---

## 🚀 Quick Start Command Sequence

Once Python and dependencies are installed:

```powershell
cd "C:\Users\khaled2\OneDrive\سطح المكتب\money-agent"
venv\Scripts\Activate.ps1
python run.py init
python run.py test-plan
python run.py approve queue
# Then use the action IDs shown to inspect and approve
```

---

## 📞 Still Need Help?

- Python installation: https://www.python.org/downloads/
- OpenAI API key: https://platform.openai.com/api-keys
- Virtual environments: https://docs.python.org/3/tutorial/venv.html

---

**Once Python is installed and `.env` is configured, you're ready to start!** 🎉
