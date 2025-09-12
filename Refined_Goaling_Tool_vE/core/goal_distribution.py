# file: core/goal_distribution.py
import logging
from typing import Dict, Any
import pandas as pd
import numpy as np

LOG = logging.getLogger("goal_distribution")
LOG.setLevel(logging.INFO)


def _safe_eval_series(expr: str, df: pd.DataFrame) -> pd.Series:
    if not expr or str(expr).strip() == "":
        return pd.Series([np.nan] * len(df), index=df.index)

    local_env = {"df": df, "pd": pd, "np": np, "range": range}
    try:
        result = eval(expr, {"__builtins__": None}, local_env)
    except Exception as e:
        LOG.warning("Failed to eval expression %s: %s", expr, e)
        return pd.Series([np.nan] * len(df), index=df.index)

    if np.isscalar(result):
        return pd.Series([result] * len(df), index=df.index)
    return pd.Series(result, index=df.index)


def calculate_goal_distribution(
    cfg: Dict[str, Any],
    df: pd.DataFrame,
    national_goal: float,
    out_dir: str,
    *,
    debug: bool = True,
) -> pd.DataFrame:
    gdefs = cfg.get("goal_distribution", {})  # <-- lowercase
    df = df.copy()

    dist_values = []
    for i in range(1, 4):
        key = f"GOAL_DISTRIBUTION_{i}"
        if key not in gdefs:
            continue

        gcfg = gdefs[key]
        expr = gcfg.get("expr", "")   # <-- lowercase
        weight = gcfg.get("weight", None)

        if not expr or not weight:
            continue

        LOG.info("Evaluating %s with weight=%s", key, weight)
        base_series = _safe_eval_series(expr, df)

        alloc_col = f"Goal_distribution_{i}_allocation"
        if alloc_col not in df.columns:
            LOG.warning("Missing allocation column %s, skipping", alloc_col)
            continue

        df[f"{key}_value"] = (
            df[alloc_col].fillna(0)
            * float(weight)
            * national_goal
        )
        
        LOG.info("%s -> mean=%s sum=%s",
                 key,
                 df[f"{key}_value"].mean(skipna=True),
                 df[f"{key}_value"].sum(skipna=True))

        dist_values.append(df[f"{key}_value"])

    # Pre-cap floored goals
    if dist_values:
        df["Pre_cap_Floored_Goals"] = sum(dist_values).round(0)
    else:
        df["Pre_cap_Floored_Goals"] = 0

    # Growth expectation row-wise
    if "Baseline_sales_growth_expectation" in df.columns:
        df["Pre_cap_floor_growth_expectation"] = (
            (df["Pre_cap_Floored_Goals"] / df["Baseline_sales_growth_expectation"] - 1)
            .replace([np.inf, -np.inf], np.nan)
            .round(4)
        )
    else:
        df["Pre_cap_floor_growth_expectation"] = np.nan

    # Debug dump
    if debug:
        out_path = f"{out_dir}/goal_distribution.xlsx"
        with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
            df.to_excel(writer, sheet_name="goal_distribution", index=False)
        LOG.info("Wrote goal distribution file to %s", out_path)

    return df
