"""Synchronous SQLAlchemy engine and session dependencies."""
from functools import lru_cache

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from ..settings import REPOSITORY_ROOT, get_settings
from .base import Base
from . import models as _models


class DatabaseSchemaError(SQLAlchemyError):
    """Raised when a connected database lacks an application-required schema object."""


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
    engine = get_engine()
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))

        config_path = REPOSITORY_ROOT / "backend" / "alembic.ini"
        migration_config = Config(str(config_path))
        expected_revisions = set(ScriptDirectory.from_config(migration_config).get_heads())
        applied_revisions = set(
            connection.execute(text("SELECT version_num FROM alembic_version")).scalars()
        )
        if applied_revisions != expected_revisions:
            raise DatabaseSchemaError(
                "Database migration revision does not match the application."
            )

        database_inspector = inspect(connection)
        table_names = set(database_inspector.get_table_names())
        expected_tables = {table.name: table for table in Base.metadata.sorted_tables}
        missing_tables = sorted(set(expected_tables) - table_names)
        if missing_tables:
            raise DatabaseSchemaError(f"Missing required tables: {', '.join(missing_tables)}")

        missing_columns = []
        for table_name, table in expected_tables.items():
            present = {column["name"] for column in database_inspector.get_columns(table_name)}
            missing_columns.extend(
                f"{table_name}.{column.name}" for column in table.columns if column.name not in present
            )
        if missing_columns:
            raise DatabaseSchemaError(
                "Missing required columns: " + ", ".join(missing_columns)
            )


def dispose_database():
    """Dispose cached engine resources; used by test/application lifecycle management."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
