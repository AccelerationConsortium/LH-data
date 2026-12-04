from __future__ import annotations

import json
from decimal import Decimal
from typing import Any, Dict, Iterable, Sequence

from sqlalchemy import text

from .db import create_legacy_pg_engine, create_pg_engine
from .errors import ConflictError, NotFoundError


def _json_safe(value: Any):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


def _parse_well_code(value: str) -> tuple[str, int]:
    token = (value or "").strip().upper()
    if len(token) < 2 or not token[0].isalpha() or not token[1:].isdigit():
        raise ValueError(f"Invalid well code '{value}'")
    return token[0], int(token[1:])


def _row_label(value: str) -> str:
    return _parse_well_code(f"{value}1")[0]


def _positions(layout_name: str) -> list[tuple[str, int]]:
    from plate_layouts import well_positions

    return well_positions(layout_name)


class DeckControlRepository:
    def __init__(self, engine=None, deck_engine=None):
        self.engine = engine or create_pg_engine()
        self.deck_engine = deck_engine or create_legacy_pg_engine()
        self.ensure_deck_tables()

    def ensure_deck_tables(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("CREATE TABLE IF NOT EXISTS deck_action_log (action_id BIGSERIAL PRIMARY KEY, suggestion_device_id BIGINT NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE, kind TEXT NOT NULL, status TEXT NOT NULL, summary TEXT NOT NULL, detail TEXT, actor TEXT, request_json JSONB NOT NULL DEFAULT '{}'::jsonb, result_json JSONB NOT NULL DEFAULT '{}'::jsonb, requested_at TIMESTAMPTZ NOT NULL DEFAULT now(), completed_at TIMESTAMPTZ)"))

    def list_suggestion_devices(self) -> list[dict[str, Any]]:
        with self.engine.begin() as conn:
            return [dict(row) for row in conn.execute(text("SELECT * FROM devices ORDER BY device_id")).mappings().all()]

    def get_suggestion_device(self, suggestion_device_id: int) -> dict[str, Any]:
        with self.engine.begin() as conn:
            row = conn.execute(text("SELECT * FROM devices WHERE device_id = :device_id"), {"device_id": suggestion_device_id}).mappings().first()
        if not row:
            raise NotFoundError(f"Device {suggestion_device_id} not found")
        return dict(row)

    def record_action(self, suggestion_device_id: int, *, kind: str, status: str, summary: str, detail: str | None = None, actor: str | None = None, request_json: dict[str, Any] | None = None, result_json: dict[str, Any] | None = None) -> dict[str, Any]:
        with self.engine.begin() as conn:
            row = conn.execute(text("INSERT INTO deck_action_log (suggestion_device_id, kind, status, summary, detail, actor, request_json, result_json, completed_at) VALUES (:suggestion_device_id, :kind, :status, :summary, :detail, :actor, CAST(:request_json AS jsonb), CAST(:result_json AS jsonb), now()) RETURNING *"), {"suggestion_device_id": suggestion_device_id, "kind": kind, "status": status, "summary": summary, "detail": detail, "actor": actor, "request_json": json.dumps(_json_safe(request_json or {})), "result_json": json.dumps(_json_safe(result_json or {}))}).mappings().one()
        return dict(row)

    def list_recent_actions(self, suggestion_device_id: int, limit: int = 20) -> list[dict[str, Any]]:
        with self.engine.begin() as conn:
            rows = conn.execute(text("SELECT * FROM deck_action_log WHERE suggestion_device_id = :device_id ORDER BY action_id DESC LIMIT :limit"), {"device_id": suggestion_device_id, "limit": limit}).mappings().all()
        return [dict(row) for row in rows]

    def get_action(self, suggestion_device_id: int, action_id: int) -> dict[str, Any]:
        with self.engine.begin() as conn:
            row = conn.execute(text("SELECT * FROM deck_action_log WHERE suggestion_device_id = :device_id AND action_id = :action_id"), {"device_id": suggestion_device_id, "action_id": action_id}).mappings().first()
        if not row:
            raise NotFoundError(f"Deck action {action_id} not found")
        return dict(row)

    def resolve_legacy_identity(self, suggestion_device: dict[str, Any]) -> dict[str, Any]:
        serial_number = suggestion_device.get("serial_number")
        if not serial_number:
            return {"link_status": "serial_missing", "legacy_device_id": None}
        try:
            with self.deck_engine.begin() as conn:
                schema_state = conn.execute(text("SELECT to_regclass('opt.devices') AS opt_devices, to_regclass('lh.deck_locations') AS deck_locations, to_regclass('lh.plates') AS plates, to_regclass('lh.wells') AS wells, to_regclass('lh.tip_racks') AS tip_racks, to_regclass('lh.tips') AS tips")).mappings().one()
                if not all(schema_state.values()):
                    return {"link_status": "schema_unavailable", "legacy_device_id": None}
                legacy_device_id = conn.execute(text("SELECT device_id FROM opt.devices WHERE serial_number = :serial_number"), {"serial_number": serial_number}).scalar_one_or_none()
        except Exception:
            return {"link_status": "schema_unavailable", "legacy_device_id": None}
        return {"link_status": "linked", "legacy_device_id": int(legacy_device_id)} if legacy_device_id is not None else {"link_status": "legacy_device_missing", "legacy_device_id": None}

    def ensure_deck_location(self, legacy_device_id: int, location_code: str) -> None:
        with self.deck_engine.begin() as conn:
            conn.execute(text("INSERT INTO lh.deck_locations (device_id, location_code) VALUES (:device_id, :location_code) ON CONFLICT (device_id, location_code) DO NOTHING"), {"device_id": legacy_device_id, "location_code": location_code})

    def delete_deck_location(self, legacy_device_id: int, location_code: str) -> None:
        with self.deck_engine.begin() as conn:
            result = conn.execute(text("DELETE FROM lh.deck_locations WHERE device_id = :device_id AND location_code = :location_code"), {"device_id": legacy_device_id, "location_code": location_code})
        if result.rowcount == 0:
            raise NotFoundError(f"Deck location {location_code} not found")

    def _occupied_by_other(self, conn, *, legacy_device_id: int, location_code: str, plate_id: int | None = None, tip_rack_id: int | None = None) -> bool:
        plate_clause = "AND plate_id <> :plate_id" if plate_id is not None else ""
        rack_clause = "AND tip_rack_id <> :tip_rack_id" if tip_rack_id is not None else ""
        plate_found = conn.execute(text(f"SELECT 1 FROM lh.plates WHERE device_id = :device_id AND deck_location = :location_code {plate_clause} LIMIT 1"), {"device_id": legacy_device_id, "location_code": location_code, "plate_id": plate_id}).first()
        rack_found = conn.execute(text(f"SELECT 1 FROM lh.tip_racks WHERE device_id = :device_id AND deck_location = :location_code {rack_clause} LIMIT 1"), {"device_id": legacy_device_id, "location_code": location_code, "tip_rack_id": tip_rack_id}).first()
        return bool(plate_found or rack_found)

    def _require_plate(self, legacy_device_id: int, plate_id: int) -> None:
        with self.deck_engine.begin() as conn:
            row = conn.execute(text("SELECT 1 FROM lh.plates WHERE plate_id = :plate_id AND device_id = :device_id"), {"plate_id": plate_id, "device_id": legacy_device_id}).first()
        if not row:
            raise NotFoundError(f"Plate {plate_id} not found")

    def _require_tip_rack(self, legacy_device_id: int, tip_rack_id: int) -> None:
        with self.deck_engine.begin() as conn:
            row = conn.execute(text("SELECT 1 FROM lh.tip_racks WHERE tip_rack_id = :tip_rack_id AND device_id = :device_id"), {"tip_rack_id": tip_rack_id, "device_id": legacy_device_id}).first()
        if not row:
            raise NotFoundError(f"Tip rack {tip_rack_id} not found")

    def list_deck_locations(self, legacy_device_id: int) -> list[dict[str, Any]]:
        with self.deck_engine.begin() as conn:
            rows = conn.execute(text("SELECT location_code FROM lh.deck_locations WHERE device_id = :device_id ORDER BY location_code"), {"device_id": legacy_device_id}).mappings().all()
        return [dict(row) for row in rows]

    def list_plates(self, legacy_device_id: int) -> list[dict[str, Any]]:
        with self.deck_engine.begin() as conn:
            rows = conn.execute(text("SELECT p.plate_id, p.device_id, p.barcode, p.deck_location, p.created_at, COUNT(w.plate_id) AS well_count, COALESCE(SUM(CASE WHEN COALESCE(w.volume, 0) = 0 THEN 1 ELSE 0 END), 0) AS empty_well_count, COALESCE(SUM(CASE WHEN COALESCE(w.is_stock, FALSE) THEN 1 ELSE 0 END), 0) AS stock_well_count, COALESCE(SUM(COALESCE(w.volume, 0)), 0) AS total_volume_ul FROM lh.plates p LEFT JOIN lh.wells w ON w.plate_id = p.plate_id WHERE p.device_id = :device_id GROUP BY p.plate_id, p.device_id, p.barcode, p.deck_location, p.created_at ORDER BY p.deck_location, p.plate_id"), {"device_id": legacy_device_id}).mappings().all()
        return [dict(row) for row in rows]

    def get_plate(self, legacy_device_id: int, plate_id: int) -> dict[str, Any]:
        with self.deck_engine.begin() as conn:
            row = conn.execute(text("SELECT p.plate_id, p.device_id, p.barcode, p.deck_location, p.created_at, COUNT(w.plate_id) AS well_count, COALESCE(SUM(CASE WHEN COALESCE(w.volume, 0) = 0 THEN 1 ELSE 0 END), 0) AS empty_well_count, COALESCE(SUM(CASE WHEN COALESCE(w.is_stock, FALSE) THEN 1 ELSE 0 END), 0) AS stock_well_count, COALESCE(SUM(COALESCE(w.volume, 0)), 0) AS total_volume_ul FROM lh.plates p LEFT JOIN lh.wells w ON w.plate_id = p.plate_id WHERE p.device_id = :device_id AND p.plate_id = :plate_id GROUP BY p.plate_id, p.device_id, p.barcode, p.deck_location, p.created_at"), {"device_id": legacy_device_id, "plate_id": plate_id}).mappings().first()
        if not row:
            raise NotFoundError(f"Plate {plate_id} not found")
        return dict(row)

    def list_wells(self, legacy_device_id: int, *, plate_id: int | None = None, absorbance_only: bool = False) -> list[dict[str, Any]]:
        conditions = ["p.device_id = :device_id"]
        params: dict[str, Any] = {"device_id": legacy_device_id}
        if plate_id is not None:
            conditions.append("w.plate_id = :plate_id")
            params["plate_id"] = plate_id
        if absorbance_only:
            conditions.append("w.absorbance IS NOT NULL")
        with self.deck_engine.begin() as conn:
            rows = conn.execute(text(f"SELECT w.plate_id, p.device_id, p.deck_location, p.barcode, w.pos_y, w.pos_x, w.volume, w.is_stock, w.absorbance FROM lh.wells w JOIN lh.plates p ON p.plate_id = w.plate_id WHERE {' AND '.join(conditions)} ORDER BY p.deck_location, w.plate_id, w.pos_y, w.pos_x"), params).mappings().all()
        return [{**dict(row), "well_name": f"{row['pos_y']}{row['pos_x']}", "volume_ul": float(row["volume"] or 0)} for row in rows]

    def list_tip_racks(self, legacy_device_id: int) -> list[dict[str, Any]]:
        with self.deck_engine.begin() as conn:
            rows = conn.execute(text("SELECT tr.tip_rack_id, tr.device_id, tr.deck_location, tr.rack_type, tr.created_at, COUNT(t.tip_rack_id) AS tip_count, COALESCE(SUM(CASE WHEN COALESCE(t.used, FALSE) THEN 1 ELSE 0 END), 0) AS used_tip_count FROM lh.tip_racks tr LEFT JOIN lh.tips t ON t.tip_rack_id = tr.tip_rack_id WHERE tr.device_id = :device_id GROUP BY tr.tip_rack_id, tr.device_id, tr.deck_location, tr.rack_type, tr.created_at ORDER BY tr.deck_location, tr.tip_rack_id"), {"device_id": legacy_device_id}).mappings().all()
        return [dict(row) for row in rows]

    def get_tip_rack(self, legacy_device_id: int, tip_rack_id: int) -> dict[str, Any]:
        with self.deck_engine.begin() as conn:
            row = conn.execute(text("SELECT tr.tip_rack_id, tr.device_id, tr.deck_location, tr.rack_type, tr.created_at, COUNT(t.tip_rack_id) AS tip_count, COALESCE(SUM(CASE WHEN COALESCE(t.used, FALSE) THEN 1 ELSE 0 END), 0) AS used_tip_count FROM lh.tip_racks tr LEFT JOIN lh.tips t ON t.tip_rack_id = tr.tip_rack_id WHERE tr.device_id = :device_id AND tr.tip_rack_id = :tip_rack_id GROUP BY tr.tip_rack_id, tr.device_id, tr.deck_location, tr.rack_type, tr.created_at"), {"device_id": legacy_device_id, "tip_rack_id": tip_rack_id}).mappings().first()
        if not row:
            raise NotFoundError(f"Tip rack {tip_rack_id} not found")
        return dict(row)

    def list_tips(self, legacy_device_id: int, *, tip_rack_id: int | None = None) -> list[dict[str, Any]]:
        conditions = ["tr.device_id = :device_id"]
        params: dict[str, Any] = {"device_id": legacy_device_id}
        if tip_rack_id is not None:
            conditions.append("t.tip_rack_id = :tip_rack_id")
            params["tip_rack_id"] = tip_rack_id
        with self.deck_engine.begin() as conn:
            rows = conn.execute(text(f"SELECT t.tip_rack_id, tr.device_id, tr.deck_location, t.pos_y, t.pos_x, t.used FROM lh.tips t JOIN lh.tip_racks tr ON tr.tip_rack_id = t.tip_rack_id WHERE {' AND '.join(conditions)} ORDER BY tr.deck_location, t.tip_rack_id, t.pos_y, t.pos_x"), params).mappings().all()
        return [{**dict(row), "tip_name": f"{row['pos_y']}{row['pos_x']}"} for row in rows]

    def create_plate(self, legacy_device_id: int, *, deck_location: str, barcode: str | None, layout_name: str, initial_volume_ul: float, is_stock: bool, filled_wells: Sequence[str] | None) -> dict[str, Any]:
        positions = _positions(layout_name)
        selected = {_parse_well_code(code) for code in (filled_wells or [])} or set(positions)
        unknown = sorted(selected - set(positions))
        if unknown:
            raise ValueError(f"filled_wells contains positions outside layout: {unknown}")
        with self.deck_engine.begin() as conn:
            location_code = deck_location.strip().upper()
            self.ensure_deck_location(legacy_device_id, location_code)
            if self._occupied_by_other(conn, legacy_device_id=legacy_device_id, location_code=location_code):
                raise ConflictError(f"Deck location {location_code} is already occupied")
            plate_id = conn.execute(text("INSERT INTO lh.plates (device_id, barcode, deck_location) VALUES (:device_id, :barcode, :deck_location) RETURNING plate_id"), {"device_id": legacy_device_id, "barcode": barcode, "deck_location": location_code}).scalar_one()
            for pos_y, pos_x in positions:
                conn.execute(text("INSERT INTO lh.wells (plate_id, pos_y, pos_x, volume, is_stock, absorbance) VALUES (:plate_id, :pos_y, :pos_x, :volume, :is_stock, NULL)"), {"plate_id": plate_id, "pos_y": pos_y, "pos_x": pos_x, "volume": float(initial_volume_ul) if (pos_y, pos_x) in selected else 0.0, "is_stock": bool(is_stock) if (pos_y, pos_x) in selected else False})
        return {"plate_id": int(plate_id)}

    def update_plate(self, legacy_device_id: int, plate_id: int, *, barcode: str | None = None, deck_location: str | None = None) -> None:
        self._require_plate(legacy_device_id, plate_id)
        assignments = []
        params: dict[str, Any] = {"plate_id": plate_id, "device_id": legacy_device_id}
        with self.deck_engine.begin() as conn:
            if deck_location is not None:
                location_code = deck_location.strip().upper()
                self.ensure_deck_location(legacy_device_id, location_code)
                if self._occupied_by_other(conn, legacy_device_id=legacy_device_id, location_code=location_code, plate_id=plate_id):
                    raise ConflictError(f"Deck location {location_code} is already occupied")
                assignments.append("deck_location = :deck_location")
                params["deck_location"] = location_code
            if barcode is not None:
                assignments.append("barcode = :barcode")
                params["barcode"] = barcode
            if assignments:
                conn.execute(text(f"UPDATE lh.plates SET {', '.join(assignments)} WHERE plate_id = :plate_id AND device_id = :device_id"), params)

    def delete_plate(self, legacy_device_id: int, plate_id: int) -> None:
        self._require_plate(legacy_device_id, plate_id)
        with self.deck_engine.begin() as conn:
            conn.execute(text("DELETE FROM lh.plates WHERE plate_id = :plate_id AND device_id = :device_id"), {"plate_id": plate_id, "device_id": legacy_device_id})

    def move_plate(self, legacy_device_id: int, plate_id: int, location_code: str) -> None:
        self.update_plate(legacy_device_id, plate_id, deck_location=location_code)

    def remove_plate(self, legacy_device_id: int, plate_id: int) -> None:
        self.delete_plate(legacy_device_id, plate_id)

    def get_deck_snapshot(self, legacy_device_id: int) -> dict[str, Any]:
        sql = """
            WITH location_codes AS (
              SELECT location_code FROM lh.deck_locations WHERE device_id = :device_id
              UNION
              SELECT deck_location FROM lh.plates WHERE device_id = :device_id
              UNION
              SELECT deck_location FROM lh.tip_racks WHERE device_id = :device_id
            ),
            plate_stats AS (
              SELECT p.deck_location AS location_code, COUNT(DISTINCT p.plate_id) AS plate_count, MAX(p.plate_id) AS plate_id, MAX(p.barcode) AS barcode,
                     COUNT(w.plate_id) AS well_count,
                     COALESCE(SUM(CASE WHEN COALESCE(w.volume, 0) = 0 THEN 1 ELSE 0 END), 0) AS empty_well_count,
                     COALESCE(SUM(CASE WHEN COALESCE(w.is_stock, FALSE) THEN 1 ELSE 0 END), 0) AS stock_well_count,
                     COALESCE(SUM(COALESCE(w.volume, 0)), 0) AS total_volume_ul
              FROM lh.plates p
              LEFT JOIN lh.wells w ON w.plate_id = p.plate_id
              WHERE p.device_id = :device_id
              GROUP BY p.deck_location
            ),
            tip_stats AS (
              SELECT tr.deck_location AS location_code, COUNT(DISTINCT tr.tip_rack_id) AS tip_rack_count, MAX(tr.tip_rack_id) AS tip_rack_id, MAX(tr.rack_type) AS rack_type,
                     COUNT(t.tip_rack_id) AS tip_count,
                     COALESCE(SUM(CASE WHEN COALESCE(t.used, FALSE) THEN 1 ELSE 0 END), 0) AS used_tip_count
              FROM lh.tip_racks tr
              LEFT JOIN lh.tips t ON t.tip_rack_id = tr.tip_rack_id
              WHERE tr.device_id = :device_id
              GROUP BY tr.deck_location
            )
            SELECT lc.location_code, COALESCE(ps.plate_count, 0) AS plate_count, ps.plate_id, ps.barcode,
                   COALESCE(ps.well_count, 0) AS well_count, COALESCE(ps.empty_well_count, 0) AS empty_well_count,
                   COALESCE(ps.stock_well_count, 0) AS stock_well_count, COALESCE(ps.total_volume_ul, 0) AS total_volume_ul,
                   COALESCE(ts.tip_rack_count, 0) AS tip_rack_count, ts.tip_rack_id, ts.rack_type,
                   COALESCE(ts.tip_count, 0) AS tip_count, COALESCE(ts.used_tip_count, 0) AS used_tip_count
            FROM location_codes lc
            LEFT JOIN plate_stats ps ON ps.location_code = lc.location_code
            LEFT JOIN tip_stats ts ON ts.location_code = lc.location_code
            ORDER BY lc.location_code
        """
        with self.deck_engine.begin() as conn:
            rows = conn.execute(text(sql), {"device_id": legacy_device_id}).mappings().all()
        locations = []
        for row in rows:
            plate_count = int(row["plate_count"] or 0)
            tip_rack_count = int(row["tip_rack_count"] or 0)
            occupancy_type = "conflict" if plate_count and tip_rack_count else "plate" if plate_count else "tip_rack" if tip_rack_count else "empty"
            locations.append({"location_code": row["location_code"], "occupancy_type": occupancy_type, "plate_count": plate_count, "plate_id": row["plate_id"], "barcode": row["barcode"], "well_count": int(row["well_count"] or 0), "empty_well_count": int(row["empty_well_count"] or 0), "stock_well_count": int(row["stock_well_count"] or 0), "total_volume_ul": float(row["total_volume_ul"] or 0), "tip_rack_count": tip_rack_count, "tip_rack_id": row["tip_rack_id"], "rack_type": row["rack_type"], "tip_count": int(row["tip_count"] or 0), "used_tip_count": int(row["used_tip_count"] or 0)})
        return {"locations_total": len(locations), "locations_occupied": sum(1 for item in locations if item["occupancy_type"] != "empty"), "plates_total": sum(item["plate_count"] for item in locations), "tip_racks_total": sum(item["tip_rack_count"] for item in locations), "wells_total": sum(item["well_count"] for item in locations), "wells_empty": sum(item["empty_well_count"] for item in locations), "stock_wells": sum(item["stock_well_count"] for item in locations), "total_volume_ul": float(sum(item["total_volume_ul"] for item in locations)), "tips_total": sum(item["tip_count"] for item in locations), "tips_used": sum(item["used_tip_count"] for item in locations), "locations": locations}

    def bulk_upsert_wells(self, legacy_device_id: int, items: Iterable[dict[str, Any]]) -> None:
        with self.deck_engine.begin() as conn:
            for item in items:
                plate_id = int(item["plate_id"])
                self._require_plate(legacy_device_id, plate_id)
                conn.execute(text("INSERT INTO lh.wells (plate_id, pos_y, pos_x, volume, is_stock, absorbance) VALUES (:plate_id, :pos_y, :pos_x, :volume, :is_stock, :absorbance) ON CONFLICT (plate_id, pos_x, pos_y) DO UPDATE SET volume = EXCLUDED.volume, is_stock = EXCLUDED.is_stock, absorbance = EXCLUDED.absorbance"), {"plate_id": plate_id, "pos_y": _row_label(item["pos_y"]), "pos_x": int(item["pos_x"]), "volume": float(item.get("volume_ul", 0.0) or 0.0), "is_stock": bool(item.get("is_stock", False)), "absorbance": item.get("absorbance")})

    def update_plate_absorbance(self, legacy_device_id: int, plate_id: int, items: Iterable[dict[str, Any]]) -> None:
        self._require_plate(legacy_device_id, plate_id)
        with self.deck_engine.begin() as conn:
            for item in items:
                conn.execute(text("UPDATE lh.wells SET absorbance = :absorbance WHERE plate_id = :plate_id AND pos_y = :pos_y AND pos_x = :pos_x"), {"plate_id": plate_id, "pos_y": _row_label(item["pos_y"]), "pos_x": int(item["pos_x"]), "absorbance": item.get("absorbance")})

    def create_tip_rack(self, legacy_device_id: int, *, deck_location: str, rack_type: str | None, layout_name: str) -> dict[str, Any]:
        positions = _positions(layout_name)
        with self.deck_engine.begin() as conn:
            location_code = deck_location.strip().upper()
            self.ensure_deck_location(legacy_device_id, location_code)
            if self._occupied_by_other(conn, legacy_device_id=legacy_device_id, location_code=location_code):
                raise ConflictError(f"Deck location {location_code} is already occupied")
            tip_rack_id = conn.execute(text("INSERT INTO lh.tip_racks (device_id, deck_location, rack_type) VALUES (:device_id, :deck_location, :rack_type) RETURNING tip_rack_id"), {"device_id": legacy_device_id, "deck_location": location_code, "rack_type": rack_type}).scalar_one()
            for pos_y, pos_x in positions:
                conn.execute(text("INSERT INTO lh.tips (tip_rack_id, pos_y, pos_x, used) VALUES (:tip_rack_id, :pos_y, :pos_x, FALSE)"), {"tip_rack_id": tip_rack_id, "pos_y": pos_y, "pos_x": pos_x})
        return {"tip_rack_id": int(tip_rack_id)}

    def update_tip_rack(self, legacy_device_id: int, tip_rack_id: int, *, deck_location: str | None = None, rack_type: str | None = None) -> None:
        self._require_tip_rack(legacy_device_id, tip_rack_id)
        assignments = []
        params: dict[str, Any] = {"tip_rack_id": tip_rack_id, "device_id": legacy_device_id}
        with self.deck_engine.begin() as conn:
            if deck_location is not None:
                destination = deck_location.strip().upper()
                self.ensure_deck_location(legacy_device_id, destination)
                if self._occupied_by_other(conn, legacy_device_id=legacy_device_id, location_code=destination, tip_rack_id=tip_rack_id):
                    raise ConflictError(f"Deck location {destination} is already occupied")
                assignments.append("deck_location = :deck_location")
                params["deck_location"] = destination
            if rack_type is not None:
                assignments.append("rack_type = :rack_type")
                params["rack_type"] = rack_type
            if assignments:
                conn.execute(text(f"UPDATE lh.tip_racks SET {', '.join(assignments)} WHERE tip_rack_id = :tip_rack_id AND device_id = :device_id"), params)

    def move_tip_rack(self, legacy_device_id: int, tip_rack_id: int, location_code: str) -> None:
        self.update_tip_rack(legacy_device_id, tip_rack_id, deck_location=location_code)

    def remove_tip_rack(self, legacy_device_id: int, tip_rack_id: int) -> None:
        self._require_tip_rack(legacy_device_id, tip_rack_id)
        with self.deck_engine.begin() as conn:
            conn.execute(text("DELETE FROM lh.tip_racks WHERE tip_rack_id = :tip_rack_id AND device_id = :device_id"), {"tip_rack_id": tip_rack_id, "device_id": legacy_device_id})

    def bulk_update_wells(self, legacy_device_id: int, plate_id: int, updates: Iterable[dict[str, Any]]) -> int:
        self._require_plate(legacy_device_id, plate_id)
        updated = 0
        with self.deck_engine.begin() as conn:
            for item in updates:
                pos_y = item.get("pos_y")
                pos_x = item.get("pos_x")
                if item.get("well_code"):
                    pos_y, pos_x = _parse_well_code(item["well_code"])
                if pos_y is None or pos_x is None:
                    raise ValueError("Each well update requires pos_y/pos_x or well_code")
                params: Dict[str, Any] = {"plate_id": plate_id, "pos_y": str(pos_y).upper(), "pos_x": int(pos_x)}
                assignments = []
                if item.get("volume_ul") is not None:
                    assignments.append("volume = :volume")
                    params["volume"] = float(item["volume_ul"])
                if item.get("is_stock") is not None:
                    assignments.append("is_stock = :is_stock")
                    params["is_stock"] = bool(item["is_stock"])
                if "absorbance" in item:
                    assignments.append("absorbance = :absorbance")
                    params["absorbance"] = item.get("absorbance")
                if not assignments:
                    continue
                result = conn.execute(text(f"UPDATE lh.wells SET {', '.join(assignments)} WHERE plate_id = :plate_id AND pos_y = :pos_y AND pos_x = :pos_x"), params)
                updated += result.rowcount or 0
        return updated

    def update_well(self, legacy_device_id: int, plate_id: int, update: dict[str, Any]) -> None:
        updated = self.bulk_update_wells(legacy_device_id, plate_id, [update])
        if updated == 0:
            target = update.get("well_code") or f"{str(update.get('pos_y') or '').upper()}{update.get('pos_x') or ''}"
            raise NotFoundError(f"Well {target} not found")

    def bulk_update_tips(self, legacy_device_id: int, tip_rack_id: int, updates: Iterable[dict[str, Any]]) -> int:
        self._require_tip_rack(legacy_device_id, tip_rack_id)
        updated = 0
        with self.deck_engine.begin() as conn:
            for item in updates:
                pos_y = item.get("pos_y")
                pos_x = item.get("pos_x")
                if item.get("tip_code"):
                    pos_y, pos_x = _parse_well_code(item["tip_code"])
                if pos_y is None or pos_x is None:
                    raise ValueError("Each tip update requires pos_y/pos_x or tip_code")
                result = conn.execute(text("UPDATE lh.tips SET used = :used WHERE tip_rack_id = :tip_rack_id AND pos_y = :pos_y AND pos_x = :pos_x"), {"tip_rack_id": tip_rack_id, "pos_y": str(pos_y).upper(), "pos_x": int(pos_x), "used": bool(item["used"])})
                updated += result.rowcount or 0
        return updated

    def update_tip(self, legacy_device_id: int, tip_rack_id: int, update: dict[str, Any]) -> None:
        updated = self.bulk_update_tips(legacy_device_id, tip_rack_id, [update])
        if updated == 0:
            target = update.get("tip_code") or f"{str(update.get('pos_y') or '').upper()}{update.get('pos_x') or ''}"
            raise NotFoundError(f"Tip {target} not found")
