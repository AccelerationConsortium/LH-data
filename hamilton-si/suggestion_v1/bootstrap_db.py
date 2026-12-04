from __future__ import annotations

from pathlib import Path

from suggestion_v1.db import create_pg_engine


def main() -> None:
    schema_path = Path(__file__).with_name("schema.sql")
    sql = schema_path.read_text()
    engine = create_pg_engine()
    raw_conn = engine.raw_connection()
    try:
        with raw_conn.cursor() as cursor:
            cursor.execute(sql)
        raw_conn.commit()
    finally:
        raw_conn.close()
    print(f"Applied schema from {schema_path}")


if __name__ == "__main__":
    main()
