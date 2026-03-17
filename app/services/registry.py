"""注册编排 — 调度管控流水线（Schema 校验 → 静态扫描 → 沙箱检测 → Embedding 生成）。"""

import asyncio
import json
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app import database as db
from app.models import SkillRegisterRequest, PipelineResult
from app.services.validator import validate_skill
from app.services.scanner import scan_skill
from app.services.sandbox import sandbox_test
from app.services.embeddings import get_embedding, build_skill_text

logger = logging.getLogger(__name__)


async def run_pipeline(session: AsyncSession, skill_id: str, request: SkillRegisterRequest) -> PipelineResult:
    """依次执行三步管控流水线，任一步失败即终止并标记 rejected。"""

    # Step 1: Schema 校验
    await db.update_skill_status(session, skill_id, "validating")
    result = validate_skill(request)
    if not result.passed:
        reason = "; ".join(f"[{i.field}] {i.message}" for i in result.issues)
        await db.update_skill_status(session, skill_id, "rejected", rejection_reason=reason)
        logger.warning("Skill %s rejected at validation: %s", skill_id, reason)
        return result

    # Step 2: 静态安全扫描
    await db.update_skill_status(session, skill_id, "scanning")
    result = scan_skill(request.code.source_code)
    if not result.passed:
        reason = "; ".join(f"[{i.field}] {i.message}" for i in result.issues)
        await db.update_skill_status(session, skill_id, "rejected", rejection_reason=reason)
        logger.warning("Skill %s rejected at scanning: %s", skill_id, reason)
        return result

    # Step 3: 沙箱执行检测
    await db.update_skill_status(session, skill_id, "sandbox_testing")
    result = await sandbox_test(
        source_code=request.code.source_code,
        entry_point=request.code.entry_point,
    )
    if not result.passed:
        reason = "; ".join(f"[{i.field}] {i.message}" for i in result.issues)
        await db.update_skill_status(session, skill_id, "rejected", rejection_reason=reason)
        logger.warning("Skill %s rejected at sandbox testing: %s", skill_id, reason)
        return result

    # 全部通过
    await db.update_skill_status(session, skill_id, "approved")
    logger.info("Skill %s approved.", skill_id)

    # Step 4: 生成语义 Embedding（独立后台任务，不阻塞审批流程和数据库）
    asyncio.create_task(_generate_embedding_background(
        skill_id, request.meta.name, request.meta.description, request.meta.tags,
    ))

    return PipelineResult(passed=True, step="approved", issues=[])


async def _generate_embedding_background(
    skill_id: str, name: str, description: str, tags: list[str],
):
    """在独立任务中生成 embedding，使用独立 session 避免锁竞争。"""
    from app.database import async_session as get_session
    try:
        text = build_skill_text(name=name, description=description, tags=tags)
        loop = asyncio.get_event_loop()
        embedding = await loop.run_in_executor(None, get_embedding, text)
        if embedding:
            async with get_session() as session:
                await db.update_skill_embedding(session, skill_id, embedding)
            logger.info("Embedding generated for skill %s.", skill_id)
        else:
            logger.warning("Failed to generate embedding for skill %s.", skill_id)
    except Exception:
        logger.exception("Embedding generation error for skill %s", skill_id)
