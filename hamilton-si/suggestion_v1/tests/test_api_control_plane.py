import unittest
from copy import deepcopy
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import ValidationError

from suggestion_v1.api import create_app
from suggestion_v1.errors import ConflictError, NotFoundError
from suggestion_v1.models import AnalysisMethodListResponse, AnalysisProfileCreate, AnalysisProfileUpdate, DeviceCreate, DeviceUpdate, LiquidCreate, LiquidUpdate
from suggestion_v1.service import SuggestionService


NOW = datetime(2026, 3, 26, 12, 0, tzinfo=timezone.utc)


class FakeControlRepository:
    def __init__(self):
        self._devices = {
            1: {
                "device_id": 1,
                "name": "demo-device",
                "vendor": "demo",
                "model": "v1",
                "serial_number": "demo-device-001",
                "device_type": "liquid_handler",
                "parameter_schema": {
                    "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1}
                },
                "metadata_json": {"seeded_by": "tests"},
                "created_at": NOW,
                "updated_at": NOW,
            }
        }
        self._liquids = {
            1: {
                "liquid_id": 1,
                "name": "water",
                "viscosity_cp": 1.0,
                "density_g_ml": 1.0,
                "metadata_json": {"seeded_by": "tests"},
                "created_at": NOW,
            }
        }
        self._profiles = {
            1: {
                "analysis_profile_id": 1,
                "name": "water_absorbance_to_volume_demo",
                "liquid_id": 1,
                "device_id": 1,
                "input_metric": "absorbance",
                "output_metric": "volume_ul",
                "method_name": "absorbance_to_volume_ul",
                "config_json": {"slope": 1000, "intercept": 0, "output_metric": "volume_ul"},
                "is_active": True,
                "priority": 10,
                "created_at": NOW,
                "updated_at": NOW,
            }
        }
        self._next_device_id = 2
        self._next_liquid_id = 2
        self._next_profile_id = 2

    def list_devices(self, *, device_type=None):
        items = [deepcopy(item) for item in self._devices.values()]
        if device_type is not None:
            items = [item for item in items if item["device_type"] == device_type]
        return sorted(items, key=lambda item: item["device_id"])

    def get_device(self, device_id):
        item = self._devices.get(device_id)
        if not item:
            raise NotFoundError(f"Device {device_id} not found")
        return deepcopy(item)

    def create_device(self, payload):
        serial_number = payload.get("serial_number")
        if serial_number and any(item["serial_number"] == serial_number for item in self._devices.values()):
            raise ConflictError("Device already exists")
        device_id = self._next_device_id
        self._next_device_id += 1
        item = {
            "device_id": device_id,
            "name": payload["name"],
            "vendor": payload.get("vendor"),
            "model": payload.get("model"),
            "serial_number": payload.get("serial_number"),
            "device_type": payload["device_type"],
            "parameter_schema": deepcopy(payload["parameter_schema"]),
            "metadata_json": deepcopy(payload.get("metadata_json", {})),
            "created_at": NOW,
            "updated_at": NOW,
        }
        self._devices[device_id] = item
        return deepcopy(item)

    def update_device(self, device_id, payload):
        item = self.get_device(device_id)
        item.update(deepcopy(payload))
        item["updated_at"] = NOW
        self._devices[device_id] = item
        return deepcopy(item)

    def list_liquids(self):
        return [deepcopy(item) for item in sorted(self._liquids.values(), key=lambda item: item["liquid_id"])]

    def get_liquid(self, liquid_id):
        item = self._liquids.get(liquid_id)
        if not item:
            raise NotFoundError(f"Liquid {liquid_id} not found")
        return deepcopy(item)

    def create_liquid(self, payload):
        if any(item["name"] == payload["name"] for item in self._liquids.values()):
            raise ConflictError("Liquid already exists")
        liquid_id = self._next_liquid_id
        self._next_liquid_id += 1
        item = {
            "liquid_id": liquid_id,
            "name": payload["name"],
            "viscosity_cp": payload.get("viscosity_cp"),
            "density_g_ml": payload.get("density_g_ml"),
            "metadata_json": deepcopy(payload.get("metadata_json", {})),
            "created_at": NOW,
        }
        self._liquids[liquid_id] = item
        return deepcopy(item)

    def update_liquid(self, liquid_id, payload):
        item = self.get_liquid(liquid_id)
        item.update(deepcopy(payload))
        self._liquids[liquid_id] = item
        return deepcopy(item)

    def list_analysis_profiles(self, *, device_id=None, liquid_id=None, input_metric=None, output_metric=None, method_name=None, is_active=None):
        items = [deepcopy(item) for item in self._profiles.values()]
        if device_id is not None:
            items = [item for item in items if item["device_id"] == device_id]
        if liquid_id is not None:
            items = [item for item in items if item["liquid_id"] == liquid_id]
        if input_metric is not None:
            items = [item for item in items if item["input_metric"] == input_metric]
        if output_metric is not None:
            items = [item for item in items if item["output_metric"] == output_metric]
        if method_name is not None:
            items = [item for item in items if item["method_name"] == method_name]
        if is_active is not None:
            items = [item for item in items if item["is_active"] == is_active]
        return sorted(items, key=lambda item: (item["priority"], item["analysis_profile_id"]))

    def get_analysis_profile(self, analysis_profile_id):
        item = self._profiles.get(analysis_profile_id)
        if not item:
            raise NotFoundError(f"Analysis profile {analysis_profile_id} not found")
        return deepcopy(item)

    def create_analysis_profile(self, payload):
        analysis_profile_id = self._next_profile_id
        self._next_profile_id += 1
        item = {
            "analysis_profile_id": analysis_profile_id,
            "name": payload["name"],
            "liquid_id": payload.get("liquid_id"),
            "device_id": payload.get("device_id"),
            "input_metric": payload["input_metric"],
            "output_metric": payload["output_metric"],
            "method_name": payload["method_name"],
            "config_json": deepcopy(payload.get("config_json", {})),
            "is_active": payload.get("is_active", True),
            "priority": payload.get("priority", 100),
            "created_at": NOW,
            "updated_at": NOW,
        }
        self._profiles[analysis_profile_id] = item
        return deepcopy(item)

    def update_analysis_profile(self, analysis_profile_id, payload):
        item = self.get_analysis_profile(analysis_profile_id)
        item.update(deepcopy(payload))
        item["updated_at"] = NOW
        self._profiles[analysis_profile_id] = item
        return deepcopy(item)


class ApiControlPlaneTests(unittest.TestCase):
    def make_app(self):
        repository = FakeControlRepository()
        service = SuggestionService(repository=repository)
        return create_app(service=service)

    def get_endpoint(self, app, path, method):
        for route in app.routes:
            if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
                return route.endpoint
        raise AssertionError(f"Route {method} {path} not found")

    def test_device_endpoints_list_create_and_update(self):
        app = self.make_app()
        list_devices = self.get_endpoint(app, "/v1/devices", "GET")
        create_device = self.get_endpoint(app, "/v1/devices", "POST")
        update_device = self.get_endpoint(app, "/v1/devices/{device_id}", "PATCH")

        response = list_devices(device_type=None, include_active_campaign_summary=False)
        self.assertEqual(len(response["items"]), 1)

        response = create_device(
            DeviceCreate(
                name="ot-2",
                vendor="opentrons",
                model="ot2",
                serial_number="ot2-001",
                device_type="liquid_handler",
                parameter_schema={"flow_rate_dispense": {"type": "float", "min": 1, "max": 500}},
                metadata_json={"site": "bench-a"},
            )
        )
        self.assertEqual(response["device_id"], 2)

        response = update_device(2, DeviceUpdate(vendor="opentrons-lab"))
        self.assertEqual(response["vendor"], "opentrons-lab")

    def test_liquid_endpoints_translate_conflicts(self):
        app = self.make_app()
        create_liquid = self.get_endpoint(app, "/v1/liquids", "POST")
        update_liquid = self.get_endpoint(app, "/v1/liquids/{liquid_id}", "PATCH")

        with self.assertRaises(HTTPException) as exc:
            create_liquid(LiquidCreate(name="water", viscosity_cp=1.0, density_g_ml=1.0, metadata_json={}))
        self.assertEqual(exc.exception.status_code, 409)
        self.assertEqual(exc.exception.detail, "Liquid already exists")

        response = update_liquid(1, LiquidUpdate(viscosity_cp=1.2))
        self.assertEqual(response["viscosity_cp"], 1.2)

    def test_analysis_profile_endpoints_filter_create_and_update(self):
        app = self.make_app()
        list_profiles = self.get_endpoint(app, "/v1/analysis-profiles", "GET")
        create_profile = self.get_endpoint(app, "/v1/analysis-profiles", "POST")
        update_profile = self.get_endpoint(app, "/v1/analysis-profiles/{analysis_profile_id}", "PATCH")

        response = list_profiles(
            device_id=1,
            liquid_id=None,
            input_metric=None,
            output_metric=None,
            method_name=None,
            is_active=True,
        )
        self.assertEqual(len(response["items"]), 1)

        response = create_profile(
            AnalysisProfileCreate(
                name="elapsed_identity",
                liquid_id=1,
                device_id=1,
                input_metric="elapsed_s",
                output_metric="elapsed_s",
                method_name="identity",
                config_json={"output_unit": "s"},
                priority=20,
            )
        )
        self.assertEqual(response["analysis_profile_id"], 2)

        response = update_profile(2, AnalysisProfileUpdate(is_active=False, priority=30))
        self.assertFalse(response["is_active"])
        self.assertEqual(response["priority"], 30)

    def test_analysis_methods_endpoint_exposes_descriptor_metadata(self):
        app = self.make_app()
        list_methods = self.get_endpoint(app, "/v1/analysis-methods", "GET")

        response = AnalysisMethodListResponse.model_validate(list_methods())
        self.assertEqual(
            [item.key for item in response.items],
            ["identity", "absorbance_to_volume_ul", "absorbance_to_volume_ul_v2", "scale_delta_g_to_volume_ul"],
        )
        self.assertEqual(response.items[1].config_defaults["output_metric"], "volume_ul")

    def test_analysis_profile_create_validates_device_and_liquid_references(self):
        app = self.make_app()
        create_profile = self.get_endpoint(app, "/v1/analysis-profiles", "POST")

        with self.assertRaises(HTTPException) as exc:
            create_profile(
                AnalysisProfileCreate(
                    name="missing-device-profile",
                    liquid_id=1,
                    device_id=999,
                    input_metric="elapsed_s",
                    output_metric="elapsed_s",
                    method_name="identity",
                    config_json={"output_unit": "s"},
                )
            )
        self.assertEqual(exc.exception.status_code, 404)
        self.assertEqual(exc.exception.detail, "Device 999 not found")

    def test_patch_rejects_null_for_non_nullable_fields(self):
        with self.assertRaises(ValidationError):
            DeviceUpdate(device_type=None)


if __name__ == "__main__":
    unittest.main()
