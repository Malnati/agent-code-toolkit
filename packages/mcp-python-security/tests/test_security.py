import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_python_security import scanners
from mcp_python_security.server import (
    explain_and_remediate_rule,
    scan_python_file,
    scan_python_project,
    scan_python_snippet,
)
from mcp_python_security.workspace import ScanError

UNSAFE = (Path(__file__).parent / "fixtures" / "unsafe.txt").read_text("utf-8")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    monkeypatch.setenv("ALLOWED_WORKSPACE_DIR", str(root))
    monkeypatch.delenv("SEVERITY_THRESHOLD", raising=False)
    return root


def test_snippet_real_scanners():
    result = scan_python_snippet(UNSAFE)
    assert result["status"] == "FAIL"
    assert result["error"] is None
    ids = [entry["rule"] for entry in result["findings"]]
    assert {"S102", "S307", "S602", "S301", "S506", "S608", "PY_PATH_INPUT"} <= set(ids)
    assert ids.count("S102") == 1
    assert ids.count("S608") == 1
    assert all(entry["cwe"] for entry in result["findings"] if entry["rule"] in {"S102", "S608"})
    safe = "def run(cursor, value):\n    cursor.execute('SELECT id FROM users WHERE id = %s', (value,))"
    assert scan_python_snippet(safe)["status"] == "PASS"


def test_secret_redaction_and_determinism():
    value = "AKIA" + "IOSFODNN7EXAMPLE"
    source = f"example = {value!r}\n"
    result = scan_python_snippet(source)
    assert result["error"] is None
    assert any(item["rule"] == "SECRET" for item in result["findings"])
    assert value not in json.dumps(result)
    assert result == scan_python_snippet(source)


def test_file_project_and_escape(workspace):
    target = workspace / "bad.py"
    target.write_text(UNSAFE, encoding="utf-8")
    outside = workspace.parent / "outside.py"
    outside.write_text(UNSAFE, encoding="utf-8")
    (workspace / "link.py").symlink_to(outside)
    (workspace / "link_dir").symlink_to(workspace.parent, target_is_directory=True)
    assert scan_python_file(str(target))["findings"]
    for name in ("../outside.py", str(outside), "link.py", "link_dir/outside.py", "-help"):
        result = scan_python_file(name)
        assert result["error"]
        assert result["findings"] == []
    assert scan_python_project("link_dir")["error"]
    assert scan_python_snippet("x = 1", "../bad.py")["error"]
    assert scan_python_snippet("x = 1", "--bad.py")["error"]
    assert scan_python_project(".")["findings"]
    assert scan_python_project(".", "CRITICAL")["status"] == "PASS"


def test_offline_dependency_audit(workspace, monkeypatch):
    requirements = workspace / "requirements.txt"
    requirements.write_text("urllib3==1.24.1\n", encoding="utf-8")
    result = scan_python_project(".")
    assert result["error"] is None
    assert any(row["rule"].startswith("CVE-") and row["file"] == "requirements.txt"
               for row in result["findings"])
    manifest = workspace / "pyproject.toml"
    requirements.unlink()
    manifest.write_text('[project]\ndependencies = ["urllib3==1.24.1"]\n', encoding="utf-8")
    result = scan_python_project(".")
    assert result["error"] is None
    assert any(row["file"] == "pyproject.toml" for row in result["findings"])

    monkeypatch.delenv("OFFLINE_CACHE_DIR")
    assert "OFFLINE_CACHE_DIR" in scan_python_project(".")["error"]
    manifest.write_text('[project]\ndependencies = ["urllib3>=1"]\n', encoding="utf-8")
    assert "uv.lock" in scan_python_project(".")["error"]


def test_timeout_and_restricted_subprocess(tmp_path, monkeypatch):
    def timeout(argv, **kwargs):
        assert Path(argv[0]).is_absolute()
        assert kwargs["shell"] is False
        assert kwargs["timeout"] in (1, 30)
        assert "HTTPS_PROXY" not in kwargs["env"]
        assert "PYTHONPATH" not in kwargs["env"]
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(scanners.subprocess, "run", timeout)
    with pytest.raises(ScanError, match="tempo"):
        scanners.run_json("ruff", [], tmp_path, timeout=1)
    assert scan_python_snippet("x = 1")["error"]


def test_bounded_output_and_explanation():
    source = "\n".join(["exec(value)"] * 80)
    result = scan_python_snippet(source)
    assert result["summary"]["HIGH"] == 80
    assert result["truncated"] is True
    assert result["omitted"] + len(result["findings"]) == 80
    assert len(json.dumps(result)) < 10_000
    assert explain_and_remediate_rule("b602")["cwe"] == "CWE-78"
    assert explain_and_remediate_rule("PTH123")["status"] == "PASS"
    assert explain_and_remediate_rule("--config")["status"] == "FAIL"


def test_stdio_calls_all_tools(workspace):
    (workspace / "clean.py").write_text("value = 1\n", encoding="utf-8")

    async def call_tools():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "mcp_python_security.server"],
            env={name: os.environ[name] for name in (
                "ALLOWED_WORKSPACE_DIR", "PYTHON_SECURITY_TOOL_DIR", "OFFLINE_CACHE_DIR",
            )},
        )
        calls = {
            "scan_python_snippet": {"code": "x = 1"},
            "scan_python_file": {"file_path": "clean.py"},
            "scan_python_project": {},
            "explain_and_remediate_rule": {"rule_id": "S301"},
        }
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
            await session.initialize()
            listing = await session.list_tools()
            assert set(calls) == {tool.name for tool in listing.tools}
            for name, arguments in calls.items():
                result = await session.call_tool(name, arguments)
                assert not result.isError
                assert result.structuredContent["status"] == "PASS"

    asyncio.run(call_tools())
