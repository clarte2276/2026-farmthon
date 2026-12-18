"""Async SQLAlchemy engine, Base, and FastAPI DB session dependency."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from back.config import settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(
    settings.resolved_database_url,
    echo=False,
    hide_parameters=True,
    future=True,
)

if engine.url.get_backend_name() == "sqlite":
    @event.listens_for(engine.sync_engine, "connect")
    def configure_sqlite(connection, _connection_record):
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("PRAGMA secure_delete = ON")
        finally:
            cursor.close()


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def init_db() -> None:
    from back.models import session as _models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def purge_expired_data() -> None:
    from back.models.session import PlanSession, SharedPlan

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=settings.session_ttl_seconds)
    async with AsyncSessionLocal.begin() as db:
        await db.execute(delete(SharedPlan).where(SharedPlan.expires_at <= now))
        await db.execute(delete(PlanSession).where(PlanSession.created_at <= cutoff))


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as db:
        yield db
