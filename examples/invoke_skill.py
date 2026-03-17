"""示例：调用 Skill Hub 中已审批通过的 Skill。"""

import time

import httpx

BASE_URL = "http://localhost:8000"


def list_approved_skills():
    resp = httpx.get(f"{BASE_URL}/api/v1/skills", params={"status": "approved"})
    data = resp.json()
    print(f"Found {data['total']} approved skill(s):")
    for item in data["items"]:
        print(f"  - {item['name']} v{item['version']} (id={item['id']})")
    return data["items"]


def invoke_skill(skill_id: str, parameters: dict, agent_id: str = "demo-agent"):
    resp = httpx.post(
        f"{BASE_URL}/api/v1/skills/{skill_id}/invoke",
        json={"parameters": parameters, "agent_id": agent_id},
    )
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.json()}")
    return resp.json()


if __name__ == "__main__":
    print("=== Listing approved skills ===")
    skills = list_approved_skills()

    if not skills:
        print("\nNo approved skills found. Register skills first and wait for approval.")
        print("Run: python examples/register_skill.py")
        print("Then wait a few seconds for the validation pipeline to complete.")
    else:
        skill = skills[0]
        print(f"\n=== Invoking skill: {skill['name']} ===")
        invoke_skill(skill["id"], {"a": 10, "b": 32})
