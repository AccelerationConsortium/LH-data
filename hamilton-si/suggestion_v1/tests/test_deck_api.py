import unittest
from datetime import datetime, timezone

from suggestion_v1.deck_api import create_deck_app
from suggestion_v1.deck_models import DeckDeviceListResponse, DeckDeviceSnapshotResponse


NOW = datetime(2026, 4, 9, 16, 0, tzinfo=timezone.utc)


def make_snapshot(device_id: int) -> dict:
    return {
        "device_id": device_id,
        "name": "lh-alpha",
        "serial_number": "LH-0007",
        "model": "ot2",
        "link_status": "linked",
        "legacy_device_id": 107,
        "locations_total": 20,
        "locations_occupied": 2,
        "plates_total": 1,
        "tip_racks_total": 1,
        "wells_total": 96,
        "wells_empty": 90,
        "stock_wells": 6,
        "total_volume_ul": 6120.0,
        "tips_total": 96,
        "tips_used": 8,
        "locations": [
            {
                "location_code": "A1",
                "occupancy_type": "plate",
                "plate_count": 1,
                "plate_id": 301,
                "barcode": "plate-301",
                "well_count": 96,
                "empty_well_count": 90,
                "stock_well_count": 6,
                "total_volume_ul": 6120.0,
                "tip_rack_count": 0,
                "tip_rack_id": None,
                "rack_type": None,
                "tip_count": 0,
                "used_tip_count": 0,
            },
            {
                "location_code": "D1",
                "occupancy_type": "tip_rack",
                "plate_count": 0,
                "plate_id": None,
                "barcode": None,
                "well_count": 0,
                "empty_well_count": 0,
                "stock_well_count": 0,
                "total_volume_ul": 0.0,
                "tip_rack_count": 1,
                "tip_rack_id": 401,
                "rack_type": "standard",
                "tip_count": 96,
                "used_tip_count": 8,
            },
        ],
        "activity_feed": [],
        "updated_at": NOW,
    }


class FakeDeckService:
    def __init__(self):
        self.calls: list[tuple] = []

    def list_devices(self, *, eligible_only=False):
        self.calls.append(("list_devices", eligible_only))
        return {"items": [make_snapshot(7)]}

    def get_device(self, device_id):
        self.calls.append(("get_device", device_id))
        return make_snapshot(device_id)

    def create_plate(self, device_id, payload):
        self.calls.append(("create_plate", device_id, payload))
        return make_snapshot(device_id)

    def update_plate(self, device_id, plate_id, payload):
        self.calls.append(("update_plate", device_id, plate_id, payload))
        return make_snapshot(device_id)

    def move_plate(self, device_id, plate_id, payload):
        self.calls.append(("move_plate", device_id, plate_id, payload))
        return make_snapshot(device_id)

    def remove_plate(self, device_id, plate_id, payload):
        self.calls.append(("remove_plate", device_id, plate_id, payload))
        return make_snapshot(device_id)

    def create_tip_rack(self, device_id, payload):
        self.calls.append(("create_tip_rack", device_id, payload))
        return make_snapshot(device_id)

    def update_tip_rack(self, device_id, tip_rack_id, payload):
        self.calls.append(("update_tip_rack", device_id, tip_rack_id, payload))
        return make_snapshot(device_id)

    def move_tip_rack(self, device_id, tip_rack_id, payload):
        self.calls.append(("move_tip_rack", device_id, tip_rack_id, payload))
        return make_snapshot(device_id)

    def remove_tip_rack(self, device_id, tip_rack_id, payload):
        self.calls.append(("remove_tip_rack", device_id, tip_rack_id, payload))
        return make_snapshot(device_id)

    def bulk_update_wells(self, device_id, plate_id, updates):
        self.calls.append(("bulk_update_wells", device_id, plate_id, updates))
        return make_snapshot(device_id)

    def update_well(self, device_id, plate_id, well_code, payload):
        self.calls.append(("update_well", device_id, plate_id, well_code, payload))
        return make_snapshot(device_id)

    def bulk_update_tips(self, device_id, tip_rack_id, updates):
        self.calls.append(("bulk_update_tips", device_id, tip_rack_id, updates))
        return make_snapshot(device_id)

    def update_tip(self, device_id, tip_rack_id, tip_code, payload):
        self.calls.append(("update_tip", device_id, tip_rack_id, tip_code, payload))
        return make_snapshot(device_id)


class DeckApiTests(unittest.TestCase):
    def setUp(self):
        self.service = FakeDeckService()
        self.app = create_deck_app(service=self.service)

    def get_route(self, path, method):
        for route in self.app.routes:
            if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
                return route
        raise AssertionError(f"Route {method} {path} not found")

    def test_list_devices_route_uses_service(self):
        route = self.get_route("/v1/deck/devices", "GET")
        response = DeckDeviceListResponse.model_validate(route.endpoint())
        self.assertEqual(len(response.items), 1)
        self.assertEqual(self.service.calls[-1], ("list_devices", False))

    def test_get_device_route_returns_snapshot(self):
        route = self.get_route("/v1/deck/devices/{device_id}", "GET")
        response = DeckDeviceSnapshotResponse.model_validate(route.endpoint(7))
        self.assertEqual(response.device_id, 7)
        self.assertEqual(response.legacy_device_id, 107)
        self.assertEqual(self.service.calls[-1], ("get_device", 7))

    def test_update_plate_route_dispatches_patch_payload(self):
        route = self.get_route("/v1/deck/devices/{device_id}/plates/{plate_id}", "PATCH")
        payload = type("Payload", (), {"model_dump": lambda self, exclude_unset=True: {"location_code": "B2", "barcode": "plate-999"}})()
        DeckDeviceSnapshotResponse.model_validate(route.endpoint(7, 301, payload))
        self.assertEqual(self.service.calls[-1], ("update_plate", 7, 301, {"location_code": "B2", "barcode": "plate-999"}))

    def test_update_well_route_dispatches_single_well_payload(self):
        route = self.get_route("/v1/deck/devices/{device_id}/plates/{plate_id}/wells/{well_code}", "PATCH")
        payload = type("Payload", (), {"model_dump": lambda self, exclude_unset=True: {"volume_ul": 55.5, "is_stock": True}})()
        DeckDeviceSnapshotResponse.model_validate(route.endpoint(7, 301, "A1", payload))
        self.assertEqual(self.service.calls[-1], ("update_well", 7, 301, "A1", {"volume_ul": 55.5, "is_stock": True}))

    def test_update_tip_route_dispatches_single_tip_payload(self):
        route = self.get_route("/v1/deck/devices/{device_id}/tip-racks/{tip_rack_id}/tips/{tip_code}", "PATCH")
        payload = type("Payload", (), {"model_dump": lambda self, exclude_unset=True: {"used": True}})()
        DeckDeviceSnapshotResponse.model_validate(route.endpoint(7, 401, "B3", payload))
        self.assertEqual(self.service.calls[-1], ("update_tip", 7, 401, "B3", {"used": True}))


if __name__ == "__main__":
    unittest.main()
