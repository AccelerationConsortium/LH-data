from __future__ import annotations

import logging
import os

import uvicorn

from .config import load_settings_env, settings


def main() -> None:
    env_path = load_settings_env(override=False)
    host = os.getenv("DECK_API_HOST", os.getenv("SUGGESTION_V1_DECK_HOST", "0.0.0.0"))
    port = int(os.getenv("DECK_API_PORT", os.getenv("SUGGESTION_V1_DECK_PORT", "8020")))
    reload_enabled = os.getenv("DECK_API_RELOAD", os.getenv("SUGGESTION_V1_DECK_RELOAD", "false")).lower() == "true"
    log_level = os.getenv("DECK_API_LOG_LEVEL", os.getenv("SUGGESTION_V1_DECK_LOG_LEVEL", "info")).lower()
    logging.basicConfig(level=getattr(logging, log_level.upper(), logging.INFO))
    logger = logging.getLogger("suggestion_v1.run_deck_api")
    logger.info(
        "starting_deck_api host=%s port=%s reload=%s log_level=%s env_file=%s main_db=%s legacy_db=%s",
        host,
        port,
        reload_enabled,
        log_level,
        env_path,
        settings.postgres_db,
        settings.legacy_postgres_db,
    )
    uvicorn.run("suggestion_v1.deck_api:app", host=host, port=port, reload=reload_enabled, log_level=log_level)


if __name__ == "__main__":
    main()
