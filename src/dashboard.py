"""Dashboard for planning and human-approved actions."""
import codecs
import errno
import hmac
import ipaddress
import os
import secrets
import stat
import threading
import time
from collections import deque
from contextlib import asynccontextmanager, closing
from pathlib import Path, PureWindowsPath
from typing import BinaryIO, Optional
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from google.genai.errors import APIError
from pydantic import BaseModel, Field, field_validator
from starlette.background import BackgroundTask

from .agent.core import AgentCore
from .agent.execution import approve_and_execute
from .agent.llm import DEFAULT_GOAL, Planner
from .agent.tools import open_output_file
from .approval.gate import ApprovalGate, PendingConflict
from .db.ledger import Ledger
from .db.schema import get_db_connection, init_db
from .config import data_directory, output_directory

STATIC_DIR = Path(__file__).parent / "dashboard_static"
PREVIEW_LIMIT = 256 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    environment = os.getenv("APP_ENV", "development").strip().lower()
    if environment not in ("development", "production"):
        raise ValueError("APP_ENV must be development or production")
    app.state.production = environment == "production"
    code = os.getenv("DASHBOARD_ACCESS_CODE", "")
    if not code and app.state.production:
        raise ValueError("DASHBOARD_ACCESS_CODE is required in production")
    if code and (len(code) < 32 or len(code) > 256 or len(set(code)) < 12 or any(not 33 <= ord(c) <= 126 for c in code)):
        raise ValueError("DASHBOARD_ACCESS_CODE must be a strong, random 32-256 character ASCII value without whitespace")
    app.state.public_access = bool(code)
    app.state.access_code = code or secrets.token_urlsafe(32)
    app.state.csrf_token = secrets.token_urlsafe(32)
    app.state.session_token = secrets.token_urlsafe(32)
    app.state.login_attempts = deque()
    app.state.login_lock = threading.Lock()
    if app.state.production:
        origin = os.getenv("DASHBOARD_ORIGIN", "").strip()
        try:
            parsed = urlsplit(origin)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("DASHBOARD_ORIGIN must be an HTTPS origin") from exc
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path not in ("", "/")
                or parsed.query or parsed.fragment):
            raise ValueError("DASHBOARD_ORIGIN must be an HTTPS origin without a path")
        host = parsed.hostname.lower()
        if ":" in host:
            host = f"[{host}]"
        app.state.origin = f"https://{host}" + (f":{port}" if port and port != 443 else "")
    else:
        app.state.origin = None
    init_db()
    if not code:
        print(f"\nTemporary local dashboard access code: {app.state.access_code}\n", flush=True)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/assets", StaticFiles(directory=STATIC_DIR), name="assets")


@app.middleware("http")
async def protect_dashboard(request: Request, call_next):
    if request.url.path == "/healthz" and request.method == "GET":
        return JSONResponse({"status": "ok"})
    if request.app.state.production:
        expected_origin = request.app.state.origin
        request_origin = f"{request.url.scheme}://{request.headers.get('host', '').lower()}"
        if request_origin != expected_origin:
            return JSONResponse({"detail": "HTTPS and the configured dashboard host are required"}, status_code=403)
    else:
        try:
            local_client = request.client is not None and ipaddress.ip_address(request.client.host).is_loopback
        except ValueError:
            local_client = False
        if local_client and request.url.hostname in ("127.0.0.1", "localhost"):
            expected_origin = f"http://{request.headers.get('host', '')}"
        elif not request.app.state.public_access:
            return JSONResponse({"detail": "Dashboard access is restricted to localhost"}, status_code=403)
        elif request.url.scheme != "https":
            return JSONResponse({"detail": "HTTPS is required for remote dashboard access"}, status_code=403)
        else:
            expected_origin = f"https://{request.headers.get('host', '').lower()}"
    if request.method not in ("GET", "HEAD"):
        if request.headers.get("origin") != expected_origin:
            return JSONResponse({"detail": "Invalid origin"}, status_code=403)
        if request.url.path != "/api/login":
            token = request.headers.get("x-csrf-token", "").encode("utf-8")
            if not hmac.compare_digest(token, app.state.csrf_token.encode("utf-8")):
                return JSONResponse({"detail": "Invalid CSRF token"}, status_code=403)
    if request.url.path.startswith("/api/") and request.url.path != "/api/login":
        token = request.headers.get("x-dashboard-session", "").encode("utf-8")
        if not hmac.compare_digest(token, app.state.session_token.encode("utf-8")):
            return JSONResponse({"detail": "Sign in to the dashboard first"}, status_code=401)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    return response


class Decision(BaseModel):
    fingerprint: str = Field(min_length=64, max_length=64)


class Login(BaseModel):
    code: str = Field(min_length=1, max_length=256)


class PlanRequest(BaseModel):
    goal: str = Field(default="", max_length=2000)


class Rejection(Decision):
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def nonblank_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A rejection reason is required")
        return value.strip()


@app.get("/")
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/login")
def login(credentials: Login):
    with app.state.login_lock:
        now = time.monotonic()
        attempts = app.state.login_attempts
        while attempts and now - attempts[0] >= 300:
            attempts.popleft()
        if len(attempts) >= 5:
            raise HTTPException(status_code=429, detail="Too many login attempts; try again in five minutes")
        if not hmac.compare_digest(credentials.code.encode("utf-8"), app.state.access_code.encode("utf-8")):
            attempts.append(now)
            raise HTTPException(status_code=401, detail="Invalid access code")
        attempts.clear()
    return {"session_token": app.state.session_token}


@app.get("/api/session")
def session():
    return {"csrf_token": app.state.csrf_token}


@app.get("/api/state")
def state():
    with closing(get_db_connection()) as conn:
        history = [
            dict(row) for row in conn.execute(
                """SELECT ac.id, ac.description, ac.step_number, ac.tool_name,
                          ac.status, ac.approval_status, ac.error, ac.executed_at, ac.result,
                          p.title AS plan_title, p.domain,
                          (SELECT MAX(ap.decided_at) FROM approvals ap
                           WHERE ap.action_id = ac.id) AS decided_at
                   FROM actions ac JOIN plans p ON p.id = ac.plan_id
                   WHERE ac.status IN ('executed', 'failed', 'executing')
                      OR ac.approval_status = 'rejected'
                   ORDER BY COALESCE(ac.executed_at, decided_at, ac.created_at) DESC, ac.rowid DESC"""
            )
        ]
    return {
        "pending": ApprovalGate.get_pending_actions(),
        "balance": Ledger.get_balance(),
        "transactions": Ledger.get_transactions(limit=-1),
        "history": history,
        "output_directory": str(output_directory().resolve()),
        "production_http_restricted": app.state.production,
    }


def _walk_error(error: OSError) -> None:
    raise error


@app.get("/api/outputs")
def outputs():
    root = data_directory().resolve() / "outputs"
    try:
        info = root.lstat()
    except FileNotFoundError:
        return {"files": []}
    if not stat.S_ISDIR(info.st_mode) or (hasattr(root, "is_junction") and root.is_junction()):
        raise HTTPException(status_code=500, detail="Output directory must be a regular directory")
    files = []
    if os.name == "posix":
        for directory, _, names, fd in os.fwalk(root, follow_symlinks=False, onerror=_walk_error):
            for name in names:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    files.append({"path": (Path(directory) / name).relative_to(root).as_posix(), "size": info.st_size})
    else:
        for directory, directories, names in os.walk(root, followlinks=False, onerror=_walk_error):
            base = Path(directory)
            directories[:] = [name for name in directories
                              if not (base / name).is_symlink()
                              and not (hasattr(base / name, "is_junction") and (base / name).is_junction())]
            for name in names:
                path = base / name
                info = path.lstat()
                if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    files.append({"path": path.relative_to(root).as_posix(), "size": info.st_size})
    return {"files": sorted(files, key=lambda item: item["path"])}


def _open_dashboard_output(path: str) -> BinaryIO:
    if Path(path).is_absolute() or PureWindowsPath(path).is_absolute() or PureWindowsPath(path).drive:
        raise HTTPException(status_code=400, detail="Output path must be relative")
    try:
        return open_output_file(path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Output file not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid or unsafe output path") from exc
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise HTTPException(status_code=400, detail="Invalid or unsafe output path") from exc
        raise


@app.get("/api/outputs/preview")
def preview_output(path: str):
    with _open_dashboard_output(path) as file:
        data = file.read(PREVIEW_LIMIT + 1)
    truncated = len(data) > PREVIEW_LIMIT
    sample = data[:PREVIEW_LIMIT]
    try:
        if b"\0" in sample:
            raise UnicodeDecodeError("utf-8", sample, 0, 1, "binary data")
        content = codecs.getincrementaldecoder("utf-8")().decode(sample, final=not truncated)
        encoding = "utf-8"
    except UnicodeDecodeError:
        content = sample.hex(" ")
        encoding = "hex"
    return {"content": content, "encoding": encoding, "truncated": truncated}


@app.get("/api/outputs/download")
def download_output(path: str):
    file = _open_dashboard_output(path)

    def chunks():
        try:
            while True:
                chunk = file.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            file.close()

    filename = Path(path.replace("\\", "/")).name
    return StreamingResponse(
        chunks(), media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
        background=BackgroundTask(file.close),
    )


@app.post("/api/plans")
def generate_plan(request: Optional[PlanRequest] = None):
    try:
        goal = request.goal.strip() if request else ""
        data = Planner().generate_plan(goal or DEFAULT_GOAL)
        plan, actions = AgentCore().create_plan_with_actions(data)
    except (ValueError, APIError) as exc:
        raise HTTPException(status_code=502, detail=f"Could not generate plan: {exc}") from exc
    return {"plan_id": plan.id, "title": plan.title, "action_count": len(actions)}


@app.post("/api/actions/{action_id}/execute")
def execute_action(action_id: str, decision: Decision):
    try:
        result = approve_and_execute(action_id, decision.fingerprint)
    except PendingConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not result["success"]:
        raise HTTPException(status_code=502, detail="Action failed. See the audit trail for details.")
    return {"status": "executed"}


@app.post("/api/actions/{action_id}/reject")
def reject_action(action_id: str, decision: Rejection):
    try:
        ApprovalGate.decide_pending(action_id, decision.fingerprint, decision.reason)
    except PendingConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"status": "rejected"}
