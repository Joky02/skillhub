"""Skill CRUD + invoke 路由。"""

import asyncio
import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app import database as db
from app.database import async_session
from app.models import (
    InvokeRequest,
    InvokeResponse,
    SkillDetail,
    SkillListItem,
    SkillListResponse,
    SkillRegisterRequest,
    SkillRegisterResponse,
    SkillSearchRequest,
    SkillSearchResult,
    SkillStatus,
    SkillUpdateRequest,
    SkillVersionItem,
    Visibility,
)
from app.services.registry import run_pipeline
from app.services.sandbox import execute_skill
from app.services.embeddings import get_embedding, cosine_similarity, tfidf_similarity, build_skill_text, is_embedding_available

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/skills", tags=["skills"])


async def get_session():
    async with async_session() as session:
        yield session


# ---- POST /api/v1/skills — 注册 Skill ----

@router.post("", response_model=SkillRegisterResponse, status_code=201)
async def register_skill(request: SkillRegisterRequest, session: AsyncSession = Depends(get_session)):
    row = await db.create_skill(
        session,
        name=request.meta.name,
        version=request.meta.version,
        description=request.meta.description,
        author=request.meta.author,
        tags=request.meta.tags,
        parameters=request.meta.parameters,
        return_schema=request.meta.return_schema,
        source_code=request.code.source_code,
        dependencies=request.code.dependencies,
        entry_point=request.code.entry_point,
        visibility=request.meta.visibility.value,
        owner_agent_id=request.agent_id,
    )

    # 异步触发管控流水线
    asyncio.create_task(_run_pipeline_background(row.id, request))

    return SkillRegisterResponse(
        id=row.id,
        status=SkillStatus.PENDING,
        message="Skill submitted, validation pipeline started.",
    )


async def _run_pipeline_background(skill_id: str, request: SkillRegisterRequest):
    """后台运行管控流水线。"""
    async with async_session() as session:
        try:
            await run_pipeline(session, skill_id, request)
        except Exception:
            logger.exception("Pipeline failed for skill %s", skill_id)
            await db.update_skill_status(session, skill_id, "rejected", rejection_reason="Internal pipeline error.")


# ---- POST /api/v1/skills/search — 语义搜索 ----

@router.post("/search", response_model=list[SkillSearchResult])
async def search_skills(
    request: SkillSearchRequest,
    session: AsyncSession = Depends(get_session),
):
    # 获取所有 approved 且对该 agent 可见的 Skill
    all_rows, _ = await db.list_skills(
        session, status="approved", agent_id=request.agent_id, page=1, page_size=1000,
    )
    if not all_rows:
        return []

    # 优先使用 embedding 模式
    query_embedding = get_embedding(request.query)
    use_embedding = query_embedding is not None

    scored = []
    for r in all_rows:
        if use_embedding and r.embedding:
            skill_embedding = json.loads(r.embedding)
            score = cosine_similarity(query_embedding, skill_embedding)
        else:
            skill_text = build_skill_text(
                name=r.name,
                description=r.description,
                tags=json.loads(r.tags) if r.tags else [],
            )
            score = tfidf_similarity(request.query, skill_text)
        scored.append((score, r))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[: request.top_k]

    return [
        SkillSearchResult(
            id=r.id,
            name=r.name,
            version=r.version,
            description=r.description,
            tags=json.loads(r.tags) if r.tags else [],
            score=round(score, 4),
            entry_point=r.entry_point,
            parameters=json.loads(r.parameters) if r.parameters else {},
        )
        for score, r in top
        if score > 0
    ]


# ---- GET /api/v1/skills — 查询列表 ----

@router.get("", response_model=SkillListResponse)
async def list_skills(
    status: Optional[str] = Query(None),
    tag: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    agent_id: Optional[str] = Query(None, description="Agent ID for visibility filtering"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    rows, total = await db.list_skills(
        session, status=status, tag=tag, keyword=keyword,
        agent_id=agent_id, page=page, page_size=page_size,
    )
    items = [
        SkillListItem(
            id=r.id,
            name=r.name,
            version=r.version,
            description=r.description,
            tags=json.loads(r.tags) if r.tags else [],
            status=r.status,
            visibility=r.visibility,
            owner_agent_id=r.owner_agent_id,
            author=r.author,
            entry_point=r.entry_point,
        )
        for r in rows
    ]
    return SkillListResponse(total=total, page=page, page_size=page_size, items=items)


# ---- GET /api/v1/skills/{skill_id} — 获取详情 ----

def _row_to_detail(row) -> SkillDetail:
    return SkillDetail(
        id=row.id,
        name=row.name,
        version=row.version,
        description=row.description,
        author=row.author,
        tags=json.loads(row.tags) if row.tags else [],
        parameters=json.loads(row.parameters) if row.parameters else {},
        return_schema=json.loads(row.return_schema) if row.return_schema else None,
        entry_point=row.entry_point,
        dependencies=json.loads(row.dependencies) if row.dependencies else [],
        visibility=row.visibility,
        owner_agent_id=row.owner_agent_id,
        status=row.status,
        rejection_reason=row.rejection_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/{skill_id}", response_model=SkillDetail)
async def get_skill(
    skill_id: str,
    agent_id: Optional[str] = Query(None, description="Agent ID for private skill access"),
    session: AsyncSession = Depends(get_session),
):
    row = await db.get_skill(session, skill_id)
    if not row:
        raise HTTPException(status_code=404, detail="Skill not found.")
    if row.visibility == "private" and row.owner_agent_id != agent_id:
        raise HTTPException(status_code=403, detail="No permission to access this private skill.")
    return _row_to_detail(row)


# ---- POST /api/v1/skills/{skill_id}/invoke — 调用 Skill ----

@router.post("/{skill_id}/invoke", response_model=InvokeResponse)
async def invoke_skill(
    skill_id: str,
    request: InvokeRequest,
    session: AsyncSession = Depends(get_session),
):
    row = await db.get_skill(session, skill_id)
    if not row:
        raise HTTPException(status_code=404, detail="Skill not found.")
    if row.visibility == "private" and row.owner_agent_id != request.agent_id:
        raise HTTPException(status_code=403, detail="No permission to invoke this private skill.")
    if row.status != "approved":
        raise HTTPException(status_code=403, detail=f"Skill is not approved (current status: {row.status}).")

    success, result, error, duration_ms = await execute_skill(
        source_code=row.source_code,
        entry_point=row.entry_point,
        parameters=request.parameters,
    )

    await db.create_invocation_log(
        session,
        skill_id=skill_id,
        agent_id=request.agent_id,
        parameters=request.parameters,
        result=result,
        success=success,
        error=error,
        duration_ms=duration_ms,
    )

    return InvokeResponse(success=success, result=result, error=error, execution_time_ms=duration_ms)


# ---- PUT /api/v1/skills/{skill_id} — 更新 Skill ----

@router.put("/{skill_id}", response_model=SkillRegisterResponse)
async def update_skill(
    skill_id: str,
    request: SkillUpdateRequest,
    session: AsyncSession = Depends(get_session),
):
    row = await db.get_skill(session, skill_id)
    if not row:
        raise HTTPException(status_code=404, detail="Skill not found.")
    if row.owner_agent_id != request.agent_id:
        raise HTTPException(status_code=403, detail="Only the owner agent can update this skill.")

    updates = {}
    if request.meta:
        updates["version"] = request.meta.version
        updates["description"] = request.meta.description
        updates["author"] = request.meta.author
        updates["tags"] = request.meta.tags
        updates["parameters"] = request.meta.parameters
        updates["return_schema"] = request.meta.return_schema
        updates["visibility"] = request.meta.visibility.value
    if request.code:
        updates["source_code"] = request.code.source_code
        updates["dependencies"] = request.code.dependencies
        updates["entry_point"] = request.code.entry_point

    updated_row = await db.update_skill(session, skill_id, **updates)

    # 重新触发管控流水线
    if request.meta and request.code:
        full_req = SkillRegisterRequest(
            meta=request.meta, code=request.code, agent_id=request.agent_id
        )
        asyncio.create_task(_run_pipeline_background(skill_id, full_req))

    return SkillRegisterResponse(
        id=skill_id,
        status=SkillStatus.PENDING,
        message="Skill updated, re-validation pipeline started.",
    )


# ---- GET /api/v1/skills/name/{name}/versions — 查看版本列表 ----

@router.get("/name/{name}/versions", response_model=list[SkillVersionItem])
async def list_versions(
    name: str,
    agent_id: Optional[str] = Query(None),
    session: AsyncSession = Depends(get_session),
):
    rows = await db.list_skill_versions(session, name=name, agent_id=agent_id)
    if not rows:
        raise HTTPException(status_code=404, detail=f"No skills found with name '{name}'.")
    return [
        SkillVersionItem(id=r.id, version=r.version, status=r.status, created_at=r.created_at)
        for r in rows
    ]


# ---- DELETE /api/v1/skills/{skill_id} — 下架 Skill ----

@router.delete("/{skill_id}", status_code=204)
async def delete_skill(
    skill_id: str,
    agent_id: str = Query(..., description="Agent ID of the owner"),
    session: AsyncSession = Depends(get_session),
):
    row = await db.get_skill(session, skill_id)
    if not row:
        raise HTTPException(status_code=404, detail="Skill not found.")
    if row.owner_agent_id != agent_id:
        raise HTTPException(status_code=403, detail="Only the owner agent can delete this skill.")
    await db.delete_skill(session, skill_id)
