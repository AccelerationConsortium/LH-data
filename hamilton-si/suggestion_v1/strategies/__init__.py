from importlib import import_module

__all__ = [
    "BudgetedBoMcpVerificationStrategy",
    "BudgetedSobolBayesianVerificationStrategy",
    "BayesianOnlyStrategy",
    "BoMcpOnlyStrategy",
    "BoMcpTargetMatchingStrategy",
    "ManualInputStrategy",
    "ScreeningOnlyStrategy",
    "ScreeningThenBayesianStrategy",
    "ScreeningCalibrationBayesianStrategy",
    "ScreeningCalibrationBayesianValidationStrategy",
    "CalibrationModularV2LikeStrategy",
    "CalibrationConditionalVerifyStrategy",
    "MultiTargetBayesianVerifiedStrategy",
    "PercentBudgetMultiTargetVerifiedStrategy",
    "RandomAllParamsStrategy",
]

_MODULE_BY_NAME = {
    "BudgetedBoMcpVerificationStrategy": ".budgeted_bo_mcp_verification",
    "BudgetedSobolBayesianVerificationStrategy": ".budgeted_sobol_bayesian_verification",
    "BayesianOnlyStrategy": ".bayesian_only",
    "BoMcpOnlyStrategy": ".bo_mcp_only",
    "BoMcpTargetMatchingStrategy": ".bo_mcp_target_matching",
    "ManualInputStrategy": ".manual_input",
    "ScreeningOnlyStrategy": ".screening_only",
    "ScreeningThenBayesianStrategy": ".screening_then_bayesian",
    "ScreeningCalibrationBayesianStrategy": ".screening_calibration_bayesian",
    "ScreeningCalibrationBayesianValidationStrategy": ".screening_calibration_bayesian_validation",
    "CalibrationModularV2LikeStrategy": ".calibration_modular_v2_like",
    "CalibrationConditionalVerifyStrategy": ".calibration_conditional_verify",
    "MultiTargetBayesianVerifiedStrategy": ".multi_target_bayesian_verified",
    "PercentBudgetMultiTargetVerifiedStrategy": ".percent_budget_multi_target_verified",
    "RandomAllParamsStrategy": ".random_all_params",
}


def __getattr__(name: str):
    if name in _MODULE_BY_NAME:
        module = import_module(_MODULE_BY_NAME[name], __name__)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
