import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Column, String, Text, Boolean, Integer, DateTime, ForeignKey, select, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import DATABASE_URL


engine = create_async_engine(DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class SkillRow(Base):
    __tablename__ = "skills"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    version = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    author = Column(String, default="anonymous")
    tags = Column(Text, default="[]")
    parameters = Column(Text, nullable=False)
    return_schema = Column(Text, nullable=True)
    source_code = Column(Text, nullable=False)
    dependencies = Column(Text, default="[]")
    entry_point = Column(String, nullable=False)
    visibility = Column(String, nullable=False, default="public")
    owner_agent_id = Column(String, nullable=False, default="system")
    status = Column(String, nullable=False, default="pending")
    rejection_reason = Column(Text, nullable=True)
    embedding = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class InvocationLogRow(Base):
    __tablename__ = "invocation_logs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    skill_id = Column(String, ForeignKey("skills.id"), nullable=False)
    agent_id = Column(String, nullable=True)
    parameters = Column(Text, nullable=True)
    result = Column(Text, nullable=True)
    success = Column(Boolean, nullable=False)
    error = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def create_skill(session: AsyncSession, **kwargs) -> SkillRow:
    row = SkillRow(
        id=str(uuid.uuid4()),
        name=kwargs["name"],
        version=kwargs["version"],
        description=kwargs["description"],
        author=kwargs.get("author", "anonymous"),
        tags=json.dumps(kwargs.get("tags", [])),
        parameters=json.dumps(kwargs["parameters"]),
        return_schema=json.dumps(kwargs.get("return_schema")) if kwargs.get("return_schema") else None,
        source_code=kwargs["source_code"],
        dependencies=json.dumps(kwargs.get("dependencies", [])),
        entry_point=kwargs["entry_point"],
        visibility=kwargs.get("visibility", "public"),
        owner_agent_id=kwargs["owner_agent_id"],
        status="pending",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def get_skill(session: AsyncSession, skill_id: str) -> Optional[SkillRow]:
    result = await session.execute(select(SkillRow).where(SkillRow.id == skill_id))
    return result.scalar_one_or_none()


async def list_skills(
    session: AsyncSession,
    status: Optional[str] = None,
    tag: Optional[str] = None,
    keyword: Optional[str] = None,
    agent_id: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[SkillRow], int]:
    query = select(SkillRow)
    count_query = select(func.count()).select_from(SkillRow)

    # 权限过滤: 只能看到公开的 + 自己的私有 Skill
    if agent_id:
        visibility_filter = (
            (SkillRow.visibility == "public") | (SkillRow.owner_agent_id == agent_id)
        )
    else:
        visibility_filter = (SkillRow.visibility == "public")
    query = query.where(visibility_filter)
    count_query = count_query.where(visibility_filter)

    if status:
        query = query.where(SkillRow.status == status)
        count_query = count_query.where(SkillRow.status == status)
    if tag:
        query = query.where(SkillRow.tags.contains(f'"{tag}"'))
        count_query = count_query.where(SkillRow.tags.contains(f'"{tag}"'))
    if keyword:
        query = query.where(
            (SkillRow.name.contains(keyword)) | (SkillRow.description.contains(keyword))
        )
        count_query = count_query.where(
            (SkillRow.name.contains(keyword)) | (SkillRow.description.contains(keyword))
        )

    total_result = await session.execute(count_query)
    total = total_result.scalar()

    query = query.order_by(SkillRow.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(query)
    rows = list(result.scalars().all())

    return rows, total


async def update_skill_status(
    session: AsyncSession, skill_id: str, status: str, rejection_reason: Optional[str] = None
):
    row = await get_skill(session, skill_id)
    if row:
        row.status = status
        row.rejection_reason = rejection_reason
        row.updated_at = datetime.now(timezone.utc)
        await session.commit()
    return row


async def delete_skill(session: AsyncSession, skill_id: str) -> bool:
    row = await get_skill(session, skill_id)
    if row:
        row.status = "archived"
        row.updated_at = datetime.now(timezone.utc)
        await session.commit()
        return True
    return False


async def update_skill(session: AsyncSession, skill_id: str, **kwargs) -> Optional[SkillRow]:
    """Update skill fields and reset status to pending for re-validation."""
    row = await get_skill(session, skill_id)
    if not row:
        return None
    for key, value in kwargs.items():
        if key in ("tags", "parameters", "return_schema", "dependencies"):
            setattr(row, key, json.dumps(value) if value is not None else None)
        else:
            setattr(row, key, value)
    row.status = "pending"
    row.rejection_reason = None
    row.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    return row


async def list_skill_versions(
    session: AsyncSession, name: str, agent_id: Optional[str] = None
) -> list[SkillRow]:
    """List all versions of a skill by name, respecting visibility."""
    query = select(SkillRow).where(SkillRow.name == name)
    if agent_id:
        query = query.where(
            (SkillRow.visibility == "public") | (SkillRow.owner_agent_id == agent_id)
        )
    else:
        query = query.where(SkillRow.visibility == "public")
    query = query.order_by(SkillRow.created_at.desc())
    result = await session.execute(query)
    return list(result.scalars().all())


async def update_skill_embedding(session: AsyncSession, skill_id: str, embedding: list[float]):
    """Store embedding vector for a skill."""
    row = await get_skill(session, skill_id)
    if row:
        row.embedding = json.dumps(embedding)
        await session.commit()


async def get_skills_with_embeddings(
    session: AsyncSession, agent_id: Optional[str] = None
) -> list[SkillRow]:
    """Get all approved skills that have embeddings, respecting visibility."""
    query = select(SkillRow).where(
        SkillRow.status == "approved",
        SkillRow.embedding.isnot(None),
    )
    if agent_id:
        query = query.where(
            (SkillRow.visibility == "public") | (SkillRow.owner_agent_id == agent_id)
        )
    else:
        query = query.where(SkillRow.visibility == "public")
    result = await session.execute(query)
    return list(result.scalars().all())


async def create_invocation_log(session: AsyncSession, **kwargs) -> InvocationLogRow:
    row = InvocationLogRow(
        id=str(uuid.uuid4()),
        skill_id=kwargs["skill_id"],
        agent_id=kwargs.get("agent_id"),
        parameters=json.dumps(kwargs.get("parameters")),
        result=json.dumps(kwargs.get("result")),
        success=kwargs["success"],
        error=kwargs.get("error"),
        duration_ms=kwargs["duration_ms"],
    )
    session.add(row)
    await session.commit()
    return row
