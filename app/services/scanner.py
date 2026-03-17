"""Step 2: 静态安全扫描 — AST 分析检测潜在危险行为，快速拦截恶意代码。"""

import ast
from typing import Optional

from app.config import ALLOWED_IMPORTS, DANGEROUS_CALLS, DANGEROUS_IMPORTS, DANGEROUS_ATTRS
from app.models import PipelineResult, ValidationIssue


class _SecurityVisitor(ast.NodeVisitor):
    """遍历 AST 节点，收集所有安全违规。"""

    def __init__(self):
        self.issues: list[ValidationIssue] = []

    # --- import 检测 ---

    def visit_Import(self, node: ast.Import):
        for alias in node.names:
            top_module = alias.name.split(".")[0]
            if top_module in DANGEROUS_IMPORTS:
                self.issues.append(ValidationIssue(
                    field=f"line {node.lineno}",
                    message=f"Dangerous import: '{alias.name}' (module '{top_module}' is blocked).",
                ))
            elif top_module not in ALLOWED_IMPORTS:
                self.issues.append(ValidationIssue(
                    field=f"line {node.lineno}",
                    message=f"Import not in allowlist: '{alias.name}'. "
                            f"Allowed: {sorted(ALLOWED_IMPORTS)}",
                ))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom):
        if node.module:
            top_module = node.module.split(".")[0]
            if top_module in DANGEROUS_IMPORTS:
                self.issues.append(ValidationIssue(
                    field=f"line {node.lineno}",
                    message=f"Dangerous import: 'from {node.module}' (module '{top_module}' is blocked).",
                ))
            elif top_module not in ALLOWED_IMPORTS:
                self.issues.append(ValidationIssue(
                    field=f"line {node.lineno}",
                    message=f"Import not in allowlist: 'from {node.module}'. "
                            f"Allowed: {sorted(ALLOWED_IMPORTS)}",
                ))
        self.generic_visit(node)

    # --- 危险函数调用 ---

    def visit_Call(self, node: ast.Call):
        func_name = self._resolve_call_name(node.func)
        if func_name and func_name in DANGEROUS_CALLS:
            self.issues.append(ValidationIssue(
                field=f"line {node.lineno}",
                message=f"Dangerous function call: '{func_name}'.",
            ))
        # 检查裸名 eval / exec / compile
        if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec", "compile", "__import__"}:
            if func_name not in DANGEROUS_CALLS:
                self.issues.append(ValidationIssue(
                    field=f"line {node.lineno}",
                    message=f"Dangerous built-in call: '{node.func.id}'.",
                ))
        self.generic_visit(node)

    # --- 危险属性访问 ---

    def visit_Attribute(self, node: ast.Attribute):
        if node.attr in DANGEROUS_ATTRS:
            self.issues.append(ValidationIssue(
                field=f"line {node.lineno}",
                message=f"Dangerous attribute access: '{node.attr}'.",
            ))
        self.generic_visit(node)

    # --- 辅助方法 ---

    @staticmethod
    def _resolve_call_name(node: ast.expr) -> Optional[str]:
        """尝试将 Call 节点的 func 解析为 dotted name，如 'os.system'。"""
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            value_name = _SecurityVisitor._resolve_call_name(node.value)
            if value_name:
                return f"{value_name}.{node.attr}"
        return None


def scan_skill(source_code: str) -> PipelineResult:
    """对 Skill 源码做静态安全扫描。"""
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return PipelineResult(
            passed=False,
            step="scanning",
            issues=[ValidationIssue(field="source_code", message="Cannot parse source code.")],
        )

    visitor = _SecurityVisitor()
    visitor.visit(tree)

    return PipelineResult(passed=len(visitor.issues) == 0, step="scanning", issues=visitor.issues)
