from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


_DEFAULT_ENV_PATH = Path(__file__).with_name(".env")


def resolve_env_file() -> Path:
    configured = os.getenv("SUGGESTION_V1_ENV_FILE")
    return Path(configured).expanduser() if configured else _DEFAULT_ENV_PATH


def load_settings_env(*, override: bool = False) -> Path:
    env_path = resolve_env_file()
    load_dotenv(env_path, override=override)
    return env_path


_LOADED_ENV_PATH = load_settings_env(override=False)


@dataclass(frozen=True)
class Settings:
    postgres_user: str = os.getenv("POSTGRES_USER", "suggestion")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "changeme")
    postgres_host: str = os.getenv("POSTGRES_HOST", "postgres")
    postgres_port: str = os.getenv("POSTGRES_PORT", "5432")
    postgres_db: str = os.getenv("POSTGRES_DB", "suggestion")
    postgres_schema: str = os.getenv("POSTGRES_SCHEMA_V1", "opt_v2")
    legacy_postgres_user: str = os.getenv("SUGGESTION_V1_LH_POSTGRES_USER", os.getenv("POSTGRES_USER", "suggestion"))
    legacy_postgres_password: str = os.getenv("SUGGESTION_V1_LH_POSTGRES_PASSWORD", os.getenv("POSTGRES_PASSWORD", "changeme"))
    legacy_postgres_host: str = os.getenv("SUGGESTION_V1_LH_POSTGRES_HOST", os.getenv("POSTGRES_HOST", "postgres"))
    legacy_postgres_port: str = os.getenv("SUGGESTION_V1_LH_POSTGRES_PORT", os.getenv("POSTGRES_PORT", "5432"))
    legacy_postgres_db: str = os.getenv("SUGGESTION_V1_LH_POSTGRES_DB", os.getenv("POSTGRES_DB", "opt"))

    @property
    def pg_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def legacy_pg_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.legacy_postgres_user}:{self.legacy_postgres_password}"
            f"@{self.legacy_postgres_host}:{self.legacy_postgres_port}/{self.legacy_postgres_db}"
        )


settings = Settings()
