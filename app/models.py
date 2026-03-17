from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class SkillStatus(str, Enum):
    PENDING = "pending"
    VALIDATING = "validating"
    SCANNING = "scanning"
    SANDBOX_TESTING = "sandbox_testing"
    APPROVED = "approved"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class Visibility(str, Enum):
    PUBLIC = "public"
    PRIVATE = "private"


class SkillMeta(BaseModel):
    name: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-z0-9_]+$")
    version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    description: str = Field(..., min_length=10, max_length=500)
    author: str = Field(default="anonymous", max_length=64)
    tags: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(..., description="JSON Schema for input parameters")
    return_schema: Optional[dict[str, Any]] = Field(default=None, description="JSON Schema for return value")
    visibility: Visibility = Field(default=Visibility.PUBLIC, description="public or private")


class SkillCode(BaseModel):
    source_code: str = Field(..., min_length=1)
    dependencies: list[str] = Field(default_factory=list)
    entry_point: str = Field(..., min_length=1)


class SkillRegisterRequest(BaseModel):
    meta: SkillMeta
    code: SkillCode
    agent_id: str = Field(..., min_length=1, max_length=128, description="ID of the agent registering this skill")


class SkillUpdateRequest(BaseModel):
    """更新 Skill 的请求（只能更新元数据和代码，name 不可变）。"""
    meta: Optional[SkillMeta] = None
    code: Optional[SkillCode] = None
    agent_id: str = Field(..., min_length=1, max_length=128)


class SkillRegisterResponse(BaseModel):
    id: str
    status: SkillStatus
    message: str


class SkillDetail(BaseModel):
    id: str
    name: str
    version: str
    description: str
    author: str
    tags: list[str]
    parameters: dict[str, Any]
    return_schema: Optional[dict[str, Any]]
    entry_point: str
    dependencies: list[str]
    visibility: Visibility
    owner_agent_id: str
    status: SkillStatus
    rejection_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class SkillListItem(BaseModel):
    id: str
    name: str
    version: str
    description: str
    tags: list[str]
    status: SkillStatus
    visibility: Visibility
    owner_agent_id: str
    author: str
    entry_point: str


class SkillListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[SkillListItem]


class SkillVersionItem(BaseModel):
    id: str
    version: str
    status: SkillStatus
    created_at: datetime


class SkillSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500, description="Natural language query")
    agent_id: Optional[str] = Field(default=None, description="Agent ID for visibility filtering")
    top_k: int = Field(default=5, ge=1, le=20, description="Number of results to return")


class SkillSearchResult(BaseModel):
    id: str
    name: str
    version: str
    description: str
    tags: list[str]
    score: float
    entry_point: str
    parameters: dict[str, Any]


class InvokeRequest(BaseModel):
    parameters: dict[str, Any] = Field(default_factory=dict)
    agent_id: str = Field(..., min_length=1, description="ID of the agent invoking this skill")


class InvokeResponse(BaseModel):
    success: bool
    result: Optional[Any] = None
    error: Optional[str] = None
    execution_time_ms: int


class ValidationIssue(BaseModel):
    field: str
    message: str


class PipelineResult(BaseModel):
    passed: bool
    step: str
    issues: list[ValidationIssue] = Field(default_factory=list)
