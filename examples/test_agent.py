#!/usr/bin/env python3
"""
测试 Agent — 模拟真实 Agent 对 Skill Hub 的完整读写流程。

测试场景:
  1. Agent-A 写入公开 Skill (add_numbers)
  2. Agent-A 写入私有 Skill (secret_multiply)
  3. Agent-B 读取 Skill 列表（只能看到公开的）
  4. Agent-B 尝试读取私有 Skill（应被拒绝）
  5. Agent-A 读取自己的私有 Skill（应成功）
  6. Agent-A 调用自己的 Skill
  7. Agent-B 调用公开 Skill
  8. Agent-B 尝试调用私有 Skill（应被拒绝）
  9. 语义搜索: 用自然语言查找 Skill
  10. Agent-A 更新 Skill（版本升级）
  11. Agent-B 尝试删除 Agent-A 的 Skill（应被拒绝）
  12. Agent-A 删除自己的 Skill

用法:
  1. 启动服务: uvicorn app.main:app --reload
  2. 运行本脚本: python examples/test_agent.py
"""

import json
import time
import sys

import httpx

BASE = "http://localhost:8000/api/v1"
AGENT_A = "agent-alpha-001"
AGENT_B = "agent-beta-002"

# ---- Skill 定义 ----

PUBLIC_SKILL = {
    "meta": {
        "name": "add_numbers",
        "version": "1.0.0",
        "description": "Add two numbers together and return the sum.",
        "author": "agent-alpha",
        "tags": ["math", "utility"],
        "parameters": {
            "type": "object",
            "properties": {
                "a": {"type": "number", "description": "First number"},
                "b": {"type": "number", "description": "Second number"},
            },
            "required": ["a", "b"],
        },
        "visibility": "public",
    },
    "code": {
        "entry_point": "add_numbers",
        "dependencies": [],
        "source_code": "def add_numbers(a: float, b: float) -> float:\n    return a + b\n",
    },
    "agent_id": AGENT_A,
}

PRIVATE_SKILL = {
    "meta": {
        "name": "secret_multiply",
        "version": "1.0.0",
        "description": "Multiply two numbers secretly, only for the owner agent.",
        "author": "agent-alpha",
        "tags": ["math", "private"],
        "parameters": {
            "type": "object",
            "properties": {
                "x": {"type": "number"},
                "y": {"type": "number"},
            },
            "required": ["x", "y"],
        },
        "visibility": "private",
    },
    "code": {
        "entry_point": "secret_multiply",
        "dependencies": [],
        "source_code": "def secret_multiply(x: float, y: float) -> float:\n    return x * y\n",
    },
    "agent_id": AGENT_A,
}

TEXT_REVERSE_SKILL = {
    "meta": {
        "name": "text_reverse",
        "version": "1.0.0",
        "description": "Reverse a given text string, useful for text manipulation and processing.",
        "author": "agent-beta",
        "tags": ["text", "utility", "string"],
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to reverse"},
            },
            "required": ["text"],
        },
        "visibility": "public",
    },
    "code": {
        "entry_point": "text_reverse",
        "dependencies": [],
        "source_code": "def text_reverse(text: str) -> str:\n    return text[::-1]\n",
    },
    "agent_id": AGENT_B,
}

# ---- 工具函数 ----

passed = 0
failed = 0


def check(name: str, condition: bool, detail: str = ""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✅ {name}")
    else:
        failed += 1
        print(f"  ❌ {name}  — {detail}")


def wait_for_approval(skill_id: str, agent_id: str, timeout: int = 15) -> dict:
    """等待 Skill 审批完成。"""
    for _ in range(timeout):
        time.sleep(1)
        resp = httpx.get(f"{BASE}/skills/{skill_id}", params={"agent_id": agent_id})
        if resp.status_code == 200:
            detail = resp.json()
            if detail["status"] not in ("pending", "validating", "scanning", "sandbox_testing"):
                return detail
    return {"status": "timeout"}


def register_skill(skill_def: dict) -> str:
    """注册 Skill 并返回 ID。"""
    resp = httpx.post(f"{BASE}/skills", json=skill_def)
    assert resp.status_code == 201, f"注册失败: {resp.status_code} {resp.text}"
    return resp.json()["id"]


# ====================================================================
# 测试开始
# ====================================================================

def main():
    global passed, failed

    print("=" * 60)
    print("  Skill Hub Agent 读写测试")
    print("=" * 60)

    # ------------------------------------------------------------------
    # 1. Agent-A 写入公开 Skill
    # ------------------------------------------------------------------
    print("\n📝 [1] Agent-A 注册公开 Skill: add_numbers")
    public_id = register_skill(PUBLIC_SKILL)
    public_detail = wait_for_approval(public_id, AGENT_A)
    check("公开 Skill 注册并通过审批", public_detail["status"] == "approved",
          f"status={public_detail['status']}, reason={public_detail.get('rejection_reason')}")

    # ------------------------------------------------------------------
    # 2. Agent-A 写入私有 Skill
    # ------------------------------------------------------------------
    print("\n🔒 [2] Agent-A 注册私有 Skill: secret_multiply")
    private_id = register_skill(PRIVATE_SKILL)
    private_detail = wait_for_approval(private_id, AGENT_A)
    check("私有 Skill 注册并通过审批", private_detail["status"] == "approved",
          f"status={private_detail['status']}")

    # ------------------------------------------------------------------
    # 3. Agent-B 注册一个公开 Skill
    # ------------------------------------------------------------------
    print("\n📝 [3] Agent-B 注册公开 Skill: text_reverse")
    reverse_id = register_skill(TEXT_REVERSE_SKILL)
    reverse_detail = wait_for_approval(reverse_id, AGENT_B)
    check("Agent-B Skill 注册并通过审批", reverse_detail["status"] == "approved",
          f"status={reverse_detail['status']}")

    # ------------------------------------------------------------------
    # 4. Agent-B 读取 Skill 列表 — 只能看到公开的
    # ------------------------------------------------------------------
    print("\n📖 [4] Agent-B 读取 Skill 列表")
    resp = httpx.get(f"{BASE}/skills", params={"agent_id": AGENT_B, "status": "approved"})
    items = resp.json()["items"]
    names = [i["name"] for i in items]
    check("Agent-B 能看到 add_numbers（公开）", "add_numbers" in names, f"可见列表: {names}")
    check("Agent-B 能看到 text_reverse（自己的）", "text_reverse" in names, f"可见列表: {names}")
    check("Agent-B 看不到 secret_multiply（Agent-A 私有）",
          "secret_multiply" not in names, f"可见列表: {names}")

    # ------------------------------------------------------------------
    # 5. Agent-B 尝试读取 Agent-A 的私有 Skill — 应被拒绝
    # ------------------------------------------------------------------
    print("\n🚫 [5] Agent-B 尝试读取 Agent-A 的私有 Skill")
    resp = httpx.get(f"{BASE}/skills/{private_id}", params={"agent_id": AGENT_B})
    check("Agent-B 被拒绝访问私有 Skill (403)", resp.status_code == 403,
          f"status_code={resp.status_code}")

    # ------------------------------------------------------------------
    # 6. Agent-A 读取自己的私有 Skill — 应成功
    # ------------------------------------------------------------------
    print("\n🔓 [6] Agent-A 读取自己的私有 Skill")
    resp = httpx.get(f"{BASE}/skills/{private_id}", params={"agent_id": AGENT_A})
    check("Agent-A 可以访问自己的私有 Skill (200)", resp.status_code == 200,
          f"status_code={resp.status_code}")
    if resp.status_code == 200:
        detail = resp.json()
        check("详情包含 entry_point", detail.get("entry_point") == "secret_multiply",
              f"entry_point={detail.get('entry_point')}")
        check("详情包含 dependencies", isinstance(detail.get("dependencies"), list),
              f"dependencies={detail.get('dependencies')}")
        check("详情包含 owner_agent_id", detail.get("owner_agent_id") == AGENT_A,
              f"owner={detail.get('owner_agent_id')}")
        check("详情包含 visibility=private", detail.get("visibility") == "private",
              f"visibility={detail.get('visibility')}")

    # ------------------------------------------------------------------
    # 7. Agent-A 调用自己的公开 Skill
    # ------------------------------------------------------------------
    print("\n🚀 [7] Agent-A 调用 add_numbers(10, 32)")
    resp = httpx.post(f"{BASE}/skills/{public_id}/invoke", json={
        "parameters": {"a": 10, "b": 32},
        "agent_id": AGENT_A,
    }, timeout=30.0)
    result = resp.json()
    check("调用成功", result.get("success") is True, f"error={result.get('error')}")
    check("返回结果 = 42", result.get("result") == 42, f"result={result.get('result')}")

    # ------------------------------------------------------------------
    # 8. Agent-B 调用公开 Skill
    # ------------------------------------------------------------------
    print("\n🚀 [8] Agent-B 调用 text_reverse('Hello')")
    resp = httpx.post(f"{BASE}/skills/{reverse_id}/invoke", json={
        "parameters": {"text": "Hello"},
        "agent_id": AGENT_B,
    }, timeout=30.0)
    result = resp.json()
    check("Agent-B 调用成功", result.get("success") is True, f"error={result.get('error')}")
    check("返回 'olleH'", result.get("result") == "olleH", f"result={result.get('result')}")

    # ------------------------------------------------------------------
    # 9. Agent-B 调用 Agent-A 的私有 Skill — 应被拒绝
    # ------------------------------------------------------------------
    print("\n🚫 [9] Agent-B 尝试调用 Agent-A 的私有 Skill")
    resp = httpx.post(f"{BASE}/skills/{private_id}/invoke", json={
        "parameters": {"x": 3, "y": 7},
        "agent_id": AGENT_B,
    }, timeout=30.0)
    check("Agent-B 被拒绝调用私有 Skill (403)", resp.status_code == 403,
          f"status_code={resp.status_code}")

    # ------------------------------------------------------------------
    # 10. Agent-A 调用自己的私有 Skill — 应成功
    # ------------------------------------------------------------------
    print("\n🔓 [10] Agent-A 调用自己的私有 Skill: secret_multiply(3, 7)")
    resp = httpx.post(f"{BASE}/skills/{private_id}/invoke", json={
        "parameters": {"x": 3, "y": 7},
        "agent_id": AGENT_A,
    }, timeout=30.0)
    result = resp.json()
    check("Agent-A 调用私有 Skill 成功", result.get("success") is True,
          f"error={result.get('error')}")
    check("返回结果 = 21", result.get("result") == 21, f"result={result.get('result')}")

    # ------------------------------------------------------------------
    # 11. 语义搜索（Embedding 优先，TF-IDF 回退）
    # ------------------------------------------------------------------
    print("\n🔍 [11] 语义搜索: 'add two numbers sum'")
    resp = httpx.post(f"{BASE}/skills/search", json={
        "query": "add two numbers sum",
        "agent_id": AGENT_A,
        "top_k": 3,
    }, timeout=30.0)
    check("搜索请求成功 (200)", resp.status_code == 200, f"status={resp.status_code}")
    if resp.status_code == 200:
        results = resp.json()
        check("搜索返回结果", len(results) > 0, "返回空列表")
        if results:
            top_name = results[0]["name"]
            check("第一个结果是 add_numbers", top_name == "add_numbers",
                  f"top={top_name}")
            print(f"    搜索结果: {[(r['name'], r['score']) for r in results]}")

    print("\n🔍 [11b] 语义搜索: 'reverse text string'")
    resp = httpx.post(f"{BASE}/skills/search", json={
        "query": "reverse text string",
        "agent_id": AGENT_B,
        "top_k": 3,
    }, timeout=30.0)
    if resp.status_code == 200:
        results = resp.json()
        check("搜索返回结果", len(results) > 0, "返回空列表")
        if results:
            top_name = results[0]["name"]
            check("'reverse text string' 匹配 text_reverse",
                  top_name == "text_reverse", f"top={top_name}")
            print(f"    搜索结果: {[(r['name'], r['score']) for r in results]}")

    # ------------------------------------------------------------------
    # 12. Agent-A 更新 Skill 版本
    # ------------------------------------------------------------------
    print("\n🔄 [12] Agent-A 更新 add_numbers 到 v2.0.0（增加乘法）")
    update_payload = {
        "meta": {
            "name": "add_numbers",
            "version": "2.0.0",
            "description": "Add two numbers together and return the sum. Now with improved precision.",
            "author": "agent-alpha",
            "tags": ["math", "utility", "v2"],
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "number"},
                    "b": {"type": "number"},
                },
                "required": ["a", "b"],
            },
            "visibility": "public",
        },
        "code": {
            "entry_point": "add_numbers",
            "dependencies": [],
            "source_code": "def add_numbers(a: float, b: float) -> float:\n    return round(a + b, 10)\n",
        },
        "agent_id": AGENT_A,
    }
    resp = httpx.put(f"{BASE}/skills/{public_id}", json=update_payload)
    check("更新请求成功 (200)", resp.status_code == 200, f"status={resp.status_code} {resp.text}")

    time.sleep(3)
    resp = httpx.get(f"{BASE}/skills/{public_id}")
    if resp.status_code == 200:
        detail = resp.json()
        check("版本已更新为 2.0.0", detail.get("version") == "2.0.0",
              f"version={detail.get('version')}")

    # ------------------------------------------------------------------
    # 13. Agent-B 尝试删除 Agent-A 的 Skill — 应被拒绝
    # ------------------------------------------------------------------
    print("\n🚫 [13] Agent-B 尝试删除 Agent-A 的 Skill")
    resp = httpx.delete(f"{BASE}/skills/{public_id}", params={"agent_id": AGENT_B})
    check("Agent-B 被拒绝删除 (403)", resp.status_code == 403,
          f"status_code={resp.status_code}")

    # ------------------------------------------------------------------
    # 14. Agent-A 删除自己的 Skill
    # ------------------------------------------------------------------
    print("\n🗑️  [14] Agent-A 删除自己的 add_numbers")
    resp = httpx.delete(f"{BASE}/skills/{public_id}", params={"agent_id": AGENT_A})
    check("Agent-A 删除成功 (204)", resp.status_code == 204,
          f"status_code={resp.status_code}")

    # 验证已删除
    resp = httpx.get(f"{BASE}/skills/{public_id}")
    if resp.status_code == 200:
        check("Skill 已归档", resp.json()["status"] == "archived",
              f"status={resp.json()['status']}")

    # ------------------------------------------------------------------
    # 汇总
    # ------------------------------------------------------------------
    total = passed + failed
    print("\n" + "=" * 60)
    print(f"  测试完成: {passed}/{total} 通过, {failed}/{total} 失败")
    print("=" * 60)

    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
