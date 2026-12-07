"""Tool registry and execution interface."""
import json
import ipaddress
import os
import re
import stat
import requests
from typing import Any, Dict, Callable, List
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import urlsplit

from ..config import data_directory, output_path


def validate_http_policy(url: str) -> None:
    if (not isinstance(url, str) or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url)
            or "\\" in url or re.search(r"%(?![0-9a-fA-F]{2})", url)):
        raise ValueError("HTTP actions require a valid HTTPS URL without credentials")
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("HTTP actions require a valid HTTPS URL without credentials") from exc
    if (parsed.scheme != "https" or not hostname or parsed.username is not None
            or parsed.password is not None or port == 0):
        raise ValueError("HTTP actions require a valid HTTPS URL without credentials")
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        try:
            host = hostname.rstrip(".").encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValueError("HTTP actions require a valid HTTPS hostname") from exc
        if (not host or len(host) > 253 or hostname.endswith("..")
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                       for label in host.lower().split("."))):
            raise ValueError("HTTP actions require a valid HTTPS hostname")
    if os.getenv("APP_ENV", "development").strip().lower() != "production":
        return
    allowed = {host.strip().lower() for host in os.getenv("HTTP_ALLOWED_HOSTS", "").split(",") if host.strip()}
    if hostname.lower() not in allowed or port not in (None, 443):
        raise ValueError("Production HTTP actions require HTTPS and an exact host in HTTP_ALLOWED_HOSTS")


class Tool(ABC):
    """Base class for all tools."""

    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description

    @abstractmethod
    def execute(self, **kwargs) -> Dict[str, Any]:
        """Execute the tool with given parameters."""
        pass


class HTTPTool(Tool):
    """Execute HTTP requests."""

    def execute(self, method: str, url: str, headers: Dict = None, 
                data: Dict = None, timeout: int = 30, **kwargs) -> Dict[str, Any]:
        """Execute an HTTP request."""
        try:
            validate_http_policy(url)
            if method.upper() == "GET":
                response = requests.get(url, headers=headers, timeout=timeout, allow_redirects=False)
            elif method.upper() == "POST":
                response = requests.post(url, headers=headers, json=data, timeout=timeout, allow_redirects=False)
            elif method.upper() == "PUT":
                response = requests.put(url, headers=headers, json=data, timeout=timeout, allow_redirects=False)
            elif method.upper() == "DELETE":
                response = requests.delete(url, headers=headers, timeout=timeout, allow_redirects=False)
            else:
                return {"success": False, "error": f"Unsupported method: {method}"}

            return {
                "success": 200 <= response.status_code < 300,
                "status_code": response.status_code,
                "body": response.text,
                "headers": dict(response.headers),
            }
        except Exception as e:
            return {"success": False, "error": str(e)}


class FileTool(Tool):
    """File operations tool."""

    def execute(self, operation: str, path: str, content: str = None, **kwargs) -> Dict[str, Any]:
        """Execute file operations."""
        try:
            if operation not in ("read", "write", "append"):
                return {"success": False, "error": f"Unsupported operation: {operation}"}
            target = output_path(path)
            root = data_directory().resolve() / "outputs"
            root.mkdir(parents=True, exist_ok=True)
            if os.name == "posix":
                with self._open_posix(root, target, operation) as file:
                    if operation == "read":
                        return {"success": True, "content": file.read()}
                    file.write(content)
            else:
                directory = root
                for part in target.relative_to(root).parts[:-1]:
                    directory = directory / part
                    if directory.is_symlink() or (hasattr(directory, "is_junction") and directory.is_junction()):
                        raise ValueError("Symbolic links and junctions are not allowed in output paths")
                    directory.mkdir(exist_ok=True)
                output_path(path)
                if target.is_symlink() or (hasattr(target, "is_junction") and target.is_junction()):
                    raise ValueError("Symbolic links and junctions are not allowed in output paths")
                if target.exists() and target.stat().st_nlink != 1:
                    raise ValueError("Hard-linked output files are not allowed")
                mode = {"read": "r", "write": "w", "append": "a"}[operation]
                with target.open(mode, encoding="utf-8") as file:
                    if operation == "read":
                        return {"success": True, "content": file.read()}
                    file.write(content)
            return {"success": True, "message": f"File {operation} completed at {target}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    def _open_posix(root: Path, target: Path, operation: str):
        """Open beneath the output directory without following links."""
        parts = target.relative_to(root).parts
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        directory_fd = os.open(root, directory_flags)
        try:
            for part in parts[:-1]:
                try:
                    next_fd = os.open(part, directory_flags, dir_fd=directory_fd)
                except FileNotFoundError:
                    if operation == "read":
                        raise
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=directory_fd)
                    except FileExistsError:
                        pass
                    next_fd = os.open(part, directory_flags, dir_fd=directory_fd)
                os.close(directory_fd)
                directory_fd = next_fd
            flags = os.O_NOFOLLOW | os.O_NONBLOCK
            flags |= os.O_RDONLY if operation == "read" else os.O_WRONLY | os.O_CREAT
            if operation == "append":
                flags |= os.O_APPEND
            file_fd = os.open(parts[-1], flags, 0o600, dir_fd=directory_fd)
            try:
                info = os.fstat(file_fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("Output must be a regular file without hard links")
                if operation == "write":
                    os.ftruncate(file_fd, 0)
                return os.fdopen(file_fd, "r" if operation == "read" else "w", encoding="utf-8")
            except BaseException:
                os.close(file_fd)
                raise
        finally:
            os.close(directory_fd)


class ToolRegistry:
    """Registry of available tools."""

    def __init__(self):
        self.tools: Dict[str, Tool] = {}
        self._register_built_in_tools()

    def _register_built_in_tools(self) -> None:
        """Register built-in tools."""
        self.tools["http"] = HTTPTool("http", "Execute HTTP requests")
        self.tools["file"] = FileTool("file", "File operations (read, write, append)")

    def register(self, tool: Tool) -> None:
        """Register a custom tool."""
        self.tools[tool.name] = tool

    def execute(self, tool_name: str, **kwargs) -> Dict[str, Any]:
        """Execute a registered tool."""
        if tool_name not in self.tools:
            return {"success": False, "error": f"Tool not found: {tool_name}"}

        tool = self.tools[tool_name]
        try:
            return tool.execute(**kwargs)
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_tool_specs(self) -> List[Dict]:
        """Get specifications for all registered tools."""
        return [
            {
                "name": tool.name,
                "description": tool.description,
            }
            for tool in self.tools.values()
        ]


# Global registry
_registry = ToolRegistry()


def get_registry() -> ToolRegistry:
    """Get the global tool registry."""
    return _registry
