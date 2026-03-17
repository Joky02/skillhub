"""示例：注册一个 Skill 到 Skill Hub。"""

import httpx

BASE_URL = "http://localhost:8000"


def register_add_numbers():
    payload = {
        "meta": {
            "name": "add_numbers",
            "version": "1.0.0",
            "description": "Add two numbers together and return the sum.",
            "author": "alice",
            "tags": ["math", "utility"],
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "number", "description": "First number"},
                    "b": {"type": "number", "description": "Second number"},
                },
                "required": ["a", "b"],
            },
            "return_schema": {"type": "number"},
        },
        "code": {
            "source_code": "def add_numbers(a: float, b: float) -> float:\n    return a + b\n",
            "dependencies": [],
            "entry_point": "add_numbers",
        },
    }

    resp = httpx.post(f"{BASE_URL}/api/v1/skills", json=payload)
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.json()}")
    return resp.json()


def register_text_reverse():
    payload = {
        "meta": {
            "name": "text_reverse",
            "version": "1.0.0",
            "description": "Reverse a given text string and return the result.",
            "author": "bob",
            "tags": ["text", "utility"],
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text to reverse"},
                },
                "required": ["text"],
            },
            "return_schema": {"type": "string"},
        },
        "code": {
            "source_code": "def text_reverse(text: str) -> str:\n    return text[::-1]\n",
            "dependencies": [],
            "entry_point": "text_reverse",
        },
    }

    resp = httpx.post(f"{BASE_URL}/api/v1/skills", json=payload)
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.json()}")
    return resp.json()


if __name__ == "__main__":
    print("=== Registering add_numbers ===")
    register_add_numbers()
    print()
    print("=== Registering text_reverse ===")
    register_text_reverse()
