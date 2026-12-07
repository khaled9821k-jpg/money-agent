"""Environment-backed paths shared by the CLI and dashboard."""
import os
from pathlib import Path, PureWindowsPath

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _configured_path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def data_directory() -> Path:
    value = os.getenv("DATA_DIR", "data")
    if not value.strip():
        raise ValueError("DATA_DIR must not be empty")
    return _configured_path(value)


def database_path() -> Path:
    value = os.getenv("DATABASE_PATH")
    if value is None:
        return data_directory() / "agent.db"
    if not value.strip():
        raise ValueError("DATABASE_PATH must not be empty")
    return _configured_path(value)


def output_directory() -> Path:
    return data_directory() / "outputs"


def output_path(value: str) -> Path:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("File path must be a nonempty string")
    root = data_directory().resolve() / "outputs"
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        raise ValueError("Output directory cannot be a symbolic link")
    path = Path(value)
    if not path.is_absolute():
        if PureWindowsPath(value).drive or value.startswith(("\\", "/")):
            raise ValueError("File path must be relative to the output directory")
        path = Path(value.replace("\\", "/"))
        path = root / path
    if ".." in path.parts:
        raise ValueError("File path cannot contain parent traversal")
    resolved = path.resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("File path must be inside the output directory") from exc
    if not relative.parts:
        raise ValueError("File path must name a file")
    return path
