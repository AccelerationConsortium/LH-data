"""Placeholder 8-trough reservoir for plate-layout helpers.

The dimensions below are synthetic. Replace them with your own reservoir
drawing before using this definition on hardware.
"""

from __future__ import annotations

from typing import Optional

from pylabrobot.resources.coordinate import Coordinate
from pylabrobot.resources.height_volume_functions import (
    compute_height_from_volume_rectangle,
    compute_volume_from_height_rectangle,
)
from pylabrobot.resources.plate import Lid, Plate
from pylabrobot.resources.well import CrossSectionType, Well, WellBottomType

NUM_TROUGHS = 8
GROUP_SIZE = 2
NUM_GROUPS = NUM_TROUGHS // GROUP_SIZE


def _trough_center_x_positions(
    *,
    dx: float,
    trough_inner_width: float,
    within_pair_cc: float,
    group_first_cc: float,
) -> list[float]:
    """Return center-x (mm) for troughs A1..A8."""
    first_cx = dx + trough_inner_width / 2.0
    positions: list[float] = []
    for group in range(NUM_GROUPS):
        group_first_cx = first_cx + group * group_first_cc
        positions.append(group_first_cx)
        positions.append(group_first_cx + within_pair_cc)
    return positions


def _build_8trough_ordered_items(
    *,
    dx: float,
    dy: float,
    dz: float,
    trough_inner_width: float,
    trough_inner_length: float,
    trough_depth: float,
    trough_max_volume: float,
    within_pair_cc: float,
    group_first_cc: float,
    material_z_thickness: float,
) -> dict[str, Well]:
    center_xs = _trough_center_x_positions(
        dx=dx,
        trough_inner_width=trough_inner_width,
        within_pair_cc=within_pair_cc,
        group_first_cc=group_first_cc,
    )

    items: dict[str, Well] = {}
    for index, center_x in enumerate(center_xs, start=1):
        well_id = f"A{index}"
        bottom_left_x = center_x - trough_inner_width / 2.0
        well = Well(
            name=f"well_{well_id}",
            size_x=trough_inner_width,
            size_y=trough_inner_length,
            size_z=trough_depth,
            bottom_type=WellBottomType.FLAT,
            max_volume=trough_max_volume,
            cross_section_type=CrossSectionType.RECTANGLE,
            compute_volume_from_height=lambda h, lw=trough_inner_length, ww=trough_inner_width: (
                compute_volume_from_height_rectangle(h, lw, ww)
            ),
            compute_height_from_volume=lambda v, lw=trough_inner_length, ww=trough_inner_width: (
                compute_height_from_volume_rectangle(v, lw, ww)
            ),
            material_z_thickness=material_z_thickness,
        )
        well.location = Coordinate(x=bottom_left_x, y=dy, z=dz)
        items[well_id] = well
    return items


def custom_8trough_4group_plate(
    name: str,
    lid: Optional[Lid] = None,
) -> Plate:
    """8-trough reservoir: A1–A8 in one row, grouped (1,2)-(3,4)-(5,6)-(7,8)."""

    plate_size_x = 128.0
    plate_size_y = 86.0
    plate_size_z = 40.0
    trough_inner_length = 70.0
    trough_inner_width = 10.0
    trough_depth = 30.0
    trough_max_volume = 15000.0
    dx = 10.0
    dy = (plate_size_y - trough_inner_length) / 2.0
    dz = 2.0
    within_pair_cc = 12.0
    group_first_cc = 28.0
    material_z_thickness = 1.0

    return Plate(
        name=name,
        size_x=plate_size_x,
        size_y=plate_size_y,
        size_z=plate_size_z,
        lid=lid,
        model=custom_8trough_4group_plate.__name__,
        ordered_items=_build_8trough_ordered_items(
            dx=dx,
            dy=dy,
            dz=dz,
            trough_inner_width=trough_inner_width,
            trough_inner_length=trough_inner_length,
            trough_depth=trough_depth,
            trough_max_volume=trough_max_volume,
            within_pair_cc=within_pair_cc,
            group_first_cc=group_first_cc,
            material_z_thickness=material_z_thickness,
        ),
    )
