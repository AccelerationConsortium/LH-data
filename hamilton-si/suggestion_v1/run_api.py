from __future__ import annotations

import logging
import os

import uvicorn

from .config import load_settings_env, settings


def main() -> None:
    env_path = load_settings_env(override=False)
    host = os.getenv("SUGGESTION_V1_HOST", "0.0.0.0")
    port = int(os.getenv("SUGGESTION_V1_PORT", "8010"))
    reload_enabled = os.getenv("SUGGESTION_V1_RELOAD", "false").lower() == "true"
    log_level = os.getenv("SUGGESTION_V1_LOG_LEVEL", "info").lower()
    logging.basicConfig(level=getattr(logging, log_level.upper(), logging.INFO))
    logger = logging.getLogger("suggestion_v1.run_api")
    logger.info(
        "starting_api host=%s port=%s reload=%s log_level=%s env_file=%s db_host=%s db_port=%s db_name=%s db_schema=%s",
        host,
        port,
        reload_enabled,
        log_level,
        env_path,
        settings.postgres_host,
        settings.postgres_port,
        settings.postgres_db,
        settings.postgres_schema,
    )
    uvicorn.run("suggestion_v1.main:app", host=host, port=port, reload=reload_enabled, log_level=log_level)


if __name__ == "__main__":
    main()
