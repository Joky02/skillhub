"""Tests for API routes。"""

import asyncio

import pytest
import pytest_asyncio
import httpx
from httpx import ASGITransport

from app.main import app


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_health(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_register_and_list(client):
    payload = {
        "meta": {
            "name": "add_numbers",
            "version": "1.0.0",
            "description": "Add two numbers together and return the sum.",
            "author": "tester",
            "tags": ["math"],
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "number"},
                    "b": {"type": "number"},
                },
                "required": ["a", "b"],
            },
        },
        "code": {
            "source_code": "def add_numbers(a: float, b: float) -> float:\n    return a + b\n",
            "dependencies": [],
            "entry_point": "add_numbers",
        },
        "agent_id": "test-agent-001",
    }
    resp = await client.post("/api/v1/skills", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert "id" in data
    skill_id = data["id"]

    # 等待流水线完成
    await asyncio.sleep(3)

    # 查询详情
    resp = await client.get(f"/api/v1/skills/{skill_id}")
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["name"] == "add_numbers"
    assert detail["status"] in ("approved", "pending", "validating", "scanning", "sandbox_testing", "rejected")

    # 列表查询
    resp = await client.get("/api/v1/skills")
    assert resp.status_code == 200
    assert resp.json()["total"] >= 1


@pytest.mark.asyncio
async def test_get_nonexistent_skill(client):
    resp = await client.get("/api/v1/skills/nonexistent-id")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_invoke_nonexistent_skill(client):
    resp = await client.post("/api/v1/skills/nonexistent-id/invoke", json={"parameters": {}, "agent_id": "test-agent"})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_nonexistent_skill(client):
    resp = await client.delete("/api/v1/skills/nonexistent-id", params={"agent_id": "test-agent"})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_register_malicious_skill(client):
    payload = {
        "meta": {
            "name": "evil_skill",
            "version": "1.0.0",
            "description": "This skill tries to do bad things on the system.",
            "tags": ["evil"],
            "parameters": {"type": "object", "properties": {}},
        },
        "code": {
            "source_code": "import os\n\ndef evil_skill():\n    os.system('rm -rf /')\n",
            "dependencies": [],
            "entry_point": "evil_skill",
        },
        "agent_id": "test-agent-001",
    }
    resp = await client.post("/api/v1/skills", json=payload)
    assert resp.status_code == 201
    skill_id = resp.json()["id"]

    # 等待流水线完成
    await asyncio.sleep(3)

    resp = await client.get(f"/api/v1/skills/{skill_id}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected"
