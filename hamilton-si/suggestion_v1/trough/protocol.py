from __future__ import annotations

import csv
import io
from typing import Any, Dict, Iterable, List, Mapping

PROTOCOL_NAME = "trough_serial"
TROUGH_LAYOUT_NAME = "8trough"
DEFAULT_TROUGH_DECK_LOCATION = "B1"
EXECUTION_TROUGH_TO_SCALE = "trough_to_scale"
EXECUTION_TROUGH_COLUMN = "trough_column"

# Example deck slots. Override them per campaign with execution.source_deck_location,
# execution.dest_deck_location, and execution.tip_deck_location.
DEFAULT_SOURCE_DECK = "B1"
DEFAULT_DEST_DECK = "B2"
DEFAULT_TIP_DECK = "D2"
DEFAULT_CHANNELS = [1, 2, 3, 4]

CSV_COLUMNS = (
    "step",
    "source_trough",
    "dest_well",
    "volume_ul",
    "flow_rate_aspirate",
    "flow_rate_dispense",
    "settling_time_aspirate",
    "settling_time_dispense",
    "swap_speed",
    "transport_air_volume",
    "blow_out_air_volume",
    "overaspirate_vol",
)

# Example liquid ids for a fresh database. Replace the keys with the
# liquid_id values in your own liquids table. The names are labels only.
LIQUID_TROUGH_LAYOUT: Dict[int, Dict[str, Any]] = {
    1: {
        "name": "water",
        "source_trough": "A1",
        "volume_columns": {70: 1, 100: 2, 150: 3, 200: 4},
        "step_offset": 4,
    },
    2: {
        "name": "ethanol",
        "source_trough": "A2",
        "volume_columns": {70: 5, 100: 6, 150: 7, 200: 8},
        "step_offset": 8,
    },
    3: {
        "name": "glycerol",
        "source_trough": "A3",
        "volume_columns": {70: 9, 100: 10, 150: 11, 200: 12},
        "step_offset": 0,
    },
}

DEFAULT_VOLUME_ORDER = [70.0, 100.0, 150.0, 200.0]
ROW_LETTERS = ("A", "B", "C", "D")


def liquid_trough_layout(liquid_id: int) -> Dict[str, Any]:
    if int(liquid_id) not in LIQUID_TROUGH_LAYOUT:
        raise ValueError(f"No trough layout configured for liquid_id={liquid_id}")
    return dict(LIQUID_TROUGH_LAYOUT[int(liquid_id)])


def dest_column_for_volume(*, liquid_id: int, volume_ul: float) -> int:
    layout = liquid_trough_layout(liquid_id)
    volume_map = {float(key): int(value) for key, value in layout["volume_columns"].items()}
    if float(volume_ul) not in volume_map:
        raise ValueError(
            f"Volume {volume_ul} uL has no trough dest column for liquid_id={liquid_id}; "
            f"known volumes: {sorted(volume_map)}"
        )
    return volume_map[float(volume_ul)]


def dest_wells_for_column(column: int) -> List[str]:
    return [f"{row}{column}" for row in ROW_LETTERS]


def dest_wells_for_volume(*, liquid_id: int, volume_ul: float) -> List[str]:
    return dest_wells_for_column(dest_column_for_volume(liquid_id=liquid_id, volume_ul=volume_ul))


def _execution_deck_locations(override_config: Mapping[str, Any] | None) -> Dict[str, str]:
    execution = dict((override_config or {}).get("execution") or {})
    return {
        "source_deck_location": str(execution.get("source_deck_location", DEFAULT_SOURCE_DECK)),
        "dest_deck_location": str(execution.get("dest_deck_location", DEFAULT_DEST_DECK)),
        "tip_deck_location": str(execution.get("tip_deck_location", DEFAULT_TIP_DECK)),
    }


def build_trough_execution_context(
    *,
    liquid_id: int,
    target_volume_ul: float,
    override_config: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """Build executor-facing trough geometry for one target volume."""

    layout = liquid_trough_layout(liquid_id)
    decks = _execution_deck_locations(override_config)
    execution = dict((override_config or {}).get("execution") or {})
    mode = str(execution.get("protocol", EXECUTION_TROUGH_TO_SCALE))
    source_trough = str(layout["source_trough"])
    dest_wells = dest_wells_for_volume(liquid_id=liquid_id, volume_ul=target_volume_ul)
    context: Dict[str, Any] = {
        "protocol": mode,
        "liquid_id": int(liquid_id),
        "liquid_name": layout.get("name"),
        "source_trough": source_trough,
        "source_wells": [source_trough],
        "dest_wells": dest_wells,
        "tip_wells": list(dest_wells),
        "channels": list(execution.get("channels") or DEFAULT_CHANNELS),
        **decks,
    }
    if mode == EXECUTION_TROUGH_TO_SCALE:
        context["measure_channel"] = int(execution.get("measure_channel", 1))
    return context


def trough_execution_enabled(override_config: Mapping[str, Any] | None) -> bool:
    execution = dict((override_config or {}).get("execution") or {})
    protocol = str(execution.get("protocol") or "")
    return protocol in {EXECUTION_TROUGH_TO_SCALE, EXECUTION_TROUGH_COLUMN, PROTOCOL_NAME}


def _param_value(params: Mapping[str, Any], key: str) -> Any:
    return params.get(key)


def _channel_rows_for_volume(
    *,
    step: int,
    liquid_id: int,
    volume_ul: float,
    params: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    layout = liquid_trough_layout(liquid_id)
    source_trough = str(layout["source_trough"])
    dest_wells = dest_wells_for_volume(liquid_id=liquid_id, volume_ul=volume_ul)
    rows: List[Dict[str, Any]] = []
    for dest_well in dest_wells:
        rows.append(
            {
                "step": step,
                "source_trough": source_trough,
                "dest_well": dest_well,
                "volume_ul": float(volume_ul),
                "flow_rate_aspirate": _param_value(params, "flow_rate_aspirate"),
                "flow_rate_dispense": _param_value(params, "flow_rate_dispense"),
                "settling_time_aspirate": _param_value(params, "settling_time_aspirate"),
                "settling_time_dispense": _param_value(params, "settling_time_dispense"),
                "swap_speed": _param_value(params, "swap_speed"),
                "transport_air_volume": _param_value(params, "transport_air_volume"),
                "blow_out_air_volume": _param_value(params, "blow_out_air_volume"),
                "overaspirate_vol": _param_value(params, "overaspirate_vol"),
            }
        )
    return rows


def export_liquid_trough_rows(
    *,
    liquid_id: int,
    tuned_params_by_volume: Mapping[Any, Mapping[str, Any]],
    volume_order: Iterable[float] | None = None,
    step_numbers: Iterable[int] | None = None,
) -> List[Dict[str, Any]]:
    """Export four trough-serial steps (one volume each) for a single liquid."""

    layout = liquid_trough_layout(liquid_id)
    volumes = list(volume_order or DEFAULT_VOLUME_ORDER)
    if step_numbers is None:
        base_step = int(layout.get("step_offset", 0))
        steps = [base_step + index + 1 for index in range(len(volumes))]
    else:
        steps = list(step_numbers)
    if len(steps) != len(volumes):
        raise ValueError("step_numbers length must match volume_order length")

    rows: List[Dict[str, Any]] = []
    for step, volume_ul in zip(steps, volumes):
        key = str(float(volume_ul))
        alt_key = str(int(volume_ul)) if float(volume_ul).is_integer() else key
        params = dict(
            tuned_params_by_volume.get(key)
            or tuned_params_by_volume.get(alt_key)
            or tuned_params_by_volume.get(float(volume_ul))
            or {}
        )
        if not params:
            raise ValueError(f"Missing tuned params for {volume_ul} uL (liquid_id={liquid_id})")
        rows.extend(
            _channel_rows_for_volume(
                step=step,
                liquid_id=liquid_id,
                volume_ul=float(volume_ul),
                params=params,
            )
        )
    return rows


def export_trough_recipe_rows(
    *,
    tuned_by_liquid: Mapping[int, Mapping[Any, Mapping[str, Any]]],
    volume_order: Iterable[float] | None = None,
) -> List[Dict[str, Any]]:
    """Export the full 12-step trough recipe when params exist for water, ethanol, and glycerol."""

    rows: List[Dict[str, Any]] = []
    for liquid_id in (2, 3, 8):
        if int(liquid_id) not in tuned_by_liquid:
            continue
        rows.extend(
            export_liquid_trough_rows(
                liquid_id=int(liquid_id),
                tuned_params_by_volume=tuned_by_liquid[int(liquid_id)],
                volume_order=volume_order,
            )
        )
    return rows


def render_trough_csv(rows: Iterable[Mapping[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column) for column in CSV_COLUMNS})
    return buffer.getvalue()
