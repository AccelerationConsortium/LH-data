from __future__ import annotations

from .optimizers.ax_adapter import AxOptimizer
from .optimizers.bo_mcp_adapter import BoMcpOptimizer
from .optimizers.registry import OptimizerRegistry
from .strategies.budgeted_bo_mcp_verification import BudgetedBoMcpVerificationStrategy
from .strategies.budgeted_sobol_bayesian_verification import BudgetedSobolBayesianVerificationStrategy
from .strategies.bayesian_only import BayesianOnlyStrategy
from .strategies.bo_mcp_only import BoMcpOnlyStrategy
from .strategies.bo_mcp_target_matching import BoMcpTargetMatchingStrategy
from .strategies.calibration_conditional_verify import CalibrationConditionalVerifyStrategy
from .strategies.calibration_modular_v2_like import CalibrationModularV2LikeStrategy
from .strategies.manual_input import ManualInputStrategy
from .strategies.multi_target_bayesian_verified import MultiTargetBayesianVerifiedStrategy
from .strategies.percent_budget_multi_target_verified import PercentBudgetMultiTargetVerifiedStrategy
from .strategies.random_all_params import RandomAllParamsStrategy
from .strategies.registry import StrategyRegistry
from .strategies.screening_calibration_bayesian import ScreeningCalibrationBayesianStrategy
from .strategies.screening_calibration_bayesian_validation import ScreeningCalibrationBayesianValidationStrategy
from .strategies.screening_only import ScreeningOnlyStrategy
from .strategies.screening_then_bayesian import ScreeningThenBayesianStrategy
from .strategies.volume_oa_calibrate import VolumeOaCalibrateStrategy
from .strategies.volume_oa_calibrate_conditional_verify import VolumeOaCalibrateConditionalVerifyStrategy
from .strategies.volume_param_calibrate import VolumeParamCalibrateStrategy


def build_optimizer_registry() -> OptimizerRegistry:
    return OptimizerRegistry(
        [
            AxOptimizer(),
            BoMcpOptimizer(),
        ]
    )


def build_strategy_registry(optimizer_registry: OptimizerRegistry) -> StrategyRegistry:
    strategies = [
        BudgetedBoMcpVerificationStrategy(),
        BudgetedSobolBayesianVerificationStrategy(),
        BayesianOnlyStrategy(),
        BoMcpOnlyStrategy(),
        BoMcpTargetMatchingStrategy(),
        ScreeningOnlyStrategy(),
        ScreeningThenBayesianStrategy(),
        ScreeningCalibrationBayesianStrategy(),
        ScreeningCalibrationBayesianValidationStrategy(),
        CalibrationModularV2LikeStrategy(),
        CalibrationConditionalVerifyStrategy(),
        ManualInputStrategy(),
        MultiTargetBayesianVerifiedStrategy(),
        PercentBudgetMultiTargetVerifiedStrategy(),
        RandomAllParamsStrategy(),
        VolumeParamCalibrateStrategy(),
        VolumeOaCalibrateStrategy(),
        VolumeOaCalibrateConditionalVerifyStrategy(),
    ]
    for strategy in strategies:
        strategy.bind_optimizer_registry(optimizer_registry)
    return StrategyRegistry(strategies)


DEFAULT_OPTIMIZER_REGISTRY = build_optimizer_registry()
DEFAULT_STRATEGY_REGISTRY = build_strategy_registry(DEFAULT_OPTIMIZER_REGISTRY)
