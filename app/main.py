"""Skill Hub — FastAPI 应用入口。"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from app.database import init_db
from app.routers.skills import router as skills_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="Skill Hub",
    description="A secure skill registry and gateway for LLM Agents. "
                "Supports skill registration, discovery, invocation with "
                "schema validation, static security scanning, and sandbox testing.",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(skills_router)


@app.get("/health")
async def health():
    return {"status": "ok"}
