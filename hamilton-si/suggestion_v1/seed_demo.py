from __future__ import annotations

import json

from sqlalchemy import text

from suggestion_v1.db import create_pg_engine


def main() -> None:
    engine = create_pg_engine()
    with engine.begin() as conn:
        liquid_id = conn.execute(
            text(
                """
                INSERT INTO liquids (name, viscosity_cp, density_g_ml, metadata_json)
                VALUES (:name, :viscosity_cp, :density_g_ml, CAST(:metadata_json AS jsonb))
                ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
                RETURNING liquid_id
                """
            ),
            {
                "name": "water",
                "viscosity_cp": 1.0,
                "density_g_ml": 1.0,
                "metadata_json": json.dumps({"seeded_by": "suggestion_v1"}),
            },
        ).scalar_one()

        device_id = conn.execute(
            text(
                """
                INSERT INTO devices (name, vendor, model, serial_number, device_type, parameter_schema, metadata_json)
                VALUES (:name, :vendor, :model, :serial_number, :device_type, CAST(:parameter_schema AS jsonb), CAST(:metadata_json AS jsonb))
                ON CONFLICT (serial_number) DO UPDATE SET name = EXCLUDED.name
                RETURNING device_id
                """
            ),
            {
                "name": "demo-device",
                "vendor": "demo",
                "model": "v1",
                "serial_number": "demo-device-001",
                "device_type": "liquid_handler",
                "parameter_schema": json.dumps(
                    {
                        "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
                        "flow_rate_dispense": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
                        "settling_time_aspirate": {"type": "float", "min": 0, "max": 10, "round_to": 0.1},
                        "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
                    }
                ),
                "metadata_json": json.dumps({"seeded_by": "suggestion_v1"}),
            },
        ).scalar_one()

        existing_profile = conn.execute(
            text(
                """
                SELECT analysis_profile_id
                FROM analysis_profiles
                WHERE name = :name
                ORDER BY analysis_profile_id DESC
                LIMIT 1
                """
            ),
            {"name": "water_absorbance_to_volume_demo"},
        ).scalar()

        if existing_profile:
            analysis_profile_id = existing_profile
        else:
            analysis_profile_id = conn.execute(
                text(
                    """
                    INSERT INTO analysis_profiles (
                        name, liquid_id, device_id, input_metric, output_metric,
                        method_name, config_json, is_active, priority
                    ) VALUES (
                        :name, :liquid_id, :device_id, :input_metric, :output_metric,
                        :method_name, CAST(:config_json AS jsonb), TRUE, :priority
                    )
                    RETURNING analysis_profile_id
                    """
                ),
                {
                    "name": "water_absorbance_to_volume_demo",
                    "liquid_id": liquid_id,
                    "device_id": device_id,
                    "input_metric": "absorbance",
                    "output_metric": "volume_ul",
                    "method_name": "absorbance_to_volume_ul",
                    "config_json": json.dumps({"slope": 1000, "intercept": 0, "output_metric": "volume_ul", "output_unit": "ul"}),
                    "priority": 10,
                },
            ).scalar_one()

        existing_time_profile = conn.execute(
            text(
                """
                SELECT analysis_profile_id
                FROM analysis_profiles
                WHERE name = :name
                ORDER BY analysis_profile_id DESC
                LIMIT 1
                """
            ),
            {"name": "elapsed_s_identity_demo"},
        ).scalar()

        if existing_time_profile:
            elapsed_profile_id = existing_time_profile
        else:
            elapsed_profile_id = conn.execute(
                text(
                    """
                    INSERT INTO analysis_profiles (
                        name, liquid_id, device_id, input_metric, output_metric,
                        method_name, config_json, is_active, priority
                    ) VALUES (
                        :name, :liquid_id, :device_id, :input_metric, :output_metric,
                        :method_name, CAST(:config_json AS jsonb), TRUE, :priority
                    )
                    RETURNING analysis_profile_id
                    """
                ),
                {
                    "name": "elapsed_s_identity_demo",
                    "liquid_id": liquid_id,
                    "device_id": device_id,
                    "input_metric": "elapsed_s",
                    "output_metric": "elapsed_s",
                    "method_name": "identity",
                    "config_json": json.dumps({"input_metric": "elapsed_s", "output_metric": "elapsed_s", "output_unit": "s"}),
                    "priority": 10,
                },
            ).scalar_one()

    print("Seeded demo records:")
    print(f"  liquid_id={liquid_id}")
    print(f"  device_id={device_id}")
    print(f"  analysis_profile_id={analysis_profile_id}")
    print(f"  elapsed_profile_id={elapsed_profile_id}")


if __name__ == "__main__":
    main()
