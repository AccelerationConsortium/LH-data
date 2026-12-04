from __future__ import annotations

from sqlalchemy import create_engine

from .config import settings


def create_pg_engine(pg_url: str | None = None, schema: str | None = None):
    schema_name = schema or settings.postgres_schema
    connect_args = {"options": f"-csearch_path={schema_name}"} if schema_name else {}
    return create_engine(
        pg_url or settings.pg_url,
        pool_pre_ping=True,
        future=True,
        connect_args=connect_args,
    )


def create_legacy_pg_engine(pg_url: str | None = None):
    return create_engine(
        pg_url or settings.legacy_pg_url,
        pool_pre_ping=True,
        future=True,
    )
