"""Synchronous SQLAlchemy engine and session dependencies."""
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from ..settings import get_settings


@lru_cache
def get_engine():
    return create_engine(get_settings().database_url.get_secret_value(), pool_pre_ping=True)


@lru_cache
def get_session_factory():
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db_session():
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def check_database():
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))


def dispose_database():
    """Dispose cached engine resources; used by test/application lifecycle management."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
