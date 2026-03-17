# Skill Hub

A secure skill registry and execution gateway for LLM Agents. Agents can **register**, **discover**, **invoke**, and **manage** Python skills through a unified API, while the Hub enforces security validation, access control, and sandboxed execution.

## Features

### Skill Lifecycle Management
- **Register** — Agents submit skills (metadata + Python code), Hub runs security pipeline
- **Update** — Owner agents can update skill code/metadata, triggers re-validation
- **Version Management** — Query all versions of a skill by name
- **Delete** — Owner agents can archive their own skills

### Security Pipeline
- **Schema Validation** — Pydantic + JSON Schema verification of metadata, parameters, entry point
- **Static AST Scanning** — Detect dangerous imports (`os`, `subprocess`, `socket`...), `eval`/`exec`, dunder access
- **Sandbox Execution Testing** — Run in isolated Docker container (or subprocess fallback) with resource limits

### Agent Identity & Access Control
- **Agent Binding** — Every skill is bound to an `owner_agent_id`
- **Visibility** — Skills can be `public` (all agents) or `private` (owner only)
- **Permission Enforcement** — Read / invoke / update / delete permissions checked per request

### Skill Discovery
- **Keyword Search** — Filter by name, description, tag, status
- **Semantic Search** — Natural language query → Skill matching
  - OpenAI Embedding API (when available)
  - TF-IDF keyword similarity fallback (zero external deps, always works)

### Skill Invocation
- **Sandboxed Execution** — Approved skills run in isolated environments
- **Parameter Passing** — JSON parameters validated and passed to skill entry function
- **Audit Logging** — Every invocation recorded with agent_id, parameters, result, duration

## Architecture

```
 ┌─────────────┐         ┌──────────────────────────────────────────────┐
 │   Agent A   │────────▶│              Skill Hub (FastAPI)             │
 │  (owner)    │◀────────│                                              │
 └─────────────┘         │  ┌─────────────────────────────────────┐    │
                          │  │        Registry Pipeline             │    │
 ┌─────────────┐         │  │  1. Schema Validation (Pydantic)     │    │
 │   Agent B   │────────▶│  │  2. Static AST Scanning              │    │
 │  (consumer) │◀────────│  │  3. Sandbox Execution Test           │    │
 └─────────────┘         │  │  4. Embedding Generation (async)     │    │
                          │  └───────────────┬─────────────────────┘    │
                          │                  ▼                          │
                          │        approved / rejected                  │
                          │                                              │
                          │  ┌─────────────────────────────────────┐    │
                          │  │  Search: Embedding + TF-IDF Fallback │    │
                          │  └─────────────────────────────────────┘    │
                          │                                              │
                          │  ┌─────────────────────────────────────┐    │
                          │  │  Invoke: Sandbox → Result + Audit    │    │
                          │  └─────────────────────────────────────┘    │
                          │                                              │
                          │  ┌─────────────────────────────────────┐    │
                          │  │  Storage: SQLite (async) + Embedding │    │
                          │  └─────────────────────────────────────┘    │
                          └──────────────────────────────────────────────┘
```

## API Reference

### Skill CRUD

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| `POST` | `/api/v1/skills` | Register a new skill | `agent_id` in body |
| `GET` | `/api/v1/skills` | List skills (with visibility filtering) | `agent_id` query param |
| `GET` | `/api/v1/skills/{id}` | Get skill detail (full metadata) | `agent_id` query param |
| `PUT` | `/api/v1/skills/{id}` | Update skill (owner only, re-validates) | `agent_id` in body |
| `DELETE` | `/api/v1/skills/{id}` | Archive skill (owner only) | `agent_id` query param |
| `GET` | `/api/v1/skills/name/{name}/versions` | List all versions of a skill | `agent_id` query param |

### Search & Invoke

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/skills/search` | Semantic search (embedding or TF-IDF) |
| `POST` | `/api/v1/skills/{id}/invoke` | Execute an approved skill in sandbox |

## Quick Start

### Prerequisites

- Python 3.11+
- Docker (optional, for production-grade sandboxing)

### Installation

```bash
git clone https://github.com/your-username/skillhub.git
cd skillhub
python -m venv venv
source venv/bin/activate  # Linux/macOS
pip install -r requirements.txt
```

### Configuration

Create a `.env` file:

```env
# Required for LLM skills and embedding search (OpenAI-compatible API)
OPENAI_API_KEY=sk-xxx
OPENAI_BASE_URL=https://api.openai.com/v1

# Optional
EMBEDDING_MODEL=text-embedding-3-small
```

### Run

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

API docs: http://localhost:8000/docs

### Register a Skill

```bash
curl -X POST http://localhost:8000/api/v1/skills \
  -H "Content-Type: application/json" \
  -d '{
    "meta": {
      "name": "add_numbers",
      "version": "1.0.0",
      "description": "Add two numbers together and return the result.",
      "author": "alice",
      "tags": ["math", "utility"],
      "parameters": {
        "type": "object",
        "properties": {
          "a": {"type": "number"},
          "b": {"type": "number"}
        },
        "required": ["a", "b"]
      },
      "visibility": "public"
    },
    "code": {
      "source_code": "def add_numbers(a: float, b: float) -> float:\n    return a + b",
      "dependencies": [],
      "entry_point": "add_numbers"
    },
    "agent_id": "agent-001"
  }'
```

### Search for Skills

```bash
curl -X POST http://localhost:8000/api/v1/skills/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": "add two numbers",
    "agent_id": "agent-001",
    "top_k": 5
  }'
```

### Invoke a Skill

```bash
curl -X POST http://localhost:8000/api/v1/skills/{skill_id}/invoke \
  -H "Content-Type: application/json" \
  -d '{
    "parameters": {"a": 3, "b": 5},
    "agent_id": "agent-001"
  }'
```

## Security Pipeline

| Step | Method | What it catches |
|------|--------|----------------|
| **Schema Validation** | Pydantic + JSON Schema | Malformed metadata, invalid parameters, missing entry point |
| **Static Scanning** | Python AST analysis | `eval`, `exec`, `os.system`, dangerous imports, dunder access |
| **Sandbox Testing** | Docker / subprocess | Runtime file I/O, network calls, resource abuse, crashes |
| **Embedding** | OpenAI API (async) | Non-blocking, failure doesn't block approval |

## Project Structure

```
skillhub/
├── app/
│   ├── __init__.py
│   ├── main.py                # FastAPI entry point, .env loading, DB init
│   ├── config.py              # Configuration constants (allowed imports, timeouts)
│   ├── models.py              # Pydantic models (request/response schemas)
│   ├── database.py            # SQLAlchemy async DB layer (skills, invocation logs)
│   ├── routers/
│   │   ├── __init__.py
│   │   └── skills.py          # REST API routes (CRUD + search + invoke)
│   └── services/
│       ├── __init__.py
│       ├── registry.py        # Pipeline orchestrator (validate → scan → sandbox → embed)
│       ├── validator.py       # Step 1: Schema validation (semver, JSON Schema, entry point)
│       ├── scanner.py         # Step 2: Static AST security scanning
│       ├── sandbox.py         # Step 3: Sandbox execution (Docker / subprocess fallback)
│       └── embeddings.py      # Embedding service (OpenAI API + TF-IDF fallback)
├── tests/
│   ├── conftest.py            # Test fixtures (DB init)
│   ├── test_api.py            # API integration tests
│   ├── test_validator.py      # Schema validation unit tests
│   ├── test_scanner.py        # AST scanner unit tests
│   └── test_sandbox.py        # Sandbox execution unit tests
├── examples/
│   ├── register_skill.py      # Basic skill registration example
│   ├── invoke_skill.py        # Skill invocation example
│   ├── llm_skills.py          # LLM-based skill examples (OpenAI)
│   └── test_agent.py          # Full agent read/write test (29 checks)
├── docs/
│   └── design.md              # Design document
├── .env                       # Environment variables (API keys)
├── .gitignore
├── requirements.txt
├── LICENSE
└── README.md
```

## Configuration (Environment Variables)

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `sqlite+aiosqlite:///skillhub.db` | Database connection string |
| `SANDBOX_TIMEOUT` | `120` | Max seconds per sandbox execution |
| `SANDBOX_MEMORY_LIMIT` | `128m` | Docker memory limit |
| `SANDBOX_CPU_LIMIT` | `0.5` | Docker CPU cores limit |
| `SANDBOX_NETWORK_DISABLED` | `true` | Disable network in sandbox |
| `SANDBOX_BASE_IMAGE` | `python:3.11-slim` | Docker base image |
| `OPENAI_API_KEY` | — | API key for LLM skills and embedding |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible API base URL |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model name |

## Testing

```bash
# Unit tests (25 tests)
pytest tests/ -v

# Agent integration test (29 checks)
python examples/test_agent.py
```

## License

MIT
