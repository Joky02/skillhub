"""Tests for Step 3: 沙箱执行检测。"""

import pytest

from app.services.sandbox import sandbox_test


@pytest.mark.asyncio
async def test_safe_skill_passes():
    code = "def add(a: int, b: int) -> int:\n    return a + b\n"
    result = await sandbox_test(code, "add", {"a": 1, "b": 2})
    assert result.passed is True


@pytest.mark.asyncio
async def test_runtime_error_detected():
    code = "def fail():\n    raise RuntimeError('boom')\n"
    result = await sandbox_test(code, "fail", {})
    assert result.passed is False
    assert any("boom" in i.message or "RuntimeError" in i.message for i in result.issues)


@pytest.mark.asyncio
async def test_syntax_error_code():
    code = "def bad(:\n    pass\n"
    result = await sandbox_test(code, "bad", {})
    assert result.passed is False
