# Skill Hub 设计文档

## 1. 概述

### 1.1 背景

在 LLM Agent 生态中，Agent 需要调用各种外部工具（Skill）来完成任务，例如搜索、代码执行、数据查询等。当 Skill 来源多样、数量增长时，需要一个**集中管理平台**来解决以下问题：

- **Skill 发现**：Agent 如何知道有哪些可用的 Skill？
- **Skill 质量**：如何保证注册的 Skill 格式合法、功能正常？
- **Skill 安全**：如何防止恶意 Skill 投毒（窃取数据、破坏系统、植入后门）？

### 1.2 定位

Skill Hub = **Skill 注册中心** + **安全网关**

- 对 Skill Provider：提供标准化的注册入口，确保 Skill 符合规范
- 对 Agent Consumer：提供发现、查询、调用 Skill 的统一 API
- 对平台自身：通过多层管控流水线，拦截不合规或恶意的 Skill

### 1.3 核心角色

| 角色 | 说明 |
|------|------|
| **Skill Provider** | 开发并注册 Skill 的开发者或系统 |
| **Agent Consumer** | 发现并调用 Skill 的 LLM Agent |
| **Skill Hub** | 中心管控层，负责注册、校验、存储、调度执行 |

---

## 2. Skill 数据模型

### 2.1 SkillMeta（元数据）

```json
{
  "name": "web_search",
  "version": "1.0.0",
  "description": "Search the web using a query string and return top results.",
  "author": "provider_alice",
  "tags": ["search", "web", "retrieval"],
  "parameters": {
    "type": "object",
    "properties": {
      "query": {
        "type": "string",
        "description": "The search query"
      },
      "max_results": {
        "type": "integer",
        "description": "Maximum number of results to return",
        "default": 5
      }
    },
    "required": ["query"]
  },
  "return_schema": {
    "type": "array",
    "items": {
      "type": "object",
      "properties": {
        "title": {"type": "string"},
        "url": {"type": "string"},
        "snippet": {"type": "string"}
      }
    }
  }
}
```

### 2.2 SkillCode（代码载体）

```json
{
  "source_code": "def web_search(query: str, max_results: int = 5) -> list:\n    ...",
  "dependencies": ["requests>=2.28.0"],
  "entry_point": "web_search"
}
```

### 2.3 SkillStatus（生命周期状态）

```
pending → validating → scanning → sandbox_testing → approved / rejected
```

| 状态 | 说明 |
|------|------|
| `pending` | 已提交，等待处理 |
| `validating` | Schema 校验中 |
| `scanning` | 静态安全扫描中 |
| `sandbox_testing` | 沙箱执行检测中 |
| `approved` | 通过所有检查，可被 Agent 调用 |
| `rejected` | 未通过检查，附带拒绝原因 |

### 2.4 完整 Skill 实体

```python
class Skill:
    id: str              # UUID
    meta: SkillMeta
    code: SkillCode
    status: SkillStatus
    rejection_reason: Optional[str]
    created_at: datetime
    updated_at: datetime
```

---

## 3. API 设计

基于 REST 风格，FastAPI 实现。

### 3.1 注册 Skill

```
POST /api/v1/skills
```

**Request Body:**

```json
{
  "meta": { "name": "...", "version": "...", ... },
  "code": { "source_code": "...", "dependencies": [...], "entry_point": "..." }
}
```

**Response:**

```json
{
  "id": "skill-uuid",
  "status": "pending",
  "message": "Skill submitted, validation pipeline started."
}
```

注册后异步触发管控流水线。

### 3.2 查询 Skill 列表

```
GET /api/v1/skills?status=approved&tag=search&keyword=web&page=1&page_size=20
```

**Response:**

```json
{
  "total": 42,
  "page": 1,
  "items": [
    {
      "id": "skill-uuid",
      "name": "web_search",
      "version": "1.0.0",
      "description": "...",
      "tags": ["search", "web"],
      "status": "approved"
    }
  ]
}
```

### 3.3 获取 Skill 详情

```
GET /api/v1/skills/{skill_id}
```

返回完整的 SkillMeta + SkillStatus（不暴露 source_code，除非有权限）。

### 3.4 调用 Skill

```
POST /api/v1/skills/{skill_id}/invoke
```

**Request Body:**

```json
{
  "parameters": {
    "query": "latest AI news",
    "max_results": 3
  },
  "agent_id": "agent-001"
}
```

**Response:**

```json
{
  "success": true,
  "result": [...],
  "execution_time_ms": 230
}
```

Hub 在沙箱中执行 Skill 并返回结果。

### 3.5 删除/下架 Skill

```
DELETE /api/v1/skills/{skill_id}
```

软删除，标记为 `archived`。

---

## 4. 管控流水线

注册 Skill 时自动触发，三步串行执行，任一步失败则标记为 `rejected`。

```
┌─────────┐     ┌──────────────┐     ┌──────────────┐     ┌──────────┐
│ 提交注册 │ ──→ │ Step1: Schema│ ──→ │ Step2: 静态  │ ──→ │ Step3:   │ ──→ approved
│         │     │ 校验         │     │ 安全扫描     │     │ 沙箱检测  │
└─────────┘     └──────────────┘     └──────────────┘     └──────────┘
                     │ fail               │ fail               │ fail
                     ↓                    ↓                    ↓
                  rejected             rejected             rejected
```

### 4.1 Step 1: Schema 校验

**目标**：确保 Skill 格式合法。

**检查项：**

| 检查项 | 规则 |
|--------|------|
| `name` | 非空，仅允许 `[a-z0-9_]`，长度 3~64 |
| `version` | 符合 semver 格式（如 `1.0.0`） |
| `description` | 非空，长度 10~500 |
| `parameters` | 合法的 JSON Schema |
| `entry_point` | 必须是 `source_code` 中定义的函数名 |
| `source_code` | 非空，能被 Python 解析为合法 AST |
| `dependencies` | 每项符合 PEP 508 格式 |

### 4.2 Step 2: 静态安全扫描

**目标**：通过 AST 分析检测潜在危险行为，快速拦截明显恶意代码。

**检测规则：**

#### 4.2.1 危险函数调用黑名单

```python
DANGEROUS_CALLS = {
    "eval", "exec", "compile",
    "os.system", "os.popen", "os.exec*",
    "subprocess.run", "subprocess.call", "subprocess.Popen",
    "importlib.import_module", "__import__",
}
```

#### 4.2.2 危险模块导入黑名单

```python
DANGEROUS_IMPORTS = {
    "os", "sys", "subprocess", "shutil",
    "socket", "ctypes", "pickle",
    "importlib", "code", "codeop",
}
```

#### 4.2.3 危险属性访问

```python
DANGEROUS_ATTRS = {
    "__subclasses__", "__globals__", "__builtins__",
    "__code__", "__import__",
}
```

#### 4.2.4 Import 白名单机制

只允许导入预批准的安全模块列表：

```python
ALLOWED_IMPORTS = {
    "json", "re", "math", "datetime", "collections",
    "typing", "dataclasses", "enum", "functools",
    "itertools", "string", "textwrap", "hashlib",
    "urllib.parse", "html", "base64",
    "requests",  # HTTP 请求（仅限 GET）
}
```

#### 4.2.5 AST 遍历实现

```python
import ast

class SecurityVisitor(ast.NodeVisitor):
    """遍历 AST 节点，检测违规行为"""

    def visit_Import(self, node): ...
    def visit_ImportFrom(self, node): ...
    def visit_Call(self, node): ...
    def visit_Attribute(self, node): ...
```

### 4.3 Step 3: 沙箱执行检测

**目标**：在隔离环境中实际运行 Skill，监控其运行时行为。

#### 4.3.1 沙箱方案

| 方案 | 隔离度 | 实现复杂度 | 选用 |
|------|--------|-----------|------|
| RestrictedPython | 中 | 低 | 轻量场景 ✓ |
| Docker 容器 | 高 | 中 | 生产环境 ✓ |
| gVisor / Firecracker | 极高 | 高 | 远期 |

**默认采用 Docker 容器方案**，RestrictedPython 作为降级备选。

#### 4.3.2 沙箱限制

```yaml
sandbox:
  timeout: 10s            # 单次执行超时
  memory_limit: 128MB     # 内存上限
  cpu_limit: 0.5          # CPU 核数上限
  network: restricted     # 仅允许白名单域名
  filesystem: readonly    # 只读文件系统
  allowed_domains:        # 网络白名单
    - "api.example.com"
```

#### 4.3.3 检测流程

1. 构建临时 Docker 镜像（基于预置的安全基础镜像）
2. 注入 Skill 代码 + 测试用例参数
3. 启动容器，设置资源限制
4. 监控：系统调用、网络连接、文件操作
5. 采集执行结果 + 行为日志
6. 判定：是否有越权行为、是否正常返回

---

## 5. 运行时执行架构

Agent 调用 Skill 时，Hub 不直接 `exec`，而是在受控环境中执行：

```
Agent ──→ Hub API ──→ 执行调度器 ──→ 沙箱容器
                                        ↓
                                    执行 Skill 函数
                                        ↓
                                    返回结果 / 错误
```

**安全保障：**

- 每次调用在独立容器中执行（或复用带资源隔离的容器池）
- 超时强制 kill
- 结果序列化校验后返回
- 完整调用日志记录（agent_id, skill_id, params, result, duration）

---

## 6. 存储设计

### 6.1 数据库（SQLite / PostgreSQL）

```sql
CREATE TABLE skills (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    version     TEXT NOT NULL,
    description TEXT NOT NULL,
    author      TEXT,
    tags        TEXT,  -- JSON array
    parameters  TEXT,  -- JSON Schema
    return_schema TEXT, -- JSON Schema
    source_code TEXT NOT NULL,
    dependencies TEXT, -- JSON array
    entry_point TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',
    rejection_reason TEXT,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(name, version)
);

CREATE TABLE invocation_logs (
    id          TEXT PRIMARY KEY,
    skill_id    TEXT NOT NULL,
    agent_id    TEXT,
    parameters  TEXT,  -- JSON
    result      TEXT,  -- JSON
    success     BOOLEAN,
    error       TEXT,
    duration_ms INTEGER,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (skill_id) REFERENCES skills(id)
);
```

### 6.2 初始选型

- **开发/测试**：SQLite（零配置）
- **生产**：PostgreSQL（通过环境变量切换）

---

## 7. 项目结构

```
skillhub/
├── docs/
│   └── design.md              # 本文档
├── app/
│   ├── __init__.py
│   ├── main.py                # FastAPI 应用入口
│   ├── config.py              # 配置管理
│   ├── models.py              # Pydantic 数据模型
│   ├── database.py            # 数据库连接与初始化
│   ├── routers/
│   │   ├── __init__.py
│   │   └── skills.py          # Skill CRUD + invoke 路由
│   └── services/
│       ├── __init__.py
│       ├── registry.py        # 注册编排（调度流水线）
│       ├── validator.py       # Step1: Schema 校验
│       ├── scanner.py         # Step2: 静态安全扫描
│       └── sandbox.py         # Step3: 沙箱执行检测
├── tests/
│   ├── __init__.py
│   ├── test_validator.py
│   ├── test_scanner.py
│   ├── test_sandbox.py
│   └── test_api.py
├── examples/
│   ├── register_skill.py      # 注册 Skill 示例
│   └── invoke_skill.py        # 调用 Skill 示例
├── .gitignore
├── LICENSE
├── README.md
└── requirements.txt
```

---

## 8. 技术选型

| 组件 | 选型 | 说明 |
|------|------|------|
| Web 框架 | FastAPI | 异步、自动文档、类型安全 |
| 数据校验 | Pydantic v2 | 模型定义与 JSON Schema 校验 |
| 数据库 ORM | SQLAlchemy 2.0 + aiosqlite | 异步 ORM |
| 静态分析 | Python ast 标准库 | AST 遍历，零依赖 |
| 沙箱 | Docker SDK (docker-py) | 容器级隔离 |
| 测试 | pytest + httpx | 异步测试 |

---

## 9. 安全设计总结

```
         注册时                              运行时
┌──────────────────────┐          ┌──────────────────────┐
│ 1. Schema 校验       │          │ 1. 容器隔离执行       │
│ 2. AST 静态扫描      │          │ 2. 资源配额限制       │
│ 3. 沙箱试运行        │          │ 3. 网络白名单         │
│ 4. 审批状态流转      │          │ 4. 超时强制终止       │
│                      │          │ 5. 调用日志审计       │
└──────────────────────┘          └──────────────────────┘
```

---

## 10. 后续扩展（远期）

- **权限控制**：基于 RBAC，不同 Agent 可访问不同 Skill 集合
- **版本管理**：同一 Skill 多版本共存，支持灰度和回滚
- **Skill Marketplace**：评分、评论、使用统计
- **分布式执行**：Skill 执行节点池，水平扩展
- **Webhook 通知**：Skill 审批结果回调通知 Provider
