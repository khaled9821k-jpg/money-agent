"""Gemini LLM client and plan generation (google-genai SDK)."""
import json
import logging
import os
import re
import ipaddress
import time
from decimal import Decimal
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import unquote, urlsplit

from dotenv import load_dotenv
from google.genai.errors import APIError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator, model_validator
from ..config import output_path
from .tools import validate_http_policy

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_FALLBACK_MODELS = ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.5-flash-lite")
DEFAULT_GOAL = "Choose a viable money-making niche and plan a small, practical first cycle."
logger = logging.getLogger(__name__)

PLAN_PROMPT = """You are a planning assistant for a money-making agent.
Choose one legal, realistic money-making niche and create a concrete execution
plan for the goal below. Estimates are speculative, not guaranteed; explain
assumptions and risks in reasoning. Do not execute anything.
Prefer useful $0 or low-cost initial actions and concrete deliverables that
can be completed with the available tools. Each step must have a specific
outcome and complete inputs. Do not propose test, demo, sandbox, mock,
placeholder, or invented endpoints, domains, credentials, or file contents.
Never use httpbin.org, example.com, example.org, or similar services. Only use
real production URLs and workflows you can identify confidently; if unsure,
use a useful file deliverable instead of guessing an endpoint.
Respond with JSON only, using keys:
domain, title, description, estimated_cost, estimated_revenue, reasoning,
actions (list of objects with step_number, action_type, description, tool_name,
tool_input, estimated_cost, cost_justification). Costs and revenue are
nonnegative USD amounts; the total estimated cost must equal the sum of action
costs. For every action costing more than $0, cost_justification must be an
object with four nonempty fields: expense (what is purchased), amount_basis
(quantity and unit price or another numerical basis, explicitly including the
action's total estimated amount in USD without thousands separators), necessity (why the
expense is necessary for this specific deliverable), and free_alternative
(why a specific free or cheaper alternative is insufficient). Use null for
cost_justification on free actions. Do not invent prices; flag uncertain
estimates in the explanation. If an expense cannot be justified, omit it.
Number actions consecutively starting at 1. Each action needs complete,
actionable tool input, without invented credentials or placeholder URLs.
Available tools: file (tool_input: operation read, write, or append; path;
path must be relative to the configured output directory, without parent
traversal; content required for write/append), and http (tool_input: method GET, POST,
PUT, or DELETE; absolute https URL without credentials; optional headers and data).
All actions will wait for explicit human approval.

Goal: {goal}
"""


_TEST_DOMAINS = (
    "example.com", "example.net", "example.org", "httpbin.org",
    "httpbingo.org", "postman-echo.com", "jsonplaceholder.typicode.com",
    "reqres.in", "dummyjson.com", "mockapi.io",
)
_TEST_LABELS = {"example", "test", "testing", "sandbox", "demo", "mock", "placeholder", "dummy", "fake", "httpbin"}
_TEST_SUFFIXES = {"example", "invalid", "test", "localhost", "local"}
_PLACEHOLDER = re.compile(
    r"(?i)(?:<[^>]+>|\{[^{}]+\}|\b(?:your[-_](?:api[-_]?key|token|domain|url|id)|"
    r"replace[-_ ]?me|placeholder|todo|tbd)\b)"
)
_URL_IN_TEXT = re.compile(r"(?i)\bhttps?://[^\s<>\"']+")
_KNOWN_TEST_REFERENCE = re.compile(
    r"(?i)(?<![a-z0-9-])(?:[a-z0-9-]+\.)*(?:"
    + "|".join(re.escape(domain) for domain in _TEST_DOMAINS)
    + r")(?![a-z0-9-])"
)
_PLACEHOLDER_CONTENT = re.compile(
    r"(?is)^\s*(?:(?:#|//|<!--|/\*)\s*(?:placeholder|todo|tbd|stub)\b[^\n]*"
    r"|(?:placeholder|todo|tbd|stub))\s*$"
)


def _validate_production_url(url: str) -> None:
    if any(char.isspace() or ord(char) < 32 for char in url) or "\\" in url:
        raise ValueError("URL must not contain whitespace or backslashes")
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        parsed.port
    except ValueError as exc:
        raise ValueError("invalid URL") from exc
    if parsed.scheme.lower() not in ("http", "https") or not hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError("HTTP actions require an absolute http(s) URL without credentials")
    host = hostname.rstrip(".").lower()
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("invalid URL hostname") from exc
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("HTTP URLs must use a production domain, not an IP address")
    labels = host.split(".")
    if (len(labels) < 2 or any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in labels
    )):
        raise ValueError("HTTP URLs must use a valid production domain")
    if (labels[-1] in _TEST_SUFFIXES or any(label in _TEST_LABELS for label in labels)
            or any(host == domain or host.endswith("." + domain) for domain in _TEST_DOMAINS)):
        raise ValueError("test, demo, and placeholder endpoints are not allowed")
    decoded_path = unquote(unquote(parsed.path))
    decoded_query = unquote(unquote(parsed.query))
    if (any(ord(char) < 32 for char in decoded_path + decoded_query)
            or _KNOWN_TEST_REFERENCE.search(decoded_path + "?" + decoded_query)
            or _PLACEHOLDER.search(decoded_path) or _PLACEHOLDER.search(decoded_query)
            or any(segment.lower() in _TEST_LABELS for segment in decoded_path.split("/"))):
        raise ValueError("test or placeholder URL paths and parameters are not allowed")


def _validate_embedded_urls(value: Any) -> None:
    if isinstance(value, str):
        if _KNOWN_TEST_REFERENCE.search(value):
            raise ValueError("test, demo, and placeholder endpoints are not allowed")
        for match in _URL_IN_TEXT.finditer(value):
            _validate_production_url(match.group().rstrip(".,;:!?)"))
    elif isinstance(value, dict):
        for item in value.values():
            _validate_embedded_urls(item)
    elif isinstance(value, list):
        for item in value:
            _validate_embedded_urls(item)


class CostJustification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expense: str = Field(min_length=3)
    amount_basis: str = Field(min_length=3)
    necessity: str = Field(min_length=12)
    free_alternative: str = Field(min_length=12)

    @field_validator("expense", "amount_basis", "necessity", "free_alternative")
    @classmethod
    def substantive(cls, value: str, info: ValidationInfo) -> str:
        minimum = 3 if info.field_name in ("expense", "amount_basis") else 12
        if (len(value.strip()) < minimum or _PLACEHOLDER.search(value)
                or re.fullmatch(r"(?i)\s*(?:n/?a|none|unknown|not applicable)[.! ]*", value)):
            raise ValueError("cost justification must be specific and not a placeholder")
        return value.strip()

    @field_validator("amount_basis")
    @classmethod
    def numerical_basis(cls, value: str) -> str:
        if not any(char.isdigit() for char in value):
            raise ValueError("cost amount basis must include a number")
        return value


class InvalidHTTPActionURL(ValueError):
    """A generated HTTP action has an unusable or disallowed URL."""


class GeneratedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_number: int = Field(ge=1)
    action_type: str = Field(min_length=1)
    description: str = Field(min_length=1)
    tool_name: Literal["file", "http"]
    tool_input: Dict[str, Any]
    estimated_cost: float = Field(ge=0, allow_inf_nan=False)
    cost_justification: Optional[CostJustification] = None

    @field_validator("action_type", "description")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @model_validator(mode="after")
    def validate_tool_input(self):
        if self.tool_name == "file":
            operation = self.tool_input.get("operation")
            path = self.tool_input.get("path")
            if operation not in ("read", "write", "append") or not isinstance(path, str) or not path.strip():
                raise ValueError("file actions require a valid operation and path")
            if _PLACEHOLDER.search(path):
                raise ValueError("file paths must not contain placeholders")
            if Path(path).is_absolute() or PureWindowsPath(path).is_absolute() or PureWindowsPath(path).drive:
                raise ValueError("generated file paths must be relative to the output directory")
            output_path(path)
            if operation in ("write", "append"):
                content = self.tool_input.get("content")
                if not isinstance(content, str) or not content.strip() or _PLACEHOLDER_CONTENT.fullmatch(content):
                    raise ValueError("file write and append actions require nonempty deliverable content")
        else:
            method = self.tool_input.get("method")
            url = self.tool_input.get("url")
            if not isinstance(method, str) or method.upper() not in ("GET", "POST", "PUT", "DELETE"):
                raise ValueError("http actions require a valid method")
            if not isinstance(url, str):
                raise InvalidHTTPActionURL("http actions require an absolute HTTPS URL")
            try:
                validate_http_policy(url)
                _validate_production_url(url)
            except ValueError as exc:
                raise InvalidHTTPActionURL(str(exc)) from exc
        if self.estimated_cost > 0 and self.cost_justification is None:
            raise ValueError("paid actions require a cost justification")
        if self.estimated_cost > 0 and self.cost_justification is not None:
            numbers = re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.])", self.cost_justification.amount_basis)
            if Decimal(str(self.estimated_cost)) not in {Decimal(number) for number in numbers}:
                raise ValueError("cost amount basis must include the action's estimated cost")
        return self


class GeneratedPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    domain: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    estimated_cost: float = Field(ge=0, allow_inf_nan=False)
    estimated_revenue: float = Field(ge=0, allow_inf_nan=False)
    reasoning: str = Field(min_length=1)
    actions: List[GeneratedAction] = Field(min_length=1)

    @field_validator("domain", "title", "description", "reasoning")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @model_validator(mode="after")
    def validate_steps(self):
        if [action.step_number for action in self.actions] != list(range(1, len(self.actions) + 1)):
            raise ValueError("action steps must be consecutive and start at 1")
        action_cost = sum((Decimal(str(action.estimated_cost)) for action in self.actions), Decimal("0"))
        if action_cost != Decimal(str(self.estimated_cost)):
            raise ValueError("total estimated cost must equal the sum of action costs")
        _validate_embedded_urls(self.model_dump())
        return self


class LLMClient:
    """Thin wrapper around the Google Gemini API."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        load_dotenv()
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY not found. Set it in your .env file.")
        self.model = model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
        fallbacks = os.getenv("GEMINI_FALLBACK_MODELS")
        candidates = fallbacks.split(",") if fallbacks is not None else DEFAULT_FALLBACK_MODELS
        self.models = list(dict.fromkeys([self.model, *(name.strip() for name in candidates if name.strip())]))
        self.temperature = float(os.getenv("GEMINI_TEMPERATURE", "0.7"))
        self.max_tokens = int(os.getenv("GEMINI_MAX_TOKENS", "8192"))

        from google import genai

        self._client = genai.Client(api_key=self.api_key)

    def generate(self, prompt: str, json_output: bool = False) -> str:
        """Generate text from a prompt."""
        from google.genai import types

        config = types.GenerateContentConfig(
            temperature=self.temperature,
            max_output_tokens=self.max_tokens,
            response_mime_type="application/json" if json_output else None,
        )
        last_unavailable = None
        retries = 0
        for index, model in enumerate(self.models):
            for attempt in range(2):
                try:
                    response = self._client.models.generate_content(
                        model=model, contents=prompt, config=config
                    )
                except APIError as exc:
                    if exc.code == 404 and index > 0 and last_unavailable is not None:
                        logger.warning("Gemini fallback model %s is unavailable; skipping it", model)
                        break
                    if exc.code != 503:
                        raise
                    last_unavailable = exc
                    if attempt == 1 and index == len(self.models) - 1:
                        raise
                    delay = 0.5 * (2 ** min(retries, 3))
                    retries += 1
                    logger.warning("Gemini model %s returned 503; retrying after %.1f seconds", model, delay)
                    time.sleep(delay)
                    continue
                if not response.text:
                    raise ValueError("Gemini returned no text; the response may have been blocked or truncated.")
                return response.text
        if last_unavailable is not None:
            raise last_unavailable
        raise RuntimeError("No Gemini models were attempted")


class Planner:
    """Generates plans using Gemini."""

    def __init__(self, client: Optional[LLMClient] = None):
        self.client = client or LLMClient()

    def generate_plan(self, goal: str) -> Dict[str, Any]:
        """Return a plan dictionary for the given goal."""
        prompt = PLAN_PROMPT.format(goal=goal)
        if os.getenv("APP_ENV", "development").strip().lower() == "production":
            hosts = os.getenv("HTTP_ALLOWED_HOSTS", "").strip()
            prompt += (
                "\nProduction HTTP actions require HTTPS on port 443 and an exact host "
                f"from this list: {hosts or '(none)'}. Use file actions if no host is allowed."
            )
        for attempt in range(2):
            text = self.client.generate(prompt, json_output=True)
            try:
                return GeneratedPlan.model_validate(json.loads(text)).model_dump()
            except ValidationError as exc:
                url_errors = [item["ctx"]["error"] for item in exc.errors()
                              if isinstance(item.get("ctx", {}).get("error"), InvalidHTTPActionURL)]
                if not url_errors:
                    raise
                if attempt:
                    raise ValueError(f"Gemini could not produce a valid plan: {url_errors[0]}") from exc
                logger.warning("Gemini returned an invalid HTTP action URL; requesting a corrected plan")
                prompt += ("\nThe previous plan used an invalid or disallowed HTTP action URL. "
                           "Generate a complete replacement plan using only file actions with concrete deliverables.")
        raise RuntimeError("Plan generation did not complete")
