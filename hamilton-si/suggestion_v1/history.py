from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, Mapping):
        return dict(value.items())
    return {}


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


@dataclass(frozen=True)
class MetricObservation:
    metric: str
    value: float | None
    unit: str | None = None
    replicate_index: int | None = None
    observed_at: datetime | None = None
    accepted: bool = True
    analysis_method: str | None = None
    raw_result_id: int | None = None
    analyzed_result_id: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "MetricObservation":
        data = dict(payload.items())
        metadata = {
            key: value
            for key, value in data.items()
            if key
            not in {
                "metric",
                "value",
                "unit",
                "replicate_index",
                "observed_at",
                "accepted",
                "analysis_method",
                "raw_result_id",
                "analyzed_result_id",
            }
        }
        return cls(
            metric=str(data["metric"]),
            value=_optional_float(data.get("value")),
            unit=data.get("unit"),
            replicate_index=_optional_int(data.get("replicate_index")),
            observed_at=data.get("observed_at"),
            accepted=bool(data.get("accepted", True)),
            analysis_method=data.get("analysis_method"),
            raw_result_id=_optional_int(data.get("raw_result_id")),
            analyzed_result_id=_optional_int(data.get("analyzed_result_id")),
            metadata=metadata,
        )

    def to_detail_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "value": self.value,
            "unit": self.unit,
            "replicate_index": self.replicate_index,
            "observed_at": self.observed_at,
            "accepted": self.accepted,
            "analysis_method": self.analysis_method,
            "raw_result_id": self.raw_result_id,
            "analyzed_result_id": self.analyzed_result_id,
            **self.metadata,
        }


@dataclass(frozen=True)
class HistoryObservation:
    suggestion_id: int
    campaign_id: int | None
    stage_name: str
    stage_round: int
    target_index: int | None
    target_volume_ul: float | None
    params: dict[str, Any]
    fixed_context: dict[str, Any]
    metrics: tuple[MetricObservation, ...]
    completion_status: str
    status: str | None = None
    result_requirements: dict[str, Any] = field(default_factory=dict)
    suggestor_type: str | None = None
    created_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "HistoryObservation":
        data = dict(payload.items())
        fixed_context = _as_dict(data.get("fixed_context"))
        metrics = tuple(
            MetricObservation.from_mapping(item)
            for item in (data.get("analyzed_results") or data.get("metrics") or [])
        )
        completion = _as_dict(data.get("completion"))
        completion_status = data.get("completion_status")
        if completion_status is None:
            completion_status = "complete" if completion.get("is_complete") else "incomplete"
        metadata = {
            key: value
            for key, value in data.items()
            if key
            not in {
                "suggestion_id",
                "campaign_id",
                "stage_name",
                "stage_round",
                "target_index",
                "target_volume_ul",
                "params",
                "fixed_context",
                "analyzed_results",
                "metrics",
                "completion",
                "completion_status",
                "status",
                "result_requirements",
                "suggestor_type",
                "created_at",
            }
        }
        return cls(
            suggestion_id=int(data["suggestion_id"]),
            campaign_id=_optional_int(data.get("campaign_id")),
            stage_name=str(data.get("stage_name", "")),
            stage_round=int(data.get("stage_round", 0)),
            target_index=_optional_int(data.get("target_index", fixed_context.get("target_index"))),
            target_volume_ul=_optional_float(data.get("target_volume_ul", fixed_context.get("target_volume_ul"))),
            params=_as_dict(data.get("params")),
            fixed_context=fixed_context,
            metrics=metrics,
            completion_status=str(completion_status),
            status=data.get("status"),
            result_requirements=_as_dict(data.get("result_requirements")),
            suggestor_type=data.get("suggestor_type"),
            created_at=data.get("created_at"),
            metadata=metadata,
        )

    def metric_values(self, metric: str, *, accepted_only: bool = True) -> list[float]:
        values: list[float] = []
        for item in self.metrics:
            if item.metric != metric:
                continue
            if accepted_only and not item.accepted:
                continue
            if item.value is None:
                continue
            values.append(float(item.value))
        return values

    def is_complete(self) -> bool:
        return self.completion_status == "complete"

    def to_detail_dict(self) -> dict[str, Any]:
        return {
            "suggestion_id": self.suggestion_id,
            "campaign_id": self.campaign_id,
            "stage_name": self.stage_name,
            "stage_round": self.stage_round,
            "target_index": self.target_index,
            "target_volume_ul": self.target_volume_ul,
            "params": dict(self.params),
            "fixed_context": dict(self.fixed_context),
            "suggestor_type": self.suggestor_type,
            "result_requirements": dict(self.result_requirements),
            "status": self.status,
            "created_at": self.created_at,
            "analyzed_results": [item.to_detail_dict() for item in self.metrics],
            "completion": {"is_complete": self.is_complete()},
            **self.metadata,
        }


@dataclass(frozen=True)
class CampaignHistory:
    observations: tuple[HistoryObservation, ...] = ()

    def __iter__(self):
        return iter(self.observations)

    def __len__(self) -> int:
        return len(self.observations)

    def __getitem__(self, item):
        return self.observations[item]

    def completed(self) -> "CampaignHistory":
        return CampaignHistory(tuple(item for item in self.observations if item.is_complete()))

    def for_stage(self, *stage_names: str) -> "CampaignHistory":
        names = {name for name in stage_names}
        return CampaignHistory(tuple(item for item in self.observations if item.stage_name in names))

    def for_target(self, target_index: int) -> "CampaignHistory":
        return CampaignHistory(tuple(item for item in self.observations if item.target_index == target_index))

    def up_to_stage_round(self, stage_round: int) -> "CampaignHistory":
        return CampaignHistory(tuple(item for item in self.observations if item.stage_round <= stage_round))

    def to_detail_dicts(self) -> list[dict[str, Any]]:
        return [item.to_detail_dict() for item in self.observations]


def history_from_suggestion_details(items: Sequence[Mapping[str, Any]]) -> CampaignHistory:
    return CampaignHistory(tuple(HistoryObservation.from_mapping(item) for item in items))


def ensure_campaign_history(value: CampaignHistory | Sequence[Any] | None) -> CampaignHistory:
    if isinstance(value, CampaignHistory):
        return value
    if value is None:
        return CampaignHistory(())
    observations: list[HistoryObservation] = []
    for item in value:
        if isinstance(item, HistoryObservation):
            observations.append(item)
        elif isinstance(item, Mapping):
            observations.append(HistoryObservation.from_mapping(item))
        else:
            raise TypeError(f"Unsupported history item: {type(item)!r}")
    return CampaignHistory(tuple(observations))


def summarize_history_item(item: HistoryObservation | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(item, HistoryObservation):
        return item.to_detail_dict()
    return HistoryObservation.from_mapping(item).to_detail_dict()
