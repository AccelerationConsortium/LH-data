from __future__ import annotations

import json
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy import text

from .db import create_legacy_pg_engine, create_pg_engine
from .errors import ConflictError, NotFoundError


def _json_safe(value: Any):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _is_unique_violation(exc: IntegrityError) -> bool:
    message = str(getattr(exc, "orig", exc)).lower()
    return any(fragment in message for fragment in ("duplicate key", "unique constraint", "unique violation"))


class SuggestionRepository:
    def __init__(self, engine=None, deck_engine=None):
        self.engine = engine or create_pg_engine()
        self.deck_engine = deck_engine or create_legacy_pg_engine()

    def _raise_conflict_if_unique(self, exc: IntegrityError, message: str) -> None:
        if _is_unique_violation(exc):
            raise ConflictError(message) from exc
        raise exc

    def list_devices(self, *, device_type: str | None = None) -> List[Dict[str, Any]]:
        conditions = []
        params: Dict[str, Any] = {}
        if device_type is not None:
            conditions.append("device_type = :device_type")
            params["device_type"] = device_type
        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = text(
            f"""
            SELECT *
            FROM devices
            {where_clause}
            ORDER BY device_id
            """
        )
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(sql, params).mappings().all()]

    def create_campaign(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        sql = text(
            """
            INSERT INTO campaigns (
                name, device_id, liquid_id, strategy_name,
                objective_config, override_config, state_json, metadata_json, status
            ) VALUES (
                :name, :device_id, :liquid_id, :strategy_name,
                CAST(:objective_config AS jsonb), CAST(:override_config AS jsonb),
                CAST(:state_json AS jsonb), CAST(:metadata_json AS jsonb), 'draft'
            )
            RETURNING campaign_id, status, current_stage_name, current_stage_round;
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(sql, {
                "name": payload["name"],
                "device_id": payload["device_id"],
                "liquid_id": payload["liquid_id"],
                "strategy_name": payload["strategy_name"],
                "objective_config": json.dumps(payload.get("objective_config", {})),
                "override_config": json.dumps(payload.get("override_config", {})),
                "state_json": json.dumps(_json_safe(payload.get("state_json", {}))),
                "metadata_json": json.dumps(_json_safe(payload.get("metadata_json", {}))),
            }).mappings().one()
            return dict(row)

    def get_campaign(self, campaign_id: int) -> Dict[str, Any]:
        sql = text("SELECT * FROM campaigns WHERE campaign_id = :campaign_id")
        with self.engine.begin() as conn:
            row = conn.execute(sql, {"campaign_id": campaign_id}).mappings().first()
            if not row:
                raise NotFoundError(f"Campaign {campaign_id} not found")
            return dict(row)

    def list_campaigns(
        self,
        *,
        status: str | None = None,
        device_id: int | None = None,
        liquid_id: int | None = None,
        strategy_name: str | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {}
        where_clause = self._campaign_where_clause(
            status=status,
            device_id=device_id,
            liquid_id=liquid_id,
            strategy_name=strategy_name,
            search=search,
            params=params,
        )
        limit_clause = ""
        if limit is not None:
            limit_clause = "LIMIT :limit"
            params["limit"] = limit
            if offset:
                limit_clause += " OFFSET :offset"
                params["offset"] = offset
        sql = text(
            f"""
            SELECT c.*, d.name AS device_name, l.name AS liquid_name
            FROM campaigns c
            JOIN devices d ON d.device_id = c.device_id
            JOIN liquids l ON l.liquid_id = c.liquid_id
            {where_clause}
            ORDER BY c.campaign_id DESC
            {limit_clause}
            """
        )
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(sql, params).mappings().all()]

    def count_campaigns(
        self,
        *,
        status: str | None = None,
        device_id: int | None = None,
        liquid_id: int | None = None,
        strategy_name: str | None = None,
        search: str | None = None,
    ) -> int:
        params: Dict[str, Any] = {}
        where_clause = self._campaign_where_clause(
            status=status,
            device_id=device_id,
            liquid_id=liquid_id,
            strategy_name=strategy_name,
            search=search,
            params=params,
        )
        sql = text(
            f"""
            SELECT COUNT(*) AS total
            FROM campaigns c
            JOIN devices d ON d.device_id = c.device_id
            JOIN liquids l ON l.liquid_id = c.liquid_id
            {where_clause}
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(sql, params).mappings().first()
            return int(row["total"]) if row else 0

    @staticmethod
    def _campaign_where_clause(
        *,
        status: str | None,
        device_id: int | None,
        liquid_id: int | None,
        strategy_name: str | None,
        search: str | None,
        params: Dict[str, Any],
    ) -> str:
        conditions = []
        filters = {
            "c.status": status,
            "c.device_id": device_id,
            "c.liquid_id": liquid_id,
            "c.strategy_name": strategy_name,
        }
        for field, value in filters.items():
            if value is None:
                continue
            param_name = field.split(".")[-1]
            conditions.append(f"{field} = :{param_name}")
            params[param_name] = value
        search_term = (search or "").strip()
        if search_term:
            search_columns = [
                "c.name",
                "c.strategy_name",
                "c.status",
                "c.current_stage_name",
                "d.name",
                "l.name",
            ]
            params["search"] = f"%{search_term.lower()}%"
            like_clause = " OR ".join(f"LOWER({column}) LIKE :search" for column in search_columns)
            conditions.append(f"({like_clause})")
        return f"WHERE {' AND '.join(conditions)}" if conditions else ""

    def get_device(self, device_id: int) -> Dict[str, Any]:
        sql = text("SELECT * FROM devices WHERE device_id = :device_id")
        with self.engine.begin() as conn:
            row = conn.execute(sql, {"device_id": device_id}).mappings().first()
            if not row:
                raise NotFoundError(f"Device {device_id} not found")
            return dict(row)

    def get_device_deck_status(self, serial_number: str | None) -> Dict[str, Any]:
        if not serial_number:
            return {
                "link_status": "serial_missing",
                "legacy_device_id": None,
                "locations_total": 0,
                "locations_occupied": 0,
                "plates_total": 0,
                "tip_racks_total": 0,
                "wells_total": 0,
                "wells_empty": 0,
                "stock_wells": 0,
                "total_volume_ul": 0.0,
                "tips_total": 0,
                "tips_used": 0,
                "locations": [],
            }

        schema_sql = text(
            """
            SELECT
              to_regclass('opt.devices') AS opt_devices,
              to_regclass('lh.deck_locations') AS deck_locations,
              to_regclass('lh.plates') AS plates,
              to_regclass('lh.wells') AS wells,
              to_regclass('lh.tip_racks') AS tip_racks,
              to_regclass('lh.tips') AS tips
            """
        )
        legacy_device_sql = text(
            """
            SELECT device_id
            FROM opt.devices
            WHERE serial_number = :serial_number
            """
        )
        deck_sql = text(
            """
            WITH plate_stats AS (
              SELECT
                p.deck_location AS location_code,
                COUNT(*) AS plate_count,
                MAX(p.plate_id) AS plate_id,
                MAX(p.barcode) AS barcode,
                COUNT(w.plate_id) AS well_count,
                COALESCE(SUM(CASE WHEN w.plate_id IS NOT NULL AND COALESCE(w.volume, 0) = 0 THEN 1 ELSE 0 END), 0) AS empty_well_count,
                COALESCE(SUM(CASE WHEN w.plate_id IS NOT NULL AND COALESCE(w.is_stock, FALSE) THEN 1 ELSE 0 END), 0) AS stock_well_count,
                COALESCE(SUM(COALESCE(w.volume, 0)), 0) AS total_volume_ul
              FROM lh.plates p
              LEFT JOIN lh.wells w ON w.plate_id = p.plate_id
              WHERE p.device_id = :legacy_device_id
              GROUP BY p.deck_location
            ),
            tip_stats AS (
              SELECT
                tr.deck_location AS location_code,
                COUNT(*) AS tip_rack_count,
                MAX(tr.tip_rack_id) AS tip_rack_id,
                MAX(tr.rack_type) AS rack_type,
                COUNT(t.tip_rack_id) AS tip_count,
                COALESCE(SUM(CASE WHEN COALESCE(t.used, FALSE) THEN 1 ELSE 0 END), 0) AS used_tip_count
              FROM lh.tip_racks tr
              LEFT JOIN lh.tips t ON t.tip_rack_id = tr.tip_rack_id
              WHERE tr.device_id = :legacy_device_id
              GROUP BY tr.deck_location
            )
            SELECT
              dl.location_code,
              COALESCE(ps.plate_count, 0) AS plate_count,
              ps.plate_id,
              ps.barcode,
              COALESCE(ps.well_count, 0) AS well_count,
              COALESCE(ps.empty_well_count, 0) AS empty_well_count,
              COALESCE(ps.stock_well_count, 0) AS stock_well_count,
              COALESCE(ps.total_volume_ul, 0) AS total_volume_ul,
              COALESCE(ts.tip_rack_count, 0) AS tip_rack_count,
              ts.tip_rack_id,
              ts.rack_type,
              COALESCE(ts.tip_count, 0) AS tip_count,
              COALESCE(ts.used_tip_count, 0) AS used_tip_count
            FROM lh.deck_locations dl
            LEFT JOIN plate_stats ps ON ps.location_code = dl.location_code
            LEFT JOIN tip_stats ts ON ts.location_code = dl.location_code
            WHERE dl.device_id = :legacy_device_id
            ORDER BY dl.location_code
            """
        )

        with self.deck_engine.begin() as conn:
            schema_state = conn.execute(schema_sql).mappings().one()
            if not all(schema_state.values()):
                return {
                    "link_status": "schema_unavailable",
                    "legacy_device_id": None,
                    "locations_total": 0,
                    "locations_occupied": 0,
                    "plates_total": 0,
                    "tip_racks_total": 0,
                    "wells_total": 0,
                    "wells_empty": 0,
                    "stock_wells": 0,
                    "total_volume_ul": 0.0,
                    "tips_total": 0,
                    "tips_used": 0,
                    "locations": [],
                }

            legacy_device_id = conn.execute(
                legacy_device_sql,
                {"serial_number": serial_number},
            ).scalar_one_or_none()
            if legacy_device_id is None:
                return {
                    "link_status": "legacy_device_missing",
                    "legacy_device_id": None,
                    "locations_total": 0,
                    "locations_occupied": 0,
                    "plates_total": 0,
                    "tip_racks_total": 0,
                    "wells_total": 0,
                    "wells_empty": 0,
                    "stock_wells": 0,
                    "total_volume_ul": 0.0,
                    "tips_total": 0,
                    "tips_used": 0,
                    "locations": [],
                }

            locations = []
            for row in conn.execute(deck_sql, {"legacy_device_id": legacy_device_id}).mappings().all():
                plate_count = int(row["plate_count"] or 0)
                tip_rack_count = int(row["tip_rack_count"] or 0)
                if plate_count and tip_rack_count:
                    occupancy_type = "conflict"
                elif plate_count:
                    occupancy_type = "plate"
                elif tip_rack_count:
                    occupancy_type = "tip_rack"
                else:
                    occupancy_type = "empty"
                locations.append(
                    {
                        "location_code": row["location_code"],
                        "occupancy_type": occupancy_type,
                        "plate_count": plate_count,
                        "plate_id": row["plate_id"],
                        "barcode": row["barcode"],
                        "well_count": int(row["well_count"] or 0),
                        "empty_well_count": int(row["empty_well_count"] or 0),
                        "stock_well_count": int(row["stock_well_count"] or 0),
                        "total_volume_ul": float(row["total_volume_ul"] or 0),
                        "tip_rack_count": tip_rack_count,
                        "tip_rack_id": row["tip_rack_id"],
                        "rack_type": row["rack_type"],
                        "tip_count": int(row["tip_count"] or 0),
                        "used_tip_count": int(row["used_tip_count"] or 0),
                    }
                )

        occupied_count = sum(1 for item in locations if item["occupancy_type"] != "empty")
        return {
            "link_status": "linked",
            "legacy_device_id": int(legacy_device_id),
            "locations_total": len(locations),
            "locations_occupied": occupied_count,
            "plates_total": sum(item["plate_count"] for item in locations),
            "tip_racks_total": sum(item["tip_rack_count"] for item in locations),
            "wells_total": sum(item["well_count"] for item in locations),
            "wells_empty": sum(item["empty_well_count"] for item in locations),
            "stock_wells": sum(item["stock_well_count"] for item in locations),
            "total_volume_ul": float(sum(item["total_volume_ul"] for item in locations)),
            "tips_total": sum(item["tip_count"] for item in locations),
            "tips_used": sum(item["used_tip_count"] for item in locations),
            "locations": locations,
        }

    def create_device(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        sql = text(
            """
            INSERT INTO devices (name, vendor, model, serial_number, device_type, parameter_schema, metadata_json)
            VALUES (:name, :vendor, :model, :serial_number, :device_type, CAST(:parameter_schema AS jsonb), CAST(:metadata_json AS jsonb))
            RETURNING *
            """
        )
        try:
            with self.engine.begin() as conn:
                row = conn.execute(
                    sql,
                    {
                        "name": payload["name"],
                        "vendor": payload.get("vendor"),
                        "model": payload.get("model"),
                        "serial_number": payload.get("serial_number"),
                        "device_type": payload["device_type"],
                        "parameter_schema": json.dumps(_json_safe(payload["parameter_schema"])),
                        "metadata_json": json.dumps(_json_safe(payload.get("metadata_json", {}))),
                    },
                ).mappings().one()
                return dict(row)
        except IntegrityError as exc:
            self._raise_conflict_if_unique(exc, "Device already exists")

    def update_device(self, device_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        assignments = []
        params: Dict[str, Any] = {"device_id": device_id}
        for field in ("name", "vendor", "model", "serial_number", "device_type"):
            if field in payload:
                assignments.append(f"{field} = :{field}")
                params[field] = payload[field]
        if "parameter_schema" in payload:
            assignments.append("parameter_schema = CAST(:parameter_schema AS jsonb)")
            params["parameter_schema"] = json.dumps(_json_safe(payload["parameter_schema"]))
        if "metadata_json" in payload:
            assignments.append("metadata_json = CAST(:metadata_json AS jsonb)")
            params["metadata_json"] = json.dumps(_json_safe(payload["metadata_json"]))
        if not assignments:
            return self.get_device(device_id)
        sql = text(
            f"""
            UPDATE devices
            SET {', '.join(assignments)}
            WHERE device_id = :device_id
            RETURNING *
            """
        )
        try:
            with self.engine.begin() as conn:
                row = conn.execute(sql, params).mappings().first()
                if not row:
                    raise NotFoundError(f"Device {device_id} not found")
                return dict(row)
        except IntegrityError as exc:
            self._raise_conflict_if_unique(exc, "Device already exists")

    def list_liquids(self) -> List[Dict[str, Any]]:
        sql = text("SELECT * FROM liquids ORDER BY liquid_id")
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(sql).mappings().all()]

    def get_liquid(self, liquid_id: int) -> Dict[str, Any]:
        sql = text("SELECT * FROM liquids WHERE liquid_id = :liquid_id")
        with self.engine.begin() as conn:
            row = conn.execute(sql, {"liquid_id": liquid_id}).mappings().first()
            if not row:
                raise NotFoundError(f"Liquid {liquid_id} not found")
            return dict(row)

    def create_liquid(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        sql = text(
            """
            INSERT INTO liquids (name, viscosity_cp, density_g_ml, metadata_json)
            VALUES (:name, :viscosity_cp, :density_g_ml, CAST(:metadata_json AS jsonb))
            RETURNING *
            """
        )
        try:
            with self.engine.begin() as conn:
                row = conn.execute(
                    sql,
                    {
                        "name": payload["name"],
                        "viscosity_cp": payload.get("viscosity_cp"),
                        "density_g_ml": payload.get("density_g_ml"),
                        "metadata_json": json.dumps(_json_safe(payload.get("metadata_json", {}))),
                    },
                ).mappings().one()
                return dict(row)
        except IntegrityError as exc:
            self._raise_conflict_if_unique(exc, "Liquid already exists")

    def update_liquid(self, liquid_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        assignments = []
        params: Dict[str, Any] = {"liquid_id": liquid_id}
        for field in ("name", "viscosity_cp", "density_g_ml"):
            if field in payload:
                assignments.append(f"{field} = :{field}")
                params[field] = payload[field]
        if "metadata_json" in payload:
            assignments.append("metadata_json = CAST(:metadata_json AS jsonb)")
            params["metadata_json"] = json.dumps(_json_safe(payload["metadata_json"]))
        if not assignments:
            return self.get_liquid(liquid_id)
        sql = text(
            f"""
            UPDATE liquids
            SET {', '.join(assignments)}
            WHERE liquid_id = :liquid_id
            RETURNING *
            """
        )
        try:
            with self.engine.begin() as conn:
                row = conn.execute(sql, params).mappings().first()
                if not row:
                    raise NotFoundError(f"Liquid {liquid_id} not found")
                return dict(row)
        except IntegrityError as exc:
            self._raise_conflict_if_unique(exc, "Liquid already exists")

    def list_analysis_profiles(
        self,
        *,
        device_id: int | None = None,
        liquid_id: int | None = None,
        input_metric: str | None = None,
        output_metric: str | None = None,
        method_name: str | None = None,
        is_active: bool | None = None,
    ) -> List[Dict[str, Any]]:
        conditions = []
        params: Dict[str, Any] = {}
        filters = {
            "device_id": device_id,
            "liquid_id": liquid_id,
            "input_metric": input_metric,
            "output_metric": output_metric,
            "method_name": method_name,
            "is_active": is_active,
        }
        for field, value in filters.items():
            if value is None:
                continue
            conditions.append(f"{field} = :{field}")
            params[field] = value
        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = text(
            f"""
            SELECT *
            FROM analysis_profiles
            {where_clause}
            ORDER BY priority, analysis_profile_id
            """
        )
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(sql, params).mappings().all()]

    def get_analysis_profile(self, analysis_profile_id: int) -> Dict[str, Any]:
        sql = text("SELECT * FROM analysis_profiles WHERE analysis_profile_id = :analysis_profile_id")
        with self.engine.begin() as conn:
            row = conn.execute(sql, {"analysis_profile_id": analysis_profile_id}).mappings().first()
            if not row:
                raise NotFoundError(f"Analysis profile {analysis_profile_id} not found")
            return dict(row)

    def create_analysis_profile(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        sql = text(
            """
            INSERT INTO analysis_profiles (
                name, liquid_id, device_id, input_metric, output_metric, method_name, config_json, is_active, priority
            ) VALUES (
                :name, :liquid_id, :device_id, :input_metric, :output_metric, :method_name, CAST(:config_json AS jsonb), :is_active, :priority
            )
            RETURNING *
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(
                sql,
                {
                    "name": payload["name"],
                    "liquid_id": payload.get("liquid_id"),
                    "device_id": payload.get("device_id"),
                    "input_metric": payload["input_metric"],
                    "output_metric": payload["output_metric"],
                    "method_name": payload["method_name"],
                    "config_json": json.dumps(_json_safe(payload.get("config_json", {}))),
                    "is_active": payload.get("is_active", True),
                    "priority": payload.get("priority", 100),
                },
            ).mappings().one()
            return dict(row)

    def update_analysis_profile(self, analysis_profile_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        assignments = []
        params: Dict[str, Any] = {"analysis_profile_id": analysis_profile_id}
        for field in ("name", "liquid_id", "device_id", "input_metric", "output_metric", "method_name", "is_active", "priority"):
            if field in payload:
                assignments.append(f"{field} = :{field}")
                params[field] = payload[field]
        if "config_json" in payload:
            assignments.append("config_json = CAST(:config_json AS jsonb)")
            params["config_json"] = json.dumps(_json_safe(payload["config_json"]))
        if not assignments:
            return self.get_analysis_profile(analysis_profile_id)
        sql = text(
            f"""
            UPDATE analysis_profiles
            SET {', '.join(assignments)}
            WHERE analysis_profile_id = :analysis_profile_id
            RETURNING *
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(sql, params).mappings().first()
            if not row:
                raise NotFoundError(f"Analysis profile {analysis_profile_id} not found")
            return dict(row)

    def start_campaign(self, campaign_id: int, initial_stage_name: str, initial_state: Dict[str, Any]) -> Dict[str, Any]:
        with self.engine.begin() as conn:
            active = conn.execute(
                text(
                    "SELECT campaign_id FROM campaigns WHERE device_id = (SELECT device_id FROM campaigns WHERE campaign_id = :campaign_id) AND status = 'active' AND campaign_id <> :campaign_id"
                ),
                {"campaign_id": campaign_id},
            ).first()
            if active:
                raise ConflictError("Device already has an active campaign")
            row = conn.execute(
                text(
                    """
                    UPDATE campaigns
                    SET status = 'active',
                        current_stage_name = :stage_name,
                        current_stage_round = 1,
                        started_at = COALESCE(started_at, now()),
                        state_json = CAST(:state_json AS jsonb)
                    WHERE campaign_id = :campaign_id
                    RETURNING campaign_id, status, current_stage_name, current_stage_round
                    """
                ),
                {"campaign_id": campaign_id, "stage_name": initial_stage_name, "state_json": json.dumps(initial_state)},
            ).mappings().first()
            if not row:
                raise NotFoundError(f"Campaign {campaign_id} not found")
            return dict(row)

    def resume_campaign(self, campaign_id: int) -> Dict[str, Any]:
        with self.engine.begin() as conn:
            campaign = conn.execute(
                text("SELECT * FROM campaigns WHERE campaign_id = :campaign_id FOR UPDATE"),
                {"campaign_id": campaign_id},
            ).mappings().first()
            if not campaign:
                raise NotFoundError(f"Campaign {campaign_id} not found")
            campaign_dict = dict(campaign)
            if campaign_dict["status"] != "paused":
                raise ConflictError("Only paused campaigns can be resumed")
            if campaign_dict.get("current_stage_name") is None:
                raise ConflictError("Campaign cannot be resumed before it has started")
            active = conn.execute(
                text(
                    """
                    SELECT campaign_id
                    FROM campaigns
                    WHERE device_id = :device_id
                      AND status = 'active'
                      AND campaign_id <> :campaign_id
                    """
                ),
                {"device_id": campaign_dict["device_id"], "campaign_id": campaign_id},
            ).first()
            if active:
                raise ConflictError("Device already has an active campaign")
            row = conn.execute(
                text(
                    """
                    UPDATE campaigns
                    SET status = 'active'
                    WHERE campaign_id = :campaign_id
                    RETURNING campaign_id, status, current_stage_name, current_stage_round
                    """
                ),
                {"campaign_id": campaign_id},
            ).mappings().first()
            return dict(row)

    def pause_campaign(self, campaign_id: int) -> Dict[str, Any]:
        return self._simple_status_update(campaign_id, "paused")

    def stop_campaign(self, campaign_id: int, reason: str) -> Dict[str, Any]:
        with self.engine.begin() as conn:
            campaign = self.get_campaign(campaign_id)
            state_json = dict(campaign.get("state_json") or {})
            state_json["stop_reason"] = reason
            row = conn.execute(
                text(
                    """
                    UPDATE campaigns
                    SET status = 'stopped',
                        stopped_at = now(),
                        state_json = CAST(:state_json AS jsonb)
                    WHERE campaign_id = :campaign_id
                    RETURNING campaign_id, status, current_stage_name, current_stage_round
                    """
                ),
                {"campaign_id": campaign_id, "state_json": json.dumps(_json_safe(state_json))},
            ).mappings().first()
            return dict(row)

    def _simple_status_update(self, campaign_id: int, status: str) -> Dict[str, Any]:
        with self.engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    UPDATE campaigns
                    SET status = :status
                    WHERE campaign_id = :campaign_id
                    RETURNING campaign_id, status, current_stage_name, current_stage_round
                    """
                ),
                {"campaign_id": campaign_id, "status": status},
            ).mappings().first()
            if not row:
                raise NotFoundError(f"Campaign {campaign_id} not found")
            return dict(row)

    def get_active_campaign_for_device(self, device_id: int) -> Optional[Dict[str, Any]]:
        sql = text(
            "SELECT * FROM campaigns WHERE device_id = :device_id AND status = 'active' ORDER BY campaign_id DESC LIMIT 1"
        )
        with self.engine.begin() as conn:
            row = conn.execute(sql, {"device_id": device_id}).mappings().first()
            return dict(row) if row else None

    def list_device_logs(
        self,
        *,
        device_id: int | None = None,
        log_level: str | None = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        conditions = []
        params: Dict[str, Any] = {"limit": limit}
        if device_id is not None:
            conditions.append("device_id = :device_id")
            params["device_id"] = device_id
        if log_level is not None:
            conditions.append("log_level = :log_level")
            params["log_level"] = log_level
        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = text(
            f"""
            SELECT *
            FROM device_logs
            {where_clause}
            ORDER BY log_id DESC
            LIMIT :limit
            """
        )
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(sql, params).mappings().all()]

    def create_device_log(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        sql = text(
            """
            INSERT INTO device_logs (device_id, log_level, message, context_json)
            VALUES (:device_id, :log_level, :message, CAST(:context_json AS jsonb))
            RETURNING *
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(
                sql,
                {
                    "device_id": payload.get("device_id"),
                    "log_level": payload.get("log_level"),
                    "message": payload["message"],
                    "context_json": json.dumps(_json_safe(payload.get("context_json", {}))),
                },
            ).mappings().one()
            return dict(row)

    def get_round_suggestions(
        self,
        campaign_id: int,
        stage_name: str,
        stage_round: int,
        *,
        target_index: int | None = None,
    ) -> List[Dict[str, Any]]:
        conditions = [
            "campaign_id = :campaign_id",
            "stage_name = :stage_name",
            "stage_round = :stage_round",
        ]
        params: Dict[str, Any] = {
            "campaign_id": campaign_id,
            "stage_name": stage_name,
            "stage_round": stage_round,
        }
        if target_index is not None:
            conditions.append("target_index = :target_index")
            params["target_index"] = target_index
        sql = text(
            f"""
            SELECT suggestion_id, target_index, target_volume_ul, fixed_context, metadata_json, params, suggestor_type, result_requirements, status
            FROM suggestions
            WHERE {' AND '.join(conditions)}
            ORDER BY suggestion_id
            """
        )
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(sql, params).mappings().all()]

    def generate_round_if_missing(
        self,
        campaign_id: int,
        stage_name: str,
        stage_round: int,
        suggestions: List[Dict[str, Any]],
        *,
        target_index: int | None = None,
    ) -> List[Dict[str, Any]]:
        insert_sql = text(
            """
            INSERT INTO suggestions (campaign_id, stage_name, stage_round, target_index, target_volume_ul, fixed_context, metadata_json, params, suggestor_type, result_requirements, status)
            VALUES (:campaign_id, :stage_name, :stage_round, :target_index, :target_volume_ul, CAST(:fixed_context AS jsonb), CAST(:metadata_json AS jsonb), CAST(:params AS jsonb), :suggestor_type, CAST(:result_requirements AS jsonb), 'available')
            RETURNING suggestion_id, target_index, target_volume_ul, fixed_context, metadata_json, params, suggestor_type, result_requirements, status
            """
        )
        select_conditions = [
            "campaign_id = :campaign_id",
            "stage_name = :stage_name",
            "stage_round = :stage_round",
        ]
        select_params: Dict[str, Any] = {
            "campaign_id": campaign_id,
            "stage_name": stage_name,
            "stage_round": stage_round,
        }
        if target_index is not None:
            select_conditions.append("target_index = :target_index")
            select_params["target_index"] = target_index
        select_sql = text(
            f"""
            SELECT suggestion_id, target_index, target_volume_ul, fixed_context, metadata_json, params, suggestor_type, result_requirements, status
            FROM suggestions
            WHERE {' AND '.join(select_conditions)}
            ORDER BY suggestion_id
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(
                text("SELECT campaign_id FROM campaigns WHERE campaign_id = :campaign_id FOR UPDATE"),
                {"campaign_id": campaign_id},
            ).first()
            if not row:
                raise NotFoundError(f"Campaign {campaign_id} not found")

            existing = [
                dict(item)
                for item in conn.execute(
                    select_sql,
                    select_params,
                ).mappings().all()
            ]
            if existing:
                return existing

            rows: List[Dict[str, Any]] = []
            for suggestion in suggestions:
                created = conn.execute(insert_sql, {
                    "campaign_id": campaign_id,
                    "stage_name": stage_name,
                    "stage_round": stage_round,
                    "target_index": suggestion.get("fixed_context", {}).get("target_index"),
                    "target_volume_ul": suggestion.get("fixed_context", {}).get("target_volume_ul"),
                    "fixed_context": json.dumps(suggestion.get("fixed_context", {})),
                    "metadata_json": json.dumps(suggestion.get("metadata_json", {})),
                    "params": json.dumps(suggestion["params"]),
                    "suggestor_type": suggestion["suggestor_type"],
                    "result_requirements": json.dumps(suggestion["result_requirements"]),
                }).mappings().one()
                rows.append(dict(created))
            return rows

    def append_round_suggestions(
        self,
        campaign_id: int,
        stage_name: str,
        stage_round: int,
        suggestions: List[Dict[str, Any]],
        *,
        target_index: int | None = None,
    ) -> List[Dict[str, Any]]:
        """Append additional suggestions to an existing round.

        Unlike ``generate_round_if_missing`` this does not short-circuit when
        the round already has suggestions; it always inserts the provided
        specs. Used for conditional follow-up measurements (e.g. confirmation
        replicates) that are decided after the primary measurement closes.
        """
        insert_sql = text(
            """
            INSERT INTO suggestions (campaign_id, stage_name, stage_round, target_index, target_volume_ul, fixed_context, metadata_json, params, suggestor_type, result_requirements, status)
            VALUES (:campaign_id, :stage_name, :stage_round, :target_index, :target_volume_ul, CAST(:fixed_context AS jsonb), CAST(:metadata_json AS jsonb), CAST(:params AS jsonb), :suggestor_type, CAST(:result_requirements AS jsonb), 'available')
            RETURNING suggestion_id, target_index, target_volume_ul, fixed_context, metadata_json, params, suggestor_type, result_requirements, status
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(
                text("SELECT campaign_id FROM campaigns WHERE campaign_id = :campaign_id FOR UPDATE"),
                {"campaign_id": campaign_id},
            ).first()
            if not row:
                raise NotFoundError(f"Campaign {campaign_id} not found")
            rows: List[Dict[str, Any]] = []
            for suggestion in suggestions:
                fixed_context = suggestion.get("fixed_context", {})
                created = conn.execute(insert_sql, {
                    "campaign_id": campaign_id,
                    "stage_name": stage_name,
                    "stage_round": stage_round,
                    "target_index": fixed_context.get("target_index", target_index),
                    "target_volume_ul": fixed_context.get("target_volume_ul"),
                    "fixed_context": json.dumps(fixed_context),
                    "metadata_json": json.dumps(suggestion.get("metadata_json", {})),
                    "params": json.dumps(suggestion["params"]),
                    "suggestor_type": suggestion["suggestor_type"],
                    "result_requirements": json.dumps(suggestion["result_requirements"]),
                }).mappings().one()
                rows.append(dict(created))
            return rows

    def get_suggestion(self, suggestion_id: int) -> Dict[str, Any]:
        with self.engine.begin() as conn:
            row = conn.execute(text("SELECT * FROM suggestions WHERE suggestion_id = :suggestion_id"), {"suggestion_id": suggestion_id}).mappings().first()
            if not row:
                raise NotFoundError(f"Suggestion {suggestion_id} not found")
            return dict(row)

    def insert_raw_result(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        sql = text(
            """
            INSERT INTO raw_results (suggestion_id, metric, value, unit, replicate_index, payload_json, observed_at)
            VALUES (:suggestion_id, :metric, :value, :unit, :replicate_index, CAST(:payload_json AS jsonb), :observed_at)
            RETURNING *
            """
        )
        try:
            with self.engine.begin() as conn:
                row = conn.execute(sql, {
                    **payload,
                    "payload_json": json.dumps(payload.get("payload_json", {})),
                }).mappings().one()
                return dict(row)
        except IntegrityError as exc:
            raise ConflictError(
                "Raw result already exists for this suggestion_id, metric, and replicate_index"
            ) from exc

    def resolve_analysis_profile(self, *, device_id: int, liquid_id: int, input_metric: str) -> Dict[str, Any]:
        sql = text(
            """
            SELECT *,
                   CASE
                     WHEN device_id = :device_id AND liquid_id = :liquid_id THEN 1
                     WHEN liquid_id = :liquid_id AND device_id IS NULL THEN 2
                     WHEN device_id = :device_id AND liquid_id IS NULL THEN 3
                     WHEN device_id IS NULL AND liquid_id IS NULL THEN 4
                     ELSE 99
                   END AS match_rank
            FROM analysis_profiles
            WHERE is_active = TRUE
              AND input_metric = :input_metric
              AND (device_id = :device_id OR device_id IS NULL)
              AND (liquid_id = :liquid_id OR liquid_id IS NULL)
            ORDER BY match_rank, priority, analysis_profile_id
            LIMIT 1
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(sql, {"device_id": device_id, "liquid_id": liquid_id, "input_metric": input_metric}).mappings().first()
            if not row:
                raise NotFoundError(f"No analysis profile for metric={input_metric}")
            return dict(row)

    def insert_analyzed_results(self, raw_result_id: int, suggestion_id: int, observed_at, analysis_method: str, outputs: List[Dict[str, Any]], replicate_index: int) -> List[Dict[str, Any]]:
        sql = text(
            """
            INSERT INTO analyzed_results (raw_result_id, suggestion_id, metric, value, unit, analysis_method, accepted, observed_at, replicate_index)
            VALUES (:raw_result_id, :suggestion_id, :metric, :value, :unit, :analysis_method, TRUE, :observed_at, :replicate_index)
            ON CONFLICT (raw_result_id, metric, analysis_method) DO UPDATE
              SET value = EXCLUDED.value,
                  unit = EXCLUDED.unit,
                  accepted = EXCLUDED.accepted,
                  observed_at = EXCLUDED.observed_at,
                  replicate_index = EXCLUDED.replicate_index
            RETURNING *
            """
        )
        rows = []
        with self.engine.begin() as conn:
            for output in outputs:
                row = conn.execute(sql, {
                    "raw_result_id": raw_result_id,
                    "suggestion_id": suggestion_id,
                    "metric": output["metric"],
                    "value": output["value"],
                    "unit": output.get("unit"),
                    "analysis_method": analysis_method,
                    "observed_at": observed_at,
                    "replicate_index": replicate_index,
                }).mappings().one()
                rows.append(dict(row))
        return rows

    def list_raw_results(self, suggestion_id: int) -> List[Dict[str, Any]]:
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(text("SELECT * FROM raw_results WHERE suggestion_id = :suggestion_id ORDER BY raw_result_id"), {"suggestion_id": suggestion_id}).mappings().all()]

    def list_analyzed_results(self, suggestion_id: int) -> List[Dict[str, Any]]:
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(text("SELECT * FROM analyzed_results WHERE suggestion_id = :suggestion_id ORDER BY analyzed_result_id"), {"suggestion_id": suggestion_id}).mappings().all()]

    def close_suggestion(self, suggestion_id: int) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("UPDATE suggestions SET status = 'closed', closed_at = now() WHERE suggestion_id = :suggestion_id"), {"suggestion_id": suggestion_id})

    def update_suggestion_metadata(self, suggestion_id: int, metadata_json: Dict[str, Any]) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE suggestions
                    SET metadata_json = CAST(:metadata_json AS jsonb)
                    WHERE suggestion_id = :suggestion_id
                    """
                ),
                {
                    "suggestion_id": suggestion_id,
                    "metadata_json": json.dumps(_json_safe(metadata_json)),
                },
            )

    def list_campaign_suggestions(
        self,
        campaign_id: int,
        *,
        stage_name: str | None = None,
        stage_round: int | None = None,
        status: str | None = None,
        target_index: int | None = None,
    ) -> List[Dict[str, Any]]:
        conditions = ["campaign_id = :campaign_id"]
        params: Dict[str, Any] = {"campaign_id": campaign_id}
        if stage_name is not None:
            conditions.append("stage_name = :stage_name")
            params["stage_name"] = stage_name
        if stage_round is not None:
            conditions.append("stage_round = :stage_round")
            params["stage_round"] = stage_round
        if target_index is not None:
            conditions.append("target_index = :target_index")
            params["target_index"] = target_index
        if status is not None:
            conditions.append("status = :status")
            params["status"] = status
        sql = text(
            f"""
            WITH filtered AS (
              SELECT *
              FROM suggestions
              WHERE {' AND '.join(conditions)}
            ),
            raw_result_groups AS (
              SELECT
                r.suggestion_id,
                jsonb_agg(to_jsonb(r) ORDER BY r.raw_result_id) AS raw_results
              FROM raw_results r
              JOIN filtered f ON f.suggestion_id = r.suggestion_id
              GROUP BY r.suggestion_id
            ),
            analyzed_result_groups AS (
              SELECT
                a.suggestion_id,
                jsonb_agg(to_jsonb(a) ORDER BY a.analyzed_result_id) AS analyzed_results
              FROM analyzed_results a
              JOIN filtered f ON f.suggestion_id = a.suggestion_id
              GROUP BY a.suggestion_id
            )
            SELECT
              f.suggestion_id,
              f.campaign_id,
              f.stage_name,
              f.stage_round,
              f.target_index,
              f.target_volume_ul,
              f.fixed_context,
              f.metadata_json,
              f.params,
              f.suggestor_type,
              f.result_requirements,
              f.status,
              f.created_at,
              f.closed_at,
              COALESCE(raw_result_groups.raw_results, '[]'::jsonb) AS raw_results,
              COALESCE(analyzed_result_groups.analyzed_results, '[]'::jsonb) AS analyzed_results
            FROM filtered f
            LEFT JOIN raw_result_groups ON raw_result_groups.suggestion_id = f.suggestion_id
            LEFT JOIN analyzed_result_groups ON analyzed_result_groups.suggestion_id = f.suggestion_id
            ORDER BY f.suggestion_id
            """
        )
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(sql, params).mappings().all()]

    def update_campaign_progress(
        self,
        campaign_id: int,
        *,
        status: str | None = None,
        current_stage_name: str | None = None,
        current_stage_round: int | None = None,
        state_json: Dict[str, Any] | None = None,
        metadata_json: Dict[str, Any] | None = None,
        completed: bool = False,
    ) -> None:
        assignments = []
        params: Dict[str, Any] = {"campaign_id": campaign_id}
        if status is not None:
            assignments.append("status = :status")
            params["status"] = status
        if current_stage_name is not None:
            assignments.append("current_stage_name = :current_stage_name")
            params["current_stage_name"] = current_stage_name
        if current_stage_round is not None:
            assignments.append("current_stage_round = :current_stage_round")
            params["current_stage_round"] = current_stage_round
        if state_json is not None:
            assignments.append("state_json = CAST(:state_json AS jsonb)")
            params["state_json"] = json.dumps(_json_safe(state_json))
        if metadata_json is not None:
            assignments.append("metadata_json = CAST(:metadata_json AS jsonb)")
            params["metadata_json"] = json.dumps(_json_safe(metadata_json))
        if completed:
            assignments.append("completed_at = now()")
        if not assignments:
            return
        sql = text(f"UPDATE campaigns SET {', '.join(assignments)} WHERE campaign_id = :campaign_id")
        with self.engine.begin() as conn:
            conn.execute(sql, params)

    def complete_campaign(self, campaign_id: int, state_json: Dict[str, Any]) -> None:
        self.update_campaign_progress(campaign_id, status="completed", state_json=state_json, completed=True)

    def update_campaign_metadata(self, campaign_id: int, metadata_json: Dict[str, Any]) -> None:
        self.update_campaign_progress(campaign_id, metadata_json=metadata_json)
