from __future__ import annotations

import argparse
import json

from sqlalchemy import text

from suggestion_v1.db import create_legacy_pg_engine, create_pg_engine


def _replace_suffix(value: str, source: str, target: str) -> str:
    if value.endswith(f"_{source.lower()}"):
        return f"{value[: -len(source) - 1]}_{target.lower()}"
    return value.replace(source, target)


def clone_lh_device(*, source_serial: str, target_serial: str, target_name: str | None = None) -> dict:
    source_serial = source_serial.strip()
    target_serial = target_serial.strip()
    target_name = (target_name or target_serial).strip()

    v2_engine = create_pg_engine()
    legacy_engine = create_legacy_pg_engine()

    with v2_engine.begin() as conn:
        source = conn.execute(
            text("SELECT * FROM devices WHERE serial_number = :serial_number"),
            {"serial_number": source_serial},
        ).mappings().first()
        if not source:
            raise SystemExit(f"Source device '{source_serial}' not found in opt_v2.devices")

        existing = conn.execute(
            text("SELECT device_id FROM devices WHERE serial_number = :serial_number"),
            {"serial_number": target_serial},
        ).scalar_one_or_none()
        if existing is not None:
            raise SystemExit(f"Target device '{target_serial}' already exists as device_id={existing}")

        metadata = dict(source.get("metadata_json") or {})
        metadata["cloned_from"] = source_serial

        target = conn.execute(
            text(
                """
                INSERT INTO devices (name, vendor, model, serial_number, device_type, parameter_schema, metadata_json)
                VALUES (:name, :vendor, :model, :serial_number, :device_type, CAST(:parameter_schema AS jsonb), CAST(:metadata_json AS jsonb))
                RETURNING *
                """
            ),
            {
                "name": target_name,
                "vendor": source.get("vendor"),
                "model": source.get("model"),
                "serial_number": target_serial,
                "device_type": source["device_type"],
                "parameter_schema": json.dumps(source["parameter_schema"]),
                "metadata_json": json.dumps(metadata),
            },
        ).mappings().one()
        target_device_id = int(target["device_id"])

        profiles = conn.execute(
            text("SELECT * FROM analysis_profiles WHERE device_id = :device_id ORDER BY analysis_profile_id"),
            {"device_id": int(source["device_id"])},
        ).mappings().all()

        created_profiles: list[int] = []
        for profile in profiles:
            profile_name = _replace_suffix(profile["name"], source_serial, target_serial)
            if profile_name == profile["name"]:
                profile_name = f"{profile['name']}_{target_serial.lower()}"

            profile_id = conn.execute(
                text(
                    """
                    INSERT INTO analysis_profiles (
                        name, liquid_id, device_id, input_metric, output_metric,
                        method_name, config_json, is_active, priority
                    ) VALUES (
                        :name, :liquid_id, :device_id, :input_metric, :output_metric,
                        :method_name, CAST(:config_json AS jsonb), :is_active, :priority
                    )
                    RETURNING analysis_profile_id
                    """
                ),
                {
                    "name": profile_name,
                    "liquid_id": profile["liquid_id"],
                    "device_id": target_device_id,
                    "input_metric": profile["input_metric"],
                    "output_metric": profile["output_metric"],
                    "method_name": profile["method_name"],
                    "config_json": json.dumps(profile["config_json"]),
                    "is_active": profile["is_active"],
                    "priority": profile["priority"],
                },
            ).scalar_one()
            created_profiles.append(int(profile_id))

    with legacy_engine.begin() as conn:
        legacy_source = conn.execute(
            text("SELECT * FROM opt.devices WHERE serial_number = :serial_number"),
            {"serial_number": source_serial},
        ).mappings().first()
        if not legacy_source:
            raise SystemExit(f"Source legacy device '{source_serial}' not found in opt.devices")

        legacy_existing = conn.execute(
            text("SELECT device_id FROM opt.devices WHERE serial_number = :serial_number"),
            {"serial_number": target_serial},
        ).scalar_one_or_none()
        if legacy_existing is not None:
            raise SystemExit(f"Target legacy device '{target_serial}' already exists as device_id={legacy_existing}")

        legacy_target_id = conn.execute(
            text(
                """
                INSERT INTO opt.devices (name, vendor, model, serial_number, device_type)
                VALUES (:name, :vendor, :model, :serial_number, :device_type)
                RETURNING device_id
                """
            ),
            {
                "name": target_name,
                "vendor": legacy_source.get("vendor"),
                "model": legacy_source.get("model"),
                "serial_number": target_serial,
                "device_type": legacy_source["device_type"],
            },
        ).scalar_one()

        locations = conn.execute(
            text(
                """
                SELECT location_code
                FROM lh.deck_locations
                WHERE device_id = :device_id
                ORDER BY location_code
                """
            ),
            {"device_id": int(legacy_source["device_id"])},
        ).scalars().all()

        for location_code in locations:
            conn.execute(
                text(
                    """
                    INSERT INTO lh.deck_locations (device_id, location_code)
                    VALUES (:device_id, :location_code)
                    ON CONFLICT (device_id, location_code) DO NOTHING
                    """
                ),
                {"device_id": int(legacy_target_id), "location_code": location_code},
            )

    return {
        "source_serial": source_serial,
        "target_serial": target_serial,
        "target_device_id": target_device_id,
        "legacy_device_id": int(legacy_target_id),
        "analysis_profile_ids": created_profiles,
        "deck_locations": list(locations),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Clone an LH device configuration from opt_v2 + legacy deck schema.")
    parser.add_argument("--source", required=True, help="Source device serial number")
    parser.add_argument("--target", required=True, help="Target device serial number")
    parser.add_argument("--name", default=None, help="Target display name (defaults to target serial)")
    args = parser.parse_args()

    result = clone_lh_device(source_serial=args.source, target_serial=args.target, target_name=args.name)
    print("Cloned LH device:")
    for key, value in result.items():
        print(f"  {key}={value}")


if __name__ == "__main__":
    main()
