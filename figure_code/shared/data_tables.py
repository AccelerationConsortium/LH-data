"""Locations and loaders of the data tables read by the figure scripts.

Every figure reads the CSV files under ``data/`` directly. Nothing is cached on
disk and no intermediate copies are written.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"

N9_MEASUREMENTS = DATA / "n9" / "measurements"
N9_TRIAL_SUMMARIES = DATA / "n9" / "trial_summaries"
N9_OPTIMIZED_SETTINGS = DATA / "n9" / "protocols" / "optimized_settings_by_campaign.csv"
N9_TWO_POINT_SESSION = N9_MEASUREMENTS / "two_point_session_calibration.csv"
STARLET_MEASUREMENTS = DATA / "starlet" / "measurements"

# Detail export of the 2 June 2026 two-point session (water, ethanol, DMSO, PVA-DMSO).
TWO_POINT_RUN_2_JUNE = "two_point_series_demo_details_20260602_183433.csv"

STRATEGY_FILE = {
    "S": "sobol_screening",
    "SB": "sobol_bayesian",
    "SBT": "tool_augmented_bayesian",
}


def campaign_file(campaign: str) -> str:
    """File name of one N9 campaign, e.g. ``water_SBT`` -> ``water__tool_augmented_bayesian.csv``."""
    liquid, condition = campaign.rsplit("_", 1)
    return f"{liquid}__{STRATEGY_FILE[condition]}.csv"


def n9_campaign_measurements(campaign: str) -> pd.DataFrame:
    """Individual transfers of one N9 campaign (``<liquid>_<S|SB|SBT>``)."""
    return pd.read_csv(N9_MEASUREMENTS / campaign_file(campaign))


def n9_trial_summary(campaign: str) -> pd.DataFrame:
    """Trial-level summary of one N9 campaign."""
    return pd.read_csv(N9_TRIAL_SUMMARIES / campaign_file(campaign))


@lru_cache(maxsize=1)
def _n9_all() -> pd.DataFrame:
    files = sorted(N9_MEASUREMENTS.glob("*.csv"))
    return pd.concat([pd.read_csv(path) for path in files], ignore_index=True)


def n9_measurements() -> pd.DataFrame:
    """All N9 transfers used in the manuscript, one row per transfer.

    The ``campaign`` column names the campaign (``water_SBT``, ``glycerol_S``, ...),
    the common baseline or the two-point session.
    """
    return _n9_all().copy()


def n9_optimized_settings(campaign: str) -> pd.Series:
    """Selected parameter set of one N9 campaign."""
    table = pd.read_csv(N9_OPTIMIZED_SETTINGS)
    rows = table[table["campaign"] == campaign]
    if rows.empty:
        raise FileNotFoundError(f"No optimized settings for campaign {campaign}")
    return rows.iloc[0]


def two_point_session(run: str = TWO_POINT_RUN_2_JUNE) -> pd.DataFrame:
    """Transfers of one two-point (overaspirate adjustment) run on the N9."""
    table = pd.read_csv(N9_TWO_POINT_SESSION)
    return table[table["source_detail_file"] == run].reset_index(drop=True)


def starlet_measurements(name: str) -> pd.DataFrame:
    """Individual transfers of one STARlet run; columns with no values are dropped."""
    return pd.read_csv(STARLET_MEASUREMENTS / name).dropna(axis=1, how="all")
