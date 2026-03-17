"""Pytest configuration for async tests and database initialization."""

import asyncio
import pytest

from app.database import init_db


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for each test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session", autouse=True)
def setup_database(event_loop):
    """Initialize database before running tests."""
    event_loop.run_until_complete(init_db())
