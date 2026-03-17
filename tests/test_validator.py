"""Tests for Step 1: Schema 校验。"""

import pytest

from app.models import SkillRegisterRequest, SkillMeta, SkillCode
from app.services.validator import validate_skill


def _make_request(**overrides) -> SkillRegisterRequest:
    meta_kwargs = {
        "name": "test_skill",
        "version": "1.0.0",
        "description": "A simple test skill for unit testing.",
        "author": "tester",
        "tags": ["test"],
        "parameters": {
            "type": "object",
            "properties": {"x": {"type": "integer"}},
            "required": ["x"],
        },
    }
    code_kwargs = {
        "source_code": "def test_skill(x: int) -> int:\n    return x * 2",
        "dependencies": [],
        "entry_point": "test_skill",
    }
    meta_kwargs.update(overrides.get("meta", {}))
    code_kwargs.update(overrides.get("code", {}))
    return SkillRegisterRequest(meta=SkillMeta(**meta_kwargs), code=SkillCode(**code_kwargs), agent_id="test-agent")


def test_valid_skill_passes():
    result = validate_skill(_make_request())
    assert result.passed is True
    assert result.step == "validation"


def test_invalid_entry_point():
    req = _make_request(code={"entry_point": "nonexistent_func"})
    result = validate_skill(req)
    assert result.passed is False
    assert any("nonexistent_func" in i.message for i in result.issues)


def test_invalid_syntax():
    req = _make_request(code={"source_code": "def bad(:\n    pass"})
    result = validate_skill(req)
    assert result.passed is False
    assert any("syntax error" in i.message.lower() for i in result.issues)


def test_invalid_json_schema():
    req = _make_request(meta={"parameters": {"type": "invalid_type_here"}})
    result = validate_skill(req)
    assert result.passed is False
    assert any("JSON Schema" in i.message for i in result.issues)


def test_invalid_dependency_format():
    req = _make_request(code={"dependencies": ["not a valid dep!!!"]})
    result = validate_skill(req)
    assert result.passed is False
    assert any("dependency" in i.message.lower() for i in result.issues)
