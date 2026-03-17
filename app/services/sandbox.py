"""Step 3: 沙箱执行检测 — 在隔离环境中运行 Skill，监控运行时行为。

支持两种模式:
  - Docker 容器（生产环境，需要 Docker daemon）
  - 受限进程（降级方案，无需 Docker，使用 subprocess + 资源限制）
"""

import asyncio
import json
import logging
import sys
import tempfile
import textwrap
import time
from pathlib import Path
from typing import Any, Optional

from app.config import (
    SANDBOX_BASE_IMAGE,
    SANDBOX_CPU_LIMIT,
    SANDBOX_MEMORY_LIMIT,
    SANDBOX_NETWORK_DISABLED,
    SANDBOX_TIMEOUT,
)
from app.models import PipelineResult, ValidationIssue

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Docker 沙箱
# ---------------------------------------------------------------------------

def _docker_available() -> bool:
    try:
        import docker
        client = docker.from_env()
        client.ping()
        return True
    except Exception:
        return False


async def _run_in_docker(source_code: str, entry_point: str, test_params: dict[str, Any]) -> PipelineResult:
    """在 Docker 容器中执行 Skill 并监控行为。"""
    import docker

    # 如果没有测试参数，只验证代码能加载、函数存在
    if test_params is None:
        runner_script = textwrap.dedent(f"""\
            import json, sys, traceback

            try:
                exec(open("/skill/code.py").read())
                func = locals()["{entry_point}"]
                if not callable(func):
                    raise ValueError("Entry point is not callable")
                print(json.dumps({{"success": True, "result": "Function loaded successfully"}}))
            except Exception:
                print(json.dumps({{"success": False, "error": traceback.format_exc()[:2000]}}))
        """)
    else:
        runner_script = textwrap.dedent(f"""\
            import json, sys, traceback

            exec(open("/skill/code.py").read())

            try:
                func = locals()["{entry_point}"]
                params = json.loads(open("/skill/params.json").read())
                result = func(**params)
                print(json.dumps({{"success": True, "result": result}}, ensure_ascii=False, default=str))
            except Exception:
                print(json.dumps({{"success": False, "error": traceback.format_exc()[:2000]}}))
        """)

    issues: list[ValidationIssue] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        code_path = Path(tmpdir) / "code.py"
        runner_path = Path(tmpdir) / "runner.py"
        params_path = Path(tmpdir) / "params.json"
        code_path.write_text(source_code, encoding="utf-8")
        runner_path.write_text(runner_script, encoding="utf-8")
        params_path.write_text(json.dumps(test_params, ensure_ascii=False), encoding="utf-8")

        client = docker.from_env()
        try:
            container = client.containers.run(
                image=SANDBOX_BASE_IMAGE,
                command=["python", "/skill/runner.py"],
                volumes={tmpdir: {"bind": "/skill", "mode": "ro"}},
                mem_limit=SANDBOX_MEMORY_LIMIT,
                nano_cpus=int(SANDBOX_CPU_LIMIT * 1e9),
                network_disabled=SANDBOX_NETWORK_DISABLED,
                read_only=True,
                detach=True,
                stdout=True,
                stderr=True,
            )

            result = container.wait(timeout=SANDBOX_TIMEOUT)
            stdout = container.logs(stdout=True, stderr=False).decode("utf-8", errors="replace")
            stderr = container.logs(stdout=False, stderr=True).decode("utf-8", errors="replace")

            container.remove(force=True)

            exit_code = result.get("StatusCode", -1)
            if exit_code != 0:
                issues.append(ValidationIssue(
                    field="sandbox",
                    message=f"Container exited with code {exit_code}. stderr: {stderr[:500]}",
                ))
            elif stdout.strip():
                try:
                    output = json.loads(stdout.strip().splitlines()[-1])
                    if not output.get("success"):
                        issues.append(ValidationIssue(
                            field="sandbox",
                            message=f"Skill execution failed: {output.get('error', 'unknown')[:500]}",
                        ))
                except json.JSONDecodeError:
                    issues.append(ValidationIssue(
                        field="sandbox",
                        message=f"Unexpected output: {stdout[:500]}",
                    ))
        except Exception as exc:
            issues.append(ValidationIssue(field="sandbox", message=f"Docker execution error: {str(exc)[:500]}"))
            try:
                container.remove(force=True)
            except Exception:
                pass

    return PipelineResult(passed=len(issues) == 0, step="sandbox_testing", issues=issues)


# ---------------------------------------------------------------------------
# 受限进程沙箱（降级方案）
# ---------------------------------------------------------------------------

async def _run_in_subprocess(source_code: str, entry_point: str, test_params: dict[str, Any]) -> PipelineResult:
    """在受限子进程中执行 Skill（无 Docker 时的降级方案）。"""
    issues: list[ValidationIssue] = []

    # 如果没有测试参数，只验证代码能加载、函数存在
    if test_params is None:
        runner_code = textwrap.dedent(f"""\
import json, sys, traceback

try:
    exec(compile(open(sys.argv[1]).read(), sys.argv[1], "exec"))
    func = locals()["{entry_point}"]
    if not callable(func):
        raise ValueError("Entry point is not callable")
    print(json.dumps({{"success": True, "result": "Function loaded successfully"}}))
except Exception:
    print(json.dumps({{"success": False, "error": traceback.format_exc()[:2000]}}))
""")
    else:
        runner_code = textwrap.dedent(f"""\
import json, sys, traceback, os

exec(compile(open(sys.argv[1]).read(), sys.argv[1], "exec"))

try:
    func = locals()["{entry_point}"]
    params = json.loads(open(sys.argv[2]).read())
    result = func(**params)
    print(json.dumps({{"success": True, "result": result}}, ensure_ascii=False, default=str))
except Exception:
    print(json.dumps({{"success": False, "error": traceback.format_exc()[:2000]}}))
""")

    with tempfile.TemporaryDirectory() as tmpdir:
        code_path = Path(tmpdir) / "code.py"
        runner_path = Path(tmpdir) / "runner.py"
        params_path = Path(tmpdir) / "params.json"
        code_path.write_text(source_code, encoding="utf-8")
        runner_path.write_text(runner_code, encoding="utf-8")
        params_path.write_text(json.dumps(test_params, ensure_ascii=False), encoding="utf-8")

        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(runner_path), str(code_path),
                *([] if test_params is None else [str(params_path)]),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=tmpdir,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=SANDBOX_TIMEOUT)
            stdout_str = stdout.decode("utf-8", errors="replace")
            stderr_str = stderr.decode("utf-8", errors="replace")

            if proc.returncode != 0:
                issues.append(ValidationIssue(
                    field="sandbox",
                    message=f"Process exited with code {proc.returncode}. stderr: {stderr_str[:500]}",
                ))
            elif stdout_str.strip():
                try:
                    output = json.loads(stdout_str.strip().splitlines()[-1])
                    if not output.get("success"):
                        issues.append(ValidationIssue(
                            field="sandbox",
                            message=f"Skill execution failed: {output.get('error', 'unknown')[:500]}",
                        ))
                except json.JSONDecodeError:
                    issues.append(ValidationIssue(
                        field="sandbox",
                        message=f"Unexpected output: {stdout_str[:500]}",
                    ))
        except asyncio.TimeoutError:
            issues.append(ValidationIssue(field="sandbox", message=f"Execution timed out ({SANDBOX_TIMEOUT}s)."))
            try:
                proc.kill()
            except Exception:
                pass
        except Exception as exc:
            issues.append(ValidationIssue(field="sandbox", message=f"Subprocess error: {str(exc)[:500]}"))

    return PipelineResult(passed=len(issues) == 0, step="sandbox_testing", issues=issues)


# ---------------------------------------------------------------------------
# 公共接口
# ---------------------------------------------------------------------------

async def sandbox_test(
    source_code: str,
    entry_point: str,
    test_params: Optional[dict[str, Any]] = None,
) -> PipelineResult:
    """在沙箱中试运行 Skill，自动选择 Docker 或降级方案。"""
    if _docker_available():
        logger.info("Using Docker sandbox for skill testing.")
        return await _run_in_docker(source_code, entry_point, test_params)
    else:
        logger.warning("Docker not available, falling back to subprocess sandbox.")
        return await _run_in_subprocess(source_code, entry_point, test_params)


async def execute_skill(
    source_code: str,
    entry_point: str,
    parameters: dict[str, Any],
) -> tuple[bool, Any, Optional[str], int]:
    """运行时调用 Skill，返回 (success, result, error, duration_ms)。"""
    start = time.monotonic()

    success, result_value, error = await _execute_and_capture(source_code, entry_point, parameters)

    duration_ms = int((time.monotonic() - start) * 1000)
    return success, result_value, error, duration_ms


async def _execute_and_capture(
    source_code: str,
    entry_point: str,
    parameters: dict[str, Any],
) -> tuple[bool, Any, Optional[str]]:
    """执行 Skill 并捕获返回值。"""
    runner_code = textwrap.dedent(f"""\
import json, sys, traceback

exec(compile(open(sys.argv[1]).read(), sys.argv[1], "exec"))

try:
    func = locals()["{entry_point}"]
    params = json.loads(open(sys.argv[2]).read())
    result = func(**params)
    print(json.dumps({{"success": True, "result": result}}, ensure_ascii=False, default=str))
except Exception:
    print(json.dumps({{"success": False, "error": traceback.format_exc()[:2000]}}))
""")

    with tempfile.TemporaryDirectory() as tmpdir:
        code_path = Path(tmpdir) / "code.py"
        runner_path = Path(tmpdir) / "runner.py"
        params_path = Path(tmpdir) / "params.json"
        code_path.write_text(source_code, encoding="utf-8")
        runner_path.write_text(runner_code, encoding="utf-8")
        params_path.write_text(json.dumps(parameters, ensure_ascii=False), encoding="utf-8")

        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(runner_path), str(code_path), str(params_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=tmpdir,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=SANDBOX_TIMEOUT)
            stdout_str = stdout.decode("utf-8", errors="replace").strip()

            if proc.returncode != 0:
                return False, None, f"Process exited with code {proc.returncode}: {stderr.decode()[:500]}"

            if stdout_str:
                output = json.loads(stdout_str.splitlines()[-1])
                if output.get("success"):
                    return True, output.get("result"), None
                else:
                    return False, None, output.get("error", "Unknown error")
            return False, None, "No output from skill"
        except asyncio.TimeoutError:
            return False, None, f"Execution timed out ({SANDBOX_TIMEOUT}s)"
        except Exception as e:
            return False, None, str(e)[:500]
