from __future__ import annotations

from typing import Any, Dict, Iterable


def is_suggestion_complete(*, requirements: Dict[str, Any], analyzed_results: Iterable[Dict[str, Any]]) -> bool:
    required_metrics = requirements.get("required_metrics", [])
    replicates = int(requirements.get("replicates", 1))
    if replicates <= 0 or not required_metrics:
        return True

    accepted_by_replicate: Dict[int, set[str]] = {}
    for item in analyzed_results:
        if not item.get("accepted", True):
            continue
        metric = item.get("metric")
        replicate_index = item.get("replicate_index")
        if metric is None or replicate_index is None:
            continue
        accepted_by_replicate.setdefault(int(replicate_index), set()).add(str(metric))

    complete_replicates = [
        replicate_index
        for replicate_index, metrics in accepted_by_replicate.items()
        if all(metric in metrics for metric in required_metrics)
    ]
    return len(complete_replicates) >= replicates


def round_completion(*, suggestions_total: int, suggestions_complete: int) -> Dict[str, int]:
    return {
        "suggestions_total": suggestions_total,
        "suggestions_complete": suggestions_complete,
    }
