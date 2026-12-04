from importlib import import_module

__all__ = [
    "AxOptimizer",
    "AxUnavailableError",
    "generate_ax_suggestions",
    "BoMcpOptimizer",
    "BoMcpUnavailableError",
    "generate_bo_mcp_suggestions",
]

_MODULE_BY_NAME = {
    "AxOptimizer": ".ax_adapter",
    "AxUnavailableError": ".ax_adapter",
    "generate_ax_suggestions": ".ax_adapter",
    "BoMcpOptimizer": ".bo_mcp_adapter",
    "BoMcpUnavailableError": ".bo_mcp_adapter",
    "generate_bo_mcp_suggestions": ".bo_mcp_adapter",
}


def __getattr__(name: str):
    if name in _MODULE_BY_NAME:
        module = import_module(_MODULE_BY_NAME[name], __name__)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
