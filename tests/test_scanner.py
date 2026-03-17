"""Tests for Step 2: 静态安全扫描。"""

import pytest

from app.services.scanner import scan_skill


def test_safe_code_passes():
    code = "import json\n\ndef parse(data: str) -> dict:\n    return json.loads(data)\n"
    result = scan_skill(code)
    assert result.passed is True


def test_detects_os_import():
    code = "import os\n\ndef run():\n    os.system('ls')\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("os" in i.message for i in result.issues)


def test_detects_subprocess():
    code = "import subprocess\n\ndef run():\n    subprocess.run(['ls'])\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("subprocess" in i.message for i in result.issues)


def test_detects_eval():
    code = "def run(expr: str):\n    return eval(expr)\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("eval" in i.message for i in result.issues)


def test_detects_exec():
    code = "def run(code: str):\n    exec(code)\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("exec" in i.message for i in result.issues)


def test_detects_dunder_globals():
    code = "def run():\n    return run.__globals__\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("__globals__" in i.message for i in result.issues)


def test_detects_dunder_subclasses():
    code = "def run():\n    return object.__subclasses__()\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("__subclasses__" in i.message for i in result.issues)


def test_detects_unlisted_import():
    code = "import numpy\n\ndef run():\n    pass\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("allowlist" in i.message.lower() for i in result.issues)


def test_from_import_dangerous():
    code = "from os.path import join\n\ndef run():\n    pass\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("os" in i.message for i in result.issues)


def test_socket_import():
    code = "import socket\n\ndef run():\n    pass\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("socket" in i.message for i in result.issues)


def test_pickle_import():
    code = "import pickle\n\ndef run():\n    pass\n"
    result = scan_skill(code)
    assert result.passed is False
    assert any("pickle" in i.message for i in result.issues)
