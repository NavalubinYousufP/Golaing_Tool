# file: core/national_goal.py
"""
National goal calculation module.

Supports multiple methods:
- Brand_forecast_growth_based: NATIONAL_GOAL_BASELINE * (1 + goal_growth_percent)
- Direct_national_goal: direct numeric value from config expr
"""

import logging
import pandas as pd
import numpy as np
from typing import Dict, Any

LOG = logging.getLogger("national_goal")
LOG.setLevel(logging.INFO)


def calculate_national_goal(cfg: Dict[str, Any], df: pd.DataFrame) -> float:
    """
    Calculate the national goal based on config and baseline data.

    Parameters
    ----------
    cfg : dict
        Config dictionary (case-insensitive, already normalized).
    df : pd.DataFrame
        Prepared baseline dataframe.

    Returns
    -------
    float
        National goal value.
    """
    ng_cfg = cfg.get("NATIONAL_GOAL", {})

    method = str(ng_cfg.get("METHOD", "")).strip()
    expr = ng_cfg.get("EXPR", None)

    LOG.info("National goal config -> method=%s, expr=%s", method, expr)

    # --- Method 1: Brand_forecast_growth_based ---
    if method.lower() == "brand_forecast_growth_based":
        baseline_sum = df["Baseline_sales_for_National_goal"].sum(skipna=True)

        # Use config growth percent if available, else fallback to df column
        growth_pct = cfg.get("GOAL", {}).get("GOAL_GROWTH_PERCENT", None)
        try:
            growth_pct = float(growth_pct)
        except Exception:
            growth_pct = np.nan

        if pd.isna(growth_pct) or growth_pct == 0:
            growth_pct = df["Baseline_sales_growth_expectation"].mean(skipna=True)

        national_goal = baseline_sum * (1 + growth_pct)

        LOG.info(
            "Brand_forecast_growth_based -> baseline_sum=%.2f, growth_pct=%.4f, national_goal=%.2f",
            baseline_sum,
            growth_pct,
            national_goal,
        )
        return float(national_goal)

    # --- Method 2: Direct_national_goal ---
    if method.lower() == "direct_national_goal":
        try:
            val = float(expr)
            LOG.info("Direct_national_goal -> using direct value %.2f", val)
            return val
        except Exception as e:
            LOG.error("Direct_national_goal expr is invalid: %s", e)
            return np.nan

    # --- Unknown method ---
    LOG.error("Unknown national goal method: %s", method)
    return np.nan
