import unittest

from suggestion_v1.validation import validate_params


class SeedDataTests(unittest.TestCase):
    def test_demo_parameter_schema_is_valid_shape(self):
        schema = {
            "flow_rate_aspirate": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "flow_rate_dispense": {"type": "float", "min": 1, "max": 500, "round_to": 0.1},
            "settling_time_aspirate": {"type": "float", "min": 0, "max": 10, "round_to": 0.1},
            "overaspirate_vol": {"type": "float", "min": 0, "max": 20, "round_to": 0.1},
        }
        params = validate_params(
            {
                "flow_rate_aspirate": 100.02,
                "flow_rate_dispense": 90.01,
                "settling_time_aspirate": 1.04,
                "overaspirate_vol": 4.97,
            },
            schema,
        )
        self.assertEqual(params["flow_rate_aspirate"], 100.0)
        self.assertEqual(params["flow_rate_dispense"], 90.0)
        self.assertEqual(params["settling_time_aspirate"], 1.0)
        self.assertEqual(params["overaspirate_vol"], 5.0)


if __name__ == "__main__":
    unittest.main()
