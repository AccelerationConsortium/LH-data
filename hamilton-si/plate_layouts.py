"""Shared plate layout definitions for deck DB and PyLabRobot."""

from __future__ import annotations

from typing import Literal, TYPE_CHECKING

PlateLayoutName = Literal["96", "12", "6", "8trough"]

LAYOUT_WELL_COUNTS: dict[str, int] = {"96": 96, "12": 12, "6": 6, "8trough": 8}
LAYOUT_LABELS: dict[str, str] = {
    "96": "96-well plate",
    "12": "12-well plate",
    "6": "6-well plate",
    "8trough": "8-trough reservoir (A1–A8)",
}


def well_positions(layout_name: str) -> list[tuple[str, int]]:
    if layout_name == "8trough":
        return [("A", col) for col in range(1, 9)]
    if layout_name == "6":
        rows = [chr(code) for code in range(ord("A"), ord("B") + 1)]
        cols = list(range(1, 4))
    elif layout_name == "12":
        rows = [chr(code) for code in range(ord("A"), ord("C") + 1)]
        cols = list(range(1, 5))
    else:
        rows = [chr(code) for code in range(ord("A"), ord("H") + 1)]
        cols = list(range(1, 13))
    return [(row, col) for row in rows for col in cols]


def layout_from_well_count(well_count: int) -> PlateLayoutName:
    if well_count == 8:
        return "8trough"
    if well_count <= 6:
        return "6"
    if well_count <= 12:
        return "12"
    return "96"


def layout_from_well_positions_param(well_positions: int | None) -> PlateLayoutName:
    if well_positions == 8:
        return "8trough"
    if well_positions == 6:
        return "6"
    if well_positions == 12:
        return "12"
    return "96"


def infer_layout_from_codes(rows: list[dict], code_key: str = "well_code") -> PlateLayoutName:
    if not rows:
        return "96"
    codes = [str(item.get(code_key) or "") for item in rows]
    if len(rows) == 8 and codes and all(
        code[:1] == "A" and code[1:].isdigit() and 1 <= int(code[1:]) <= 8 for code in codes
    ):
        return "8trough"
    if len(rows) <= 6 and codes and all(
        code[:1] in {"A", "B"} and code[1:].isdigit() and int(code[1:]) <= 3 for code in codes
    ):
        return "6"
    if len(rows) <= 12 and codes and all(
        code[:1] in {"A", "B", "C"} and code[1:].isdigit() and int(code[1:]) <= 4 for code in codes
    ):
        return "12"
    return "96"


DEFAULT_STOCK_VOLUME_UL: dict[str, float] = {
    "96": 0.0,
    "12": 7000.0,
    "6": 16800.0,
    "8trough": 15000.0,
}


def _create_8trough_plate(name: str):
    from labware_8trough import custom_8trough_4group_plate

    return custom_8trough_4group_plate(name=name)


def create_plr_plate(layout_name: str, name: str, *, role: str = "work"):
    """Create a PyLabRobot plate resource for the given layout and role."""
    if layout_name == "8trough":
        return _create_8trough_plate(name)

    from pylabrobot.resources import (
        Cor_96_wellplate_360ul_Fb,
        Cor_Cos_12_wellplate_6900ul_Fb,
        Cor_Cos_6_wellplate_16800ul_Fb,
    )

    if role == "stock":
        if layout_name == "8trough":
            return _create_8trough_plate(name)
        if layout_name == "6":
            return Cor_Cos_6_wellplate_16800ul_Fb(name=name)
        return Cor_Cos_12_wellplate_6900ul_Fb(name=name)

    if layout_name == "6":
        return Cor_Cos_6_wellplate_16800ul_Fb(name=name)
    if layout_name == "12":
        return Cor_Cos_12_wellplate_6900ul_Fb(name=name)
    return Cor_96_wellplate_360ul_Fb(name=name)


if TYPE_CHECKING:
    from pylabrobot.resources.plate import Plate
