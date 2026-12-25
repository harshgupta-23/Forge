"""test_security.py — Workspace path jail, attached-file whitelist, env scrubbing, DLP masking, and AST checks."""

import os
from pathlib import Path

from tools.security import (
    is_path_safe,
    set_active_attached_files,
    get_sanitized_environment,
    mask_secrets,
)
from tools.run_local_python_script import _inspect_code_ast


def test_path_jail_and_blocklist(tmp_work_dir):
    safe_file = tmp_work_dir / "notes.txt"
    ok, _ = is_path_safe(safe_file, work_dir=tmp_work_dir)
    assert ok

    # Traversal outside workspace
    ok, _ = is_path_safe(tmp_work_dir / ".." / "escape.txt", work_dir=tmp_work_dir)
    assert not ok

    # Unconditional credential/system blocks
    for blocked in (tmp_work_dir / ".env", tmp_work_dir / "config.json", Path.home() / ".ssh" / "id_rsa"):
        ok, _ = is_path_safe(blocked, work_dir=tmp_work_dir)
        assert not ok


def test_attached_file_whitelist_is_file_scoped(tmp_work_dir, tmp_path):
    outside_dir = tmp_path / "external"
    outside_dir.mkdir()
    attached = outside_dir / "report.txt"
    sibling = outside_dir / "secret_sibling.txt"
    attached.write_text("ok")
    sibling.write_text("nope")

    set_active_attached_files({"report.txt": str(attached)})
    try:
        assert is_path_safe(attached, work_dir=tmp_work_dir)[0] is True
        assert is_path_safe(sibling, work_dir=tmp_work_dir)[0] is False
    finally:
        set_active_attached_files({})


def test_env_scrubbing_and_secret_masking(monkeypatch, tmp_work_dir):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-1234567890abcdefghijklmnop")
    monkeypatch.setenv("DATABASE_URL", "postgresql://admin:supersecret@db:5432/prod")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")

    env = get_sanitized_environment(work_dir=tmp_work_dir)
    assert "OPENAI_API_KEY" not in env
    assert "DATABASE_URL" not in env
    assert "AWS_SECRET_ACCESS_KEY" not in env

    leaked = (
        "key=sk-1234567890abcdefghijklmnopqrstuvwxyz "
        "gh=ghp_1234567890abcdefghijklmnopqrstuvwxyz "
        "db=postgresql://user:MySecretPass123@localhost:5432/app"
    )
    masked = mask_secrets(leaked)
    assert "sk-1234567890" not in masked
    assert "ghp_1234567890" not in masked
    assert "MySecretPass123" not in masked


def test_ast_static_inspection():
    assert _inspect_code_ast("import math\nprint(math.sqrt(16))")[0] is True
    assert _inspect_code_ast("import ctypes\nctypes.CDLL('libc.so.6')")[0] is False
    assert _inspect_code_ast("eval('1+1')")[0] is False
    assert _inspect_code_ast("exec('print(1)')")[0] is False
    assert _inspect_code_ast("from pty import spawn")[0] is False
