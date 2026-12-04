from __future__ import annotations

from datetime import datetime
from typing import Any

from .deck_repository import DeckControlRepository
from .errors import ConflictError

DEFAULT_LH_LOCATIONS = [
    f"{row}{col}"
    for row in ("A", "B", "E")
    for col in range(1, 6)
]


def _infer_layout_name(rows: list[dict[str, Any]], code_key: str) -> str:
    from plate_layouts import infer_layout_from_codes

    return infer_layout_from_codes(rows, code_key)

class DeckControlService:
    def __init__(self, repository: DeckControlRepository | None = None):
        self.repository = repository or DeckControlRepository()

    def _serialize_action(self, row: dict[str, Any]) -> dict[str, Any]:
        return {"action_id": row["action_id"], "kind": row["kind"], "status": row["status"], "summary": row["summary"], "detail": row.get("detail"), "actor": row.get("actor"), "request_json": dict(row.get("request_json") or {}), "result_json": dict(row.get("result_json") or {}), "requested_at": row["requested_at"], "completed_at": row.get("completed_at")}

    def _linked_identity(self, device: dict[str, Any]) -> dict[str, Any]:
        legacy = self.repository.resolve_legacy_identity(device)
        return {"device_id": int(device["device_id"]), "name": device["name"], "serial_number": device.get("serial_number"), "model": device.get("model"), "link_status": legacy["link_status"], "legacy_device_id": legacy.get("legacy_device_id"), "updated_at": device.get("updated_at")}

    def _expected_locations(self, device: dict[str, Any]) -> list[str]:
        metadata = dict(device.get("metadata_json") or {})
        configured = metadata.get("deck_locations")
        if isinstance(configured, list) and configured:
            return [str(item).strip().upper() for item in configured if str(item).strip()]
        return list(DEFAULT_LH_LOCATIONS)

    def _merge_expected_locations(self, summary: dict[str, Any], expected_locations: list[str]) -> dict[str, Any]:
        known = {item["location_code"]: dict(item) for item in summary["locations"]}
        for location_code in expected_locations:
            known.setdefault(
                location_code,
                {
                    "location_code": location_code,
                    "occupancy_type": "empty",
                    "plate_count": 0,
                    "plate_id": None,
                    "barcode": None,
                    "well_count": 0,
                    "empty_well_count": 0,
                    "stock_well_count": 0,
                    "total_volume_ul": 0.0,
                    "tip_rack_count": 0,
                    "tip_rack_id": None,
                    "rack_type": None,
                    "tip_count": 0,
                    "used_tip_count": 0,
                },
            )
        ordered = sorted(known.values(), key=lambda item: (item["location_code"][0], int(item["location_code"][1:])))
        return {
            **summary,
            "locations_total": len(ordered),
            "locations_occupied": sum(1 for item in ordered if item["occupancy_type"] != "empty"),
            "locations": ordered,
        }

    def _build_plate_details(self, legacy_device_id: int) -> list[dict[str, Any]]:
        plates = self.repository.list_plates(legacy_device_id)
        wells = self.repository.list_wells(legacy_device_id)
        wells_by_plate: dict[int, list[dict[str, Any]]] = {}
        for well in wells:
            plate_id = int(well["plate_id"])
            wells_by_plate.setdefault(plate_id, []).append(
                {
                    "well_code": str(well["well_name"]),
                    "pos_y": str(well["pos_y"]),
                    "pos_x": int(well["pos_x"]),
                    "volume_ul": float(well.get("volume_ul") or 0.0),
                    "is_stock": bool(well.get("is_stock", False)),
                    "absorbance": well.get("absorbance"),
                }
            )
        result = []
        for plate in plates:
            plate_id = int(plate["plate_id"])
            plate_wells = sorted(wells_by_plate.get(plate_id, []), key=lambda item: (item["pos_y"], item["pos_x"]))
            result.append(
                {
                    "plate_id": plate_id,
                    "barcode": plate.get("barcode"),
                    "deck_location": str(plate["deck_location"]),
                    "well_count": int(plate.get("well_count") or 0),
                    "empty_well_count": int(plate.get("empty_well_count") or 0),
                    "stock_well_count": int(plate.get("stock_well_count") or 0),
                    "total_volume_ul": float(plate.get("total_volume_ul") or 0.0),
                    "layout_name": _infer_layout_name(plate_wells, "well_code"),
                    "wells": plate_wells,
                }
            )
        return result

    def _build_plate_detail(self, legacy_device_id: int, plate_id: int) -> dict[str, Any]:
        plate = self.repository.get_plate(legacy_device_id, plate_id)
        plate_wells = [
            {
                "well_code": str(well["well_name"]),
                "pos_y": str(well["pos_y"]),
                "pos_x": int(well["pos_x"]),
                "volume_ul": float(well.get("volume_ul") or 0.0),
                "is_stock": bool(well.get("is_stock", False)),
                "absorbance": well.get("absorbance"),
            }
            for well in self.repository.list_wells(legacy_device_id, plate_id=plate_id)
        ]
        plate_wells = sorted(plate_wells, key=lambda item: (item["pos_y"], item["pos_x"]))
        return {
            "plate_id": int(plate["plate_id"]),
            "barcode": plate.get("barcode"),
            "deck_location": str(plate["deck_location"]),
            "well_count": int(plate.get("well_count") or 0),
            "empty_well_count": int(plate.get("empty_well_count") or 0),
            "stock_well_count": int(plate.get("stock_well_count") or 0),
            "total_volume_ul": float(plate.get("total_volume_ul") or 0.0),
            "layout_name": _infer_layout_name(plate_wells, "well_code"),
            "wells": plate_wells,
        }

    def _build_tip_rack_details(self, legacy_device_id: int) -> list[dict[str, Any]]:
        tip_racks = self.repository.list_tip_racks(legacy_device_id)
        tips = self.repository.list_tips(legacy_device_id)
        tips_by_rack: dict[int, list[dict[str, Any]]] = {}
        for tip in tips:
            tip_rack_id = int(tip["tip_rack_id"])
            tips_by_rack.setdefault(tip_rack_id, []).append(
                {
                    "tip_code": str(tip["tip_name"]),
                    "pos_y": str(tip["pos_y"]),
                    "pos_x": int(tip["pos_x"]),
                    "used": bool(tip.get("used", False)),
                }
            )
        result = []
        for tip_rack in tip_racks:
            tip_rack_id = int(tip_rack["tip_rack_id"])
            rack_tips = sorted(tips_by_rack.get(tip_rack_id, []), key=lambda item: (item["pos_y"], item["pos_x"]))
            result.append(
                {
                    "tip_rack_id": tip_rack_id,
                    "deck_location": str(tip_rack["deck_location"]),
                    "rack_type": tip_rack.get("rack_type"),
                    "tip_count": int(tip_rack.get("tip_count") or 0),
                    "used_tip_count": int(tip_rack.get("used_tip_count") or 0),
                    "layout_name": _infer_layout_name(rack_tips, "tip_code"),
                    "tips": rack_tips,
                }
            )
        return result

    def _build_tip_rack_detail(self, legacy_device_id: int, tip_rack_id: int) -> dict[str, Any]:
        tip_rack = self.repository.get_tip_rack(legacy_device_id, tip_rack_id)
        rack_tips = [
            {
                "tip_code": str(tip["tip_name"]),
                "pos_y": str(tip["pos_y"]),
                "pos_x": int(tip["pos_x"]),
                "used": bool(tip.get("used", False)),
            }
            for tip in self.repository.list_tips(legacy_device_id, tip_rack_id=tip_rack_id)
        ]
        rack_tips = sorted(rack_tips, key=lambda item: (item["pos_y"], item["pos_x"]))
        return {
            "tip_rack_id": int(tip_rack["tip_rack_id"]),
            "deck_location": str(tip_rack["deck_location"]),
            "rack_type": tip_rack.get("rack_type"),
            "tip_count": int(tip_rack.get("tip_count") or 0),
            "used_tip_count": int(tip_rack.get("used_tip_count") or 0),
            "layout_name": _infer_layout_name(rack_tips, "tip_code"),
            "tips": rack_tips,
        }

    def _build_snapshot(self, device: dict[str, Any]) -> dict[str, Any]:
        identity = self._linked_identity(device)
        activity_feed = [self._serialize_action(row) for row in self.repository.list_recent_actions(int(device["device_id"]), limit=20)]
        summary = {"locations_total": 0, "locations_occupied": 0, "plates_total": 0, "tip_racks_total": 0, "wells_total": 0, "wells_empty": 0, "stock_wells": 0, "total_volume_ul": 0.0, "tips_total": 0, "tips_used": 0, "locations": [], "plates": [], "tip_racks": []}
        if identity["link_status"] == "linked" and identity["legacy_device_id"] is not None:
            try:
                summary = self.repository.get_deck_snapshot(int(identity["legacy_device_id"]))
                summary = self._merge_expected_locations(summary, self._expected_locations(device))
                summary["plates"] = self._build_plate_details(int(identity["legacy_device_id"]))
                summary["tip_racks"] = self._build_tip_rack_details(int(identity["legacy_device_id"]))
            except Exception:
                identity["link_status"] = "backend_unavailable"
                identity["legacy_device_id"] = None
                summary = {**summary}
        updated_values = [identity.get("updated_at"), *(item.get("requested_at") for item in activity_feed if item.get("requested_at"))]
        updated_at = max([value for value in updated_values if value is not None], default=datetime.utcnow())
        return {"device_id": identity["device_id"], "name": identity["name"], "serial_number": identity["serial_number"], "model": identity["model"], "link_status": identity["link_status"], "legacy_device_id": identity["legacy_device_id"], **summary, "activity_feed": activity_feed, "updated_at": updated_at}

    def _get_linked_ids(self, device_id: int) -> tuple[dict[str, Any], int]:
        device = self.repository.get_suggestion_device(device_id)
        identity = self._linked_identity(device)
        if identity["link_status"] != "linked" or identity["legacy_device_id"] is None:
            raise ConflictError(f"Device {device_id} is not linked for deck control ({identity['link_status']})")
        return device, int(identity["legacy_device_id"])

    def _record_and_refresh(self, device: dict[str, Any], *, kind: str, summary: str, request_json: dict[str, Any], fn):
        try:
            result = fn() or {}
            self.repository.record_action(int(device["device_id"]), kind=kind, status="succeeded", summary=summary, request_json=request_json, result_json=result if isinstance(result, dict) else {"items": result})
        except Exception as exc:
            self.repository.record_action(int(device["device_id"]), kind=kind, status="failed", summary=summary, detail=str(exc), request_json=request_json, result_json={})
            raise
        return self._build_snapshot(device)

    def list_devices(self, *, eligible_only: bool = False) -> dict[str, Any]:
        items = []
        for device in self.repository.list_suggestion_devices():
            snapshot = self._build_snapshot(device)
            if eligible_only and snapshot["link_status"] != "linked":
                continue
            items.append(snapshot)
        return {"items": items}

    def get_device(self, device_id: int) -> dict[str, Any]:
        return self._build_snapshot(self.repository.get_suggestion_device(device_id))

    def get_plate(self, device_id: int, plate_id: int) -> dict[str, Any]:
        _, legacy_device_id = self._get_linked_ids(device_id)
        return self._build_plate_detail(legacy_device_id, plate_id)

    def get_tip_rack(self, device_id: int, tip_rack_id: int) -> dict[str, Any]:
        _, legacy_device_id = self._get_linked_ids(device_id)
        return self._build_tip_rack_detail(legacy_device_id, tip_rack_id)

    def create_plate(self, device_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        request_json = dict(payload)
        return self._record_and_refresh(device, kind="create_plate", summary=f"Create plate at {payload.get('location_code')}", request_json=request_json, fn=lambda: self.repository.create_plate(legacy_device_id, deck_location=payload["location_code"], barcode=payload.get("barcode"), layout_name=payload.get("layout_name", "96"), initial_volume_ul=float(payload.get("initial_volume_ul", 0.0) or 0.0), is_stock=bool(payload.get("is_stock", False)), filled_wells=payload.get("filled_wells") or []))

    def update_plate(self, device_id: int, plate_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        summary_parts = []
        if payload.get("barcode") is not None:
            summary_parts.append(f"barcode={payload['barcode'] or 'unset'}")
        if payload.get("location_code") is not None:
            summary_parts.append(f"location={payload['location_code']}")
        summary = ", ".join(summary_parts) if summary_parts else "No-op plate update"
        return self._record_and_refresh(device, kind="update_plate", summary=f"Update plate {plate_id}: {summary}", request_json={"plate_id": plate_id, **payload}, fn=lambda: self.repository.update_plate(legacy_device_id, plate_id, barcode=payload.get("barcode"), deck_location=payload.get("location_code")))

    def move_plate(self, device_id: int, plate_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        return self._record_and_refresh(device, kind="move_plate", summary=f"Move plate {plate_id} to {payload.get('location_code')}", request_json={"plate_id": plate_id, **payload}, fn=lambda: self.repository.move_plate(legacy_device_id, plate_id, payload["location_code"]))

    def remove_plate(self, device_id: int, plate_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        return self._record_and_refresh(device, kind="remove_plate", summary=f"Remove plate {plate_id}", request_json={"plate_id": plate_id, **payload}, fn=lambda: self.repository.remove_plate(legacy_device_id, plate_id))

    def create_tip_rack(self, device_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        return self._record_and_refresh(device, kind="create_tip_rack", summary=f"Create tip rack at {payload.get('location_code')}", request_json=payload, fn=lambda: self.repository.create_tip_rack(legacy_device_id, deck_location=payload["location_code"], rack_type=payload.get("rack_kind"), layout_name=payload.get("layout_name", "96")))

    def update_tip_rack(self, device_id: int, tip_rack_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        summary_parts = []
        if payload.get("rack_kind") is not None:
            summary_parts.append(f"kind={payload['rack_kind'] or 'unset'}")
        if payload.get("location_code") is not None:
            summary_parts.append(f"location={payload['location_code']}")
        summary = ", ".join(summary_parts) if summary_parts else "No-op tip rack update"
        return self._record_and_refresh(device, kind="update_tip_rack", summary=f"Update tip rack {tip_rack_id}: {summary}", request_json={"tip_rack_id": tip_rack_id, **payload}, fn=lambda: self.repository.update_tip_rack(legacy_device_id, tip_rack_id, deck_location=payload.get("location_code"), rack_type=payload.get("rack_kind")))

    def move_tip_rack(self, device_id: int, tip_rack_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        return self._record_and_refresh(device, kind="move_tip_rack", summary=f"Move tip rack {tip_rack_id} to {payload.get('location_code')}", request_json={"tip_rack_id": tip_rack_id, **payload}, fn=lambda: self.repository.move_tip_rack(legacy_device_id, tip_rack_id, payload["location_code"]))

    def remove_tip_rack(self, device_id: int, tip_rack_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        return self._record_and_refresh(device, kind="remove_tip_rack", summary=f"Remove tip rack {tip_rack_id}", request_json={"tip_rack_id": tip_rack_id, **payload}, fn=lambda: self.repository.remove_tip_rack(legacy_device_id, tip_rack_id))

    def bulk_update_wells(self, device_id: int, plate_id: int, updates: list[dict[str, Any]]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        return self._record_and_refresh(device, kind="bulk_update_wells", summary=f"Bulk update wells on plate {plate_id}", request_json={"plate_id": plate_id, "updates": updates}, fn=lambda: {"updated": self.repository.bulk_update_wells(legacy_device_id, plate_id, updates)})

    def update_well(self, device_id: int, plate_id: int, well_code: str, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        update = {"well_code": well_code, **payload}
        return self._record_and_refresh(device, kind="update_well", summary=f"Update well {well_code} on plate {plate_id}", request_json={"plate_id": plate_id, **update}, fn=lambda: self.repository.update_well(legacy_device_id, plate_id, update))

    def bulk_update_tips(self, device_id: int, tip_rack_id: int, updates: list[dict[str, Any]]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        return self._record_and_refresh(device, kind="bulk_update_tips", summary=f"Bulk update tips on rack {tip_rack_id}", request_json={"tip_rack_id": tip_rack_id, "updates": updates}, fn=lambda: {"updated": self.repository.bulk_update_tips(legacy_device_id, tip_rack_id, updates)})

    def update_tip(self, device_id: int, tip_rack_id: int, tip_code: str, payload: dict[str, Any]) -> dict[str, Any]:
        device, legacy_device_id = self._get_linked_ids(device_id)
        update = {"tip_code": tip_code, **payload}
        return self._record_and_refresh(device, kind="update_tip", summary=f"Update tip {tip_code} on rack {tip_rack_id}", request_json={"tip_rack_id": tip_rack_id, **update}, fn=lambda: self.repository.update_tip(legacy_device_id, tip_rack_id, update))
