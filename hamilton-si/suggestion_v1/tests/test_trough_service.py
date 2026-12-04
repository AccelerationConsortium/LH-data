import unittest
from unittest.mock import MagicMock

from suggestion_v1.service import SuggestionService
from suggestion_v1.trough.protocol import export_liquid_trough_rows


class TroughServiceTests(unittest.TestCase):
    def test_enrich_device_suggestion_adds_trough_execution(self):
        repository = MagicMock()
        service = SuggestionService(repository=repository)
        campaign = {
            "campaign_id": 1,
            "liquid_id": 1,
            "objective_config": {"target_volumes_ul": [200.0]},
            "override_config": {"execution": {"protocol": "trough_to_scale"}},
        }
        state = {
            "targets": [{"target_index": 0, "target_volume_ul": 200.0}],
            "current_target_index": 0,
            "current_target_volume_ul": 200.0,
        }
        suggestion = {
            "suggestion_id": 10,
            "target_volume_ul": 200.0,
            "fixed_context": {"target_index": 0},
            "params": {"overaspirate_vol": 10.5},
        }
        enriched = service._enrich_device_suggestion(suggestion, campaign=campaign, state=state)
        self.assertEqual(enriched["execution"]["source_trough"], "A1")
        self.assertEqual(enriched["fixed_context"]["execution"]["dest_wells"], ["A4", "B4", "C4", "D4"])

    def test_export_trough_recipe_from_volume_calibrate_state(self):
        repository = MagicMock()
        repository.get_campaign.return_value = {
            "campaign_id": 42,
            "liquid_id": 1,
            "strategy_name": "volume_param_calibrate",
            "objective_config": {"target_volumes_ul": [70.0]},
            "override_config": {},
            "metadata_json": {},
            "state_json": {
                "targets": [{"target_index": 0, "target_volume_ul": 70.0}],
                "current_target_index": 0,
                "current_target_volume_ul": 70.0,
                "volume_calibrate": {
                    "tuned_params_by_volume": {
                        "70.0": {
                            "flow_rate_aspirate": 120.0,
                            "flow_rate_dispense": 80.0,
                            "overaspirate_vol": 1.5,
                        }
                    }
                },
            },
        }
        service = SuggestionService(repository=repository)
        payload = service.export_trough_recipe(42, output_format="csv")
        self.assertEqual(payload["row_count"], 4)
        self.assertIn("source_trough", payload["csv"])
        self.assertEqual(payload["liquid_id"], 1)


if __name__ == "__main__":
    unittest.main()
