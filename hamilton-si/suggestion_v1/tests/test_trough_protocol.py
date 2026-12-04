import unittest

from suggestion_v1.trough.protocol import (
    build_trough_execution_context,
    dest_wells_for_volume,
    export_liquid_trough_rows,
    render_trough_csv,
)


class TroughProtocolTests(unittest.TestCase):
    def test_water_200uL_dest_column(self):
        wells = dest_wells_for_volume(liquid_id=1, volume_ul=200.0)
        self.assertEqual(wells, ["A4", "B4", "C4", "D4"])

    def test_glycerol_70uL_dest_column(self):
        wells = dest_wells_for_volume(liquid_id=3, volume_ul=70.0)
        self.assertEqual(wells, ["A9", "B9", "C9", "D9"])

    def test_build_execution_context_for_trough_to_scale(self):
        context = build_trough_execution_context(
            liquid_id=2,
            target_volume_ul=150.0,
            override_config={"execution": {"protocol": "trough_to_scale"}},
        )
        self.assertEqual(context["protocol"], "trough_to_scale")
        self.assertEqual(context["source_trough"], "A2")
        self.assertEqual(context["dest_wells"], ["A7", "B7", "C7", "D7"])
        self.assertEqual(context["source_deck_location"], "B1")

    def test_export_liquid_trough_rows_matches_csv_shape(self):
        tuned = {
            "70.0": {
                "flow_rate_aspirate": 120.0,
                "flow_rate_dispense": 80.0,
                "settling_time_aspirate": 0.0,
                "settling_time_dispense": 0.0,
                "swap_speed": 40.0,
                "transport_air_volume": 0.0,
                "blow_out_air_volume": 1.0,
                "overaspirate_vol": 1.5,
            }
        }
        rows = export_liquid_trough_rows(
            liquid_id=1,
            tuned_params_by_volume=tuned,
            volume_order=[70.0],
            step_numbers=[5],
        )
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["step"], 5)
        self.assertEqual(rows[0]["source_trough"], "A1")
        self.assertEqual(rows[0]["dest_well"], "A1")
        self.assertEqual(rows[0]["overaspirate_vol"], 1.5)
        csv_text = render_trough_csv(rows)
        self.assertIn("source_trough", csv_text)
        self.assertIn("A1", csv_text)


if __name__ == "__main__":
    unittest.main()
