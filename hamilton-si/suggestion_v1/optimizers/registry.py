from __future__ import annotations

from typing import Iterable

from ..errors import NotFoundError
from .base import OptimizerBase


class OptimizerRegistry:
    def __init__(self, optimizers: Iterable[OptimizerBase] | None = None):
        self._optimizers: dict[str, OptimizerBase] = {}
        for optimizer in optimizers or ():
            self.register(optimizer)

    def register(self, optimizer: OptimizerBase) -> None:
        key = optimizer.key
        if key in self._optimizers:
            raise ValueError(f"Duplicate optimizer key: {key}")
        self._optimizers[key] = optimizer

    def get(self, key: str) -> OptimizerBase:
        if key not in self._optimizers:
            raise NotFoundError(f"Unsupported optimizer: {key}")
        return self._optimizers[key]

    def list_descriptors(self) -> list[dict[str, object]]:
        return [optimizer.descriptor().__dict__ for optimizer in self._optimizers.values()]

    def keys(self) -> list[str]:
        return list(self._optimizers.keys())
