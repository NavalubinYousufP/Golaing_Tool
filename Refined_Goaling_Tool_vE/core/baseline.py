# file: core/baseline.py
"""
Baseline preparation module (simple, well-commented).

Steps:
1. Load baseline, geo_details, and additional_factors sheets from the workbook
2. Normalize column names (UPPERCASE) for stable merging/evaluation
3. Merge step-by-step: baseline <- geo_details (if common cols), then <- additional_factors
4. Evaluate config-driven expressions into new columns
5. Calculate allocation columns (share of group totals)
6. Save debug Excel with inputs + final merged dataset
"""

from pathlib import Path
from typing import Dict, Any, Optional, List
import pandas as pd
import numpy as np
import logging

LOG = logging.getLogger("baseline")
LOG.setLevel(logging.INFO)


# -----------------------------
# Helpers
# -----------------------------
def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize dataframe column names to UPPERCASE and strip whitespace."""
    df = df.copy()
    df.columns = [str(c).strip().upper() for c in df.columns]
    return df


def _common_columns(left: pd.DataFrame, right: pd.DataFrame) -> List[str]:
    """Return common columns between two dataframes."""
    return sorted(set(left.columns) & set(right.columns))


def merge_on_common(left: pd.DataFrame, right: pd.DataFrame, left_name: str, right_name: str) -> pd.DataFrame:
    """Merge on common columns. If none, return left unchanged."""
    commons = _common_columns(left, right)
    if not commons:
        LOG.warning("No common columns between %s and %s, skipping merge.", left_name, right_name)
        return left
    LOG.info("Merging %s with %s on %s", left_name, right_name, commons)
    return left.merge(right, on=commons, how="left")


def _build_scalar_env(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Collect scalar values from config (make them available in eval)."""
    env = {}
    for sec, secval in cfg.items():
        if isinstance(secval, dict):
            for k, v in secval.items():
                if not isinstance(v, dict):
                    env[k.upper()] = v
                    env[k.lower()] = v
        else:
            env[sec.upper()] = secval
            env[sec.lower()] = secval
    return env


def _safe_eval_series(expr: str, df: pd.DataFrame, env: Dict[str, Any]) -> pd.Series:
    """Safely evaluate an expression returning a Series."""
    if not expr or str(expr).strip() == "":
        return pd.Series([np.nan] * len(df), index=df.index)

    local_env = {
        "df": df,
        "pd": pd,
        "np": np,
        "range": range,
        "len": len,
        "round": round,
        "min": min,
        "max": max,
        **env,
    }

    try:
        result = eval(str(expr), {"__builtins__": None}, local_env)
    except Exception as e:
        LOG.warning("Failed to eval '%s': %s", expr, e)
        return pd.Series([np.nan] * len(df), index=df.index)

    if np.isscalar(result):
        return pd.Series([result] * len(df), index=df.index)
    try:
        return pd.Series(result, index=df.index)
    except Exception:
        try:
            return pd.Series(np.asarray(result), index=df.index)
        except Exception:
            LOG.warning("Unsupported eval result for '%s'", expr)
            return pd.Series([np.nan] * len(df), index=df.index)


# -----------------------------
# Main baseline preparation
# -----------------------------
def prepare_baseline(
    cfg: Dict[str, Any],
    config_file: Optional[Path],
    out_dir: Path,
    *,
    debug: bool = True,
) -> pd.DataFrame:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # --- 1. Resolve input workbook ---
    input_path = Path(cfg["general"]["input_excel_file"])
    if not input_path.exists() and config_file:
        input_path = (Path(config_file).parent / input_path).resolve()
    LOG.info("Using input workbook: %s", input_path)

    # --- 2. Load sheets ---
    sheets = cfg["sheets"]
    df_base = _normalize_columns(pd.read_excel(input_path, sheet_name=sheets["baseline_sheet"]))
    df_geo = _normalize_columns(pd.read_excel(input_path, sheet_name=sheets["geo_detail_sheet"])) if sheets.get("geo_detail_sheet") else None

    add_sheet = cfg.get("Additional_components", {}).get("Additional_data_sheet")
    df_add = _normalize_columns(pd.read_excel(input_path, sheet_name=add_sheet)) if add_sheet else None

    # --- 3. Merge step-by-step ---
    df = df_base.copy()
    if df_geo is not None:
        df = merge_on_common(df, df_geo, "baseline", "geo_details")
    if df_add is not None:
        df = merge_on_common(df, df_add, "baseline+geo", "additional_factors")

    # --- 4. Evaluate baseline definitions ---
    env = _build_scalar_env(cfg)
    bdefs = cfg.get("baseline_definitions", {})

    if "NATIONAL_GOAL" in bdefs:
        expr = bdefs["NATIONAL_GOAL"].get("expr") if isinstance(bdefs["NATIONAL_GOAL"], dict) else bdefs["NATIONAL_GOAL"]
        df["Baseline_sales_for_National_goal"] = _safe_eval_series(expr, df, env)

    if "GROWTH_EXPECTATION" in bdefs:
        expr = bdefs["GROWTH_EXPECTATION"].get("expr") if isinstance(bdefs["GROWTH_EXPECTATION"], dict) else bdefs["GROWTH_EXPECTATION"]
        df["Baseline_sales_growth_expectation"] = _safe_eval_series(expr, df, env)

    for i in range(1, 4):
        key = f"EXTRA_METRIC_{i}"
        expr = bdefs.get(key, {}).get("expr") if isinstance(bdefs.get(key), dict) else bdefs.get(key, "")
        df[f"Extra_metric_{i}"] = _safe_eval_series(expr, df, env)

    # --- 5. Goal distributions ---
    gdefs = cfg.get("goal_distribution", {})
    for i in range(1, 4):
        key = f"GOAL_DISTRIBUTION_{i}"
        expr = gdefs.get(key, {}).get("expr") if isinstance(gdefs.get(key), dict) else gdefs.get(key, "")
        df[f"Baseline_sales_goal_distribution_{i}"] = _safe_eval_series(expr, df, env)

    # --- 6. Allocation columns ---
    if {"PRODUCT_ID", "TEAM_ID"} <= set(df.columns):
        group_keys = ["PRODUCT_ID", "TEAM_ID"]
    elif "TEAM_ID" in df.columns:
        group_keys = ["TEAM_ID"]
    elif "TERR_ID" in df.columns:
        group_keys = ["TERR_ID"]
    else:
        group_keys = []

    for i in range(1, 4):
        dist_col = f"Baseline_sales_goal_distribution_{i}"
        alloc_col = f"Goal_distribution_{i}_allocation"
        if dist_col in df.columns:
            if group_keys:
                group_total = df.groupby(group_keys)[dist_col].transform("sum")
                df[alloc_col] = df[dist_col].fillna(0) / group_total.replace(0, np.nan)
            else:
                total = df[dist_col].sum(skipna=True)
                df[alloc_col] = df[dist_col].fillna(0) / (total if total else 1)
        else:
            df[alloc_col] = 0.0

    # --- 7. Debug output ---
    if debug:
        debug_file = out_dir / "baseline_prepared.xlsx"
        with pd.ExcelWriter(debug_file, engine="openpyxl") as writer:
            df_base.to_excel(writer, sheet_name="raw_baseline", index=False)
            if df_geo is not None:
                df_geo.to_excel(writer, sheet_name="geo_details", index=False)
            if df_add is not None:
                df_add.to_excel(writer, sheet_name="additional_factors", index=False)
            df.to_excel(writer, sheet_name="merged_final", index=False)
        LOG.info("Wrote baseline debug file to %s", debug_file)

    LOG.info("Baseline preparation complete. Shape = %s", df.shape)
    return df
