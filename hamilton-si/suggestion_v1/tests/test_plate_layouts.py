import unittest

from plate_layouts import infer_layout_from_codes, layout_from_well_count, well_positions


class PlateLayoutTests(unittest.TestCase):
    def test_six_well_positions(self):
        positions = well_positions("6")
        self.assertEqual(len(positions), 6)
        self.assertEqual(positions[0], ("A", 1))
        self.assertEqual(positions[-1], ("B", 3))

    def test_infer_six_well_layout(self):
        rows = [{"well_code": f"{row}{col}"} for row in ("A", "B") for col in range(1, 4)]
        self.assertEqual(infer_layout_from_codes(rows), "6")

    def test_layout_from_well_count(self):
        self.assertEqual(layout_from_well_count(8), "8trough")
        self.assertEqual(layout_from_well_count(6), "6")
        self.assertEqual(layout_from_well_count(12), "12")
        self.assertEqual(layout_from_well_count(96), "96")

    def test_eight_trough_positions(self):
        positions = well_positions("8trough")
        self.assertEqual(len(positions), 8)
        self.assertEqual(positions[0], ("A", 1))
        self.assertEqual(positions[-1], ("A", 8))

    def test_infer_eight_trough_layout(self):
        rows = [{"well_code": f"A{col}"} for col in range(1, 9)]
        self.assertEqual(infer_layout_from_codes(rows), "8trough")

    def test_create_8trough_plr_plate(self):
        try:
            from plate_layouts import create_plr_plate

            plate = create_plr_plate("8trough", "test_trough")
        except ImportError as exc:
            self.skipTest(f"pylabrobot is optional: {exc}")
        wells = [f"A{index}" for index in range(1, 9)]
        for well_name in wells:
            self.assertIsNotNone(plate.get_well(well_name))


if __name__ == "__main__":
    unittest.main()
