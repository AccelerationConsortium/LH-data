from __future__ import annotations

import random
from typing import Any, Dict, List

from .helpers import random_suggestions
from .screening_only import ScreeningOnlyStrategy


class RandomAllParamsStrategy(ScreeningOnlyStrategy):
    name = "random_all_params"
    label = "Random All Params"
    description = "Samples all parameters randomly for each screening round."
    initial_stage_name = "screening"

    def next_target_initial_stage(self, next_target_index: int) -> str:
        return "screening"

    def generate_round(
        self,
        *,
        stage_name: str,
        stage_round: int,
        parameter_schema: Dict[str, Any],
        objective_config: Dict[str, Any],
        override_config: Dict[str, Any],
        state_json: Dict[str, Any],
        history: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        state_json = self.ensure_state(objective_config, state_json)
        if stage_name != "screening":
            raise ValueError(f"Unsupported stage for random_all_params: {stage_name}")
        round_size = int(override_config.get("random.round_size", override_config.get("screening.round_size", 4)))
        base_seed = override_config.get("random.seed")
        seed = None if base_seed is None else int(base_seed) + int(state_json.get("current_target_index", 0)) * 1000 + int(stage_round)
        rng = random.Random(seed)
        return random_suggestions(
            parameter_schema=parameter_schema,
            round_size=round_size,
            fixed_context=self.build_fixed_context(state_json),
            suggestor_type="random_all_params",
            result_requirements=self.stage_result_requirements(stage_name, override_config),
            rng=rng,
        )
