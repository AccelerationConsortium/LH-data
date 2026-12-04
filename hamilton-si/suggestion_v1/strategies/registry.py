from __future__ import annotations

from typing import Iterable

from ..errors import NotFoundError


class StrategyRegistry:
    def __init__(self, strategies: Iterable[object] | None = None):
        self._strategies: dict[str, object] = {}
        for strategy in strategies or ():
            self.register(strategy)

    def register(self, strategy: object) -> None:
        key = getattr(strategy, "name", None)
        if not key:
            raise ValueError("Strategy must define a non-empty name")
        if key in self._strategies:
            raise ValueError(f"Duplicate strategy key: {key}")
        self._strategies[key] = strategy

    def get(self, key: str):
        if key not in self._strategies:
            raise NotFoundError(f"Unsupported strategy: {key}")
        return self._strategies[key]

    def list_descriptors(self) -> list[dict[str, object]]:
        items: list[dict[str, object]] = []
        for strategy in self._strategies.values():
            descriptor = getattr(strategy, "descriptor")()
            items.append(descriptor)
        return items

    def items(self) -> dict[str, object]:
        return dict(self._strategies)
