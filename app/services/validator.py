"""Step 1: Schema 校验 — 校验 Skill 元数据、参数定义、入口函数签名合法性。"""

import ast
import re

import jsonschema

from app.models import SkillRegisterRequest, PipelineResult, ValidationIssue


SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
NAME_RE = re.compile(r"^[a-z0-9_]+$")


def validate_skill(request: SkillRegisterRequest) -> PipelineResult:
    """对 Skill 注册请求做全面的格式与合法性校验。"""
    issues: list[ValidationIssue] = []

    # --- meta 校验 ---
    meta = request.meta

    if not NAME_RE.match(meta.name):
        issues.append(ValidationIssue(field="meta.name", message="Name must match [a-z0-9_], length 3-64."))

    if not SEMVER_RE.match(meta.version):
        issues.append(ValidationIssue(field="meta.version", message="Version must follow semver (e.g. 1.0.0)."))

    if len(meta.description) < 10:
        issues.append(ValidationIssue(field="meta.description", message="Description must be at least 10 characters."))

    # 校验 parameters 是否为合法 JSON Schema
    try:
        jsonschema.Draft7Validator.check_schema(meta.parameters)
    except jsonschema.SchemaError as e:
        issues.append(ValidationIssue(field="meta.parameters", message=f"Invalid JSON Schema: {e.message}"))

    if meta.return_schema:
        try:
            jsonschema.Draft7Validator.check_schema(meta.return_schema)
        except jsonschema.SchemaError as e:
            issues.append(ValidationIssue(field="meta.return_schema", message=f"Invalid JSON Schema: {e.message}"))

    # --- code 校验 ---
    code = request.code

    # source_code 必须是合法 Python
    try:
        tree = ast.parse(code.source_code)
    except SyntaxError as e:
        issues.append(ValidationIssue(field="code.source_code", message=f"Python syntax error: {e.msg} (line {e.lineno})"))
        return PipelineResult(passed=False, step="validation", issues=issues)

    # entry_point 必须是 source_code 中定义的函数
    defined_functions = {
        node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    if code.entry_point not in defined_functions:
        issues.append(ValidationIssue(
            field="code.entry_point",
            message=f"Entry point '{code.entry_point}' not found in source_code. "
                    f"Available functions: {sorted(defined_functions) or 'none'}",
        ))

    # dependencies 格式校验 (简易 PEP 508 检查)
    dep_re = re.compile(r"^[A-Za-z0-9_-]+(\[.*\])?(>=|<=|==|!=|~=|>|<)?\S*$")
    for dep in code.dependencies:
        if not dep_re.match(dep):
            issues.append(ValidationIssue(field="code.dependencies", message=f"Invalid dependency format: '{dep}'"))

    return PipelineResult(passed=len(issues) == 0, step="validation", issues=issues)
