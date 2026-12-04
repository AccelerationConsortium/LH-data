import unittest

from suggestion_v1.analysis import run_analysis
from suggestion_v1.completion import is_suggestion_complete
from suggestion_v1.strategies.screening_only import ScreeningOnlyStrategy
from suggestion_v1.models import RawResultCreate
from suggestion_v1.validation import validate_params


class CoreTests(unittest.TestCase):
    def test_validate_params_rounding(self):
        schema = {"x": {"type": "float", "min": 0, "max": 10, "round_to": 0.5}}
        self.assertEqual(validate_params({"x": 1.26}, schema), {"x": 1.5})

    def test_screening_only_generates_expected_count(self):
        strategy = ScreeningOnlyStrategy()
        schema = {"x": {"type": "float", "min": 0, "max": 3}}
        objective = {"target_volume_ul": 100}
        suggestions = strategy.generate_round(
            stage_name="screening",
            stage_round=1,
            parameter_schema=schema,
            objective_config=objective,
            override_config={"screening.round_size": 3},
            state_json=strategy.initial_state(objective),
            history=[],
        )
        self.assertEqual(len(suggestions), 3)

    def test_completion_counts_accepted_analyzed_results(self):
        requirements = {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 2}
        analyzed = [
            {"metric": "volume_ul", "accepted": True, "replicate_index": 1},
            {"metric": "volume_ul", "accepted": True, "replicate_index": 2},
            {"metric": "elapsed_s", "accepted": True, "replicate_index": 1},
            {"metric": "elapsed_s", "accepted": True, "replicate_index": 2},
        ]
        self.assertTrue(is_suggestion_complete(requirements=requirements, analyzed_results=analyzed))

    def test_completion_requires_aligned_replicates(self):
        requirements = {"required_metrics": ["volume_ul", "elapsed_s"], "replicates": 2}
        analyzed = [
            {"metric": "volume_ul", "accepted": True, "replicate_index": 1},
            {"metric": "volume_ul", "accepted": True, "replicate_index": 2},
            {"metric": "elapsed_s", "accepted": True, "replicate_index": 2},
            {"metric": "elapsed_s", "accepted": True, "replicate_index": 3},
        ]
        self.assertFalse(is_suggestion_complete(requirements=requirements, analyzed_results=analyzed))

    def test_raw_result_requires_positive_replicate_index(self):
        with self.assertRaises(Exception):
            RawResultCreate(
                suggestion_id=1,
                metric="volume_ul",
                value=100.0,
                unit="ul",
                replicate_index=0,
                observed_at="2026-03-19T12:00:00Z",
            )

    def test_absorbance_conversion(self):
        results = run_analysis(
            "absorbance_to_volume_ul",
            value=0.1,
            unit="AU",
            config={"slope": 1000, "intercept": 0, "output_metric": "volume_ul"},
        )
        self.assertEqual(results[0]["metric"], "volume_ul")
        self.assertEqual(results[0]["value"], 0.0001)

    def test_absorbance_conversion_clamps_negative_volume_to_zero(self):
        results = run_analysis(
            "absorbance_to_volume_ul",
            value=1.0,
            unit="AU",
            config={"slope": 2, "intercept": 5, "output_metric": "volume_ul"},
        )
        self.assertEqual(results[0]["metric"], "volume_ul")
        self.assertEqual(results[0]["value"], 0.0)

    def test_absorbance_conversion_v2(self):
        results = run_analysis(
            "absorbance_to_volume_ul_v2",
            value=0.1,
            unit="AU",
            config={"slope": 1000, "intercept": 2, "output_metric": "volume_ul"},
        )
        self.assertEqual(results[0]["metric"], "volume_ul")
        self.assertEqual(results[0]["value"], 102.0)

    def test_absorbance_conversion_v2_clamps_negative_volume_to_zero(self):
        results = run_analysis(
            "absorbance_to_volume_ul_v2",
            value=-0.1,
            unit="AU",
            config={"slope": 10, "intercept": -2, "output_metric": "volume_ul"},
        )
        self.assertEqual(results[0]["metric"], "volume_ul")
        self.assertEqual(results[0]["value"], 0.0)

    def test_scale_delta_g_to_volume_ul_conversion(self):
        results = run_analysis(
            "scale_delta_g_to_volume_ul",
            value=0.102,
            unit="g",
            config={"density_g_per_ml": 1.02, "offset_g": 0.002, "output_metric": "volume_ul"},
        )
        self.assertEqual(results[0]["metric"], "volume_ul")
        self.assertAlmostEqual(results[0]["value"], 98.0392156862745)

    def test_scale_delta_g_to_volume_ul_clamps_negative_volume_to_zero(self):
        results = run_analysis(
            "scale_delta_g_to_volume_ul",
            value=0.001,
            unit="g",
            config={"density_g_per_ml": 1.0, "offset_g": 0.01, "output_metric": "volume_ul"},
        )
        self.assertEqual(results[0]["metric"], "volume_ul")
        self.assertEqual(results[0]["value"], 0.0)


if __name__ == "__main__":
    unittest.main()
