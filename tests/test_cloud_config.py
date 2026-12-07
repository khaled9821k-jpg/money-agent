import os
from unittest.mock import MagicMock

import pytest

from src import config, server
from src.agent.tools import FileTool


def test_configured_storage_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "persistent"))
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    assert config.database_path() == tmp_path / "persistent" / "agent.db"
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "db" / "custom.db"))
    assert config.database_path() == tmp_path / "db" / "custom.db"
    monkeypatch.setenv("DATABASE_PATH", "")
    with pytest.raises(ValueError, match="DATABASE_PATH"):
        config.database_path()


def test_server_binds_port_and_restricts_proxy_trust(monkeypatch):
    run = MagicMock()
    monkeypatch.setattr(server.uvicorn, "run", run)
    monkeypatch.setenv("PORT", "12345")
    monkeypatch.delenv("DROP_ROOT", raising=False)
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    server.main()
    assert run.call_args.kwargs["host"] == "0.0.0.0"
    assert run.call_args.kwargs["port"] == 12345
    assert run.call_args.kwargs["workers"] == 1
    assert run.call_args.kwargs["forwarded_allow_ips"] == "127.0.0.1"


def test_file_actions_stay_in_output_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    tool = FileTool("file", "test")
    assert tool.execute("write", "nested/draft.txt", "first")["success"]
    assert tool.execute("append", "nested/draft.txt", " second")["success"]
    assert tool.execute("read", "nested/draft.txt")["content"] == "first second"
    outside = tmp_path / "outside.txt"
    outside.write_text("unchanged", encoding="utf-8")
    for path in ("../outside.txt", str(outside), "nested/../../outside.txt", "C:\\outside.txt"):
        assert not tool.execute("write", path, "modified")["success"]
    assert outside.read_text(encoding="utf-8") == "unchanged"


def test_file_action_read_preserves_text_newline_behavior(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "data" / "outputs"
    root.mkdir(parents=True)
    (root / "lines.txt").write_bytes(b"first\r\nsecond\r\n")
    assert FileTool("file", "test").execute("read", "lines.txt")["content"] == "first\nsecond\n"


def test_file_actions_reject_symlink_and_hardlink_escapes(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    root = tmp_path / "data" / "outputs"
    root.mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("unchanged", encoding="utf-8")
    hardlink = root / "hardlink.txt"
    os.link(outside, hardlink)
    tool = FileTool("file", "test")
    assert not tool.execute("write", "hardlink.txt", "modified")["success"]
    try:
        (root / "link.txt").symlink_to(outside)
    except OSError:
        pass
    else:
        assert not tool.execute("write", "link.txt", "modified")["success"]
    assert outside.read_text(encoding="utf-8") == "unchanged"
