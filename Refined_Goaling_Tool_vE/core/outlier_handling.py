from pathlib import Path
from typing import Dict, Any
import pandas as pd
import numpy as np
import logging

LOG = logging.getLogger("outlier_handling")
LOG.setLevel(logging.INFO)


def _get_section(cfg: Dict[str, Any], name: str) -> Dict[str, Any]:
    """Case-insensitive retrieval of a top-level config section."""
    if not cfg:
        return {}
    up = name.upper()
    for k in cfg.keys():
        if str(k).upper() == up:
            return cfg[k]
    return {}


def _safe_eval_bound(expr: str, avg: float, std: float) -> float:
    """Evaluate an upper/lower bound expression that references Average_goal_growth and Standard_deviation.

    This evaluates a small expression like "Average_goal_growth*(1+(2*Standard_deviation))"
    with a restricted local environment. Returns NaN on failure.
    """
    if not expr or str(expr).strip() == "":
        return float("nan")
    local = {"Average_goal_growth": float(avg), "Standard_deviation": float(std), "np": np, "pd": pd}
    try:
        return float(eval(str(expr), {"__builtins__": None}, local))
    except Exception as e:
        LOG.warning("Failed to eval bound expression '%s': %s", expr, e)
        return float("nan")


def _safe_eval_series(expr: str, df: pd.DataFrame) -> pd.Series:
    """Evaluate an expression expected to return a Series aligned with df.

    Safe-ish: provides df, pd, np, range, len, round in the local env. Returns a Series of zeros on failure.
    """
    if not expr or str(expr).strip() == "":
        return pd.Series([0.0] * len(df), index=df.index)
    local_env = {"df": df, "pd": pd, "np": np, "range": range, "len": len, "round": round}
    try:
        res = eval(expr, {"__builtins__": None}, local_env)
    except Exception as e:
        LOG.warning("Failed to eval redistribution_metric expr '%s': %s", expr, e)
        return pd.Series([0.0] * len(df), index=df.index)
    if np.isscalar(res):
        return pd.Series([float(res)] * len(df), index=df.index)
    try:
        return pd.Series(res, index=df.index).astype(float)
    except Exception:
        return pd.Series(np.asarray(res, dtype=float), index=df.index)


def _choose_group_keys(df: pd.DataFrame) -> list:
    """Prefer TEAM_ID + PRODUCT_ID, then TEAM_ID, then TERR_ID, else empty."""
    if "TEAM_ID" in df.columns and "PRODUCT_ID" in df.columns:
        return ["TEAM_ID", "PRODUCT_ID"]
    if "TEAM_ID" in df.columns:
        return ["TEAM_ID"]
    if "TERR_ID" in df.columns:
        return ["TERR_ID"]
    return []


def apply_outlier_handling(cfg: Dict[str, Any], df: pd.DataFrame, out_dir: Path, *, debug: bool = True) -> pd.DataFrame:
    """Apply outlier handling and optional redistribution.

    Changes implemented per your requests:
    - Standard deviation (and average) are computed from the column
      `Pre_cap_floor_growth_expectation` using Excel-like STDEV (sample, ddof=1).
    - Upper and lower bounds are computed once (based on the above) and
      written to `UPPER_BOUND`/`LOWER_BOUND` columns.
    - Redistribution metric is evaluated once before iterations (not per iteration).
    - Iterations perform capping -> (optional) proportional redistribution -> integer balancing.
    - All redistributed goals are rounded to 0 decimals so differences remain integers.

    The function writes a debug workbook when debug=True.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ocfg = _get_section(cfg, "outlier_handling")
    method = str(ocfg.get("method") or "").strip().lower()
    if not method or "standard" not in method:
        LOG.info("Outlier handling not configured or uses a different method; skipping.")
        return df

    df = df.copy()
    pre_col = "Pre_cap_Floored_Goals"
    growth_expect_col = "Pre_cap_floor_growth_expectation"  # user-specified column used for avg/std
    baseline_growth_col = "Baseline_sales_growth_expectation"  # used to compute iter goals

    if pre_col not in df.columns:
        LOG.error("%s not found in dataframe; cannot run outlier handling.", pre_col)
        return df
    if growth_expect_col not in df.columns:
        LOG.error("%s not found in dataframe; cannot compute Average/STD.", growth_expect_col)
        return df
    if baseline_growth_col not in df.columns:
        LOG.error("%s not found in dataframe; cannot compute iteration goals.", baseline_growth_col)
        return df

    # pre total (scalar)
    pre_total = float(df[pre_col].sum(skipna=True))
    LOG.info("pre_cap_floor_national_goal = %.2f", pre_total)

    # iteration_count (safe parse allowing dicts or strings)
    raw_iter = ocfg.get("iteration_count", 1)
    if isinstance(raw_iter, dict):
        # try common keys
        raw_iter = raw_iter.get("expr") or raw_iter.get("value") or raw_iter.get("") or 1
    try:
        iteration_count = int(raw_iter)
    except Exception:
        iteration_count = 1
    iteration_count = max(1, iteration_count)
    LOG.info("Configured iteration_count = %d", iteration_count)

    # redistribution config
    red_cfg = ocfg.get("redistribution") or {}
    redistrib_flag = str(red_cfg.get("flag") or red_cfg.get("FLAG") or "No").strip().lower() == "yes"
    # find redistrib expression in common possible keys
    redistrib_expr = (
        red_cfg.get("redistribution_metric")
        or red_cfg.get("metric")
        or red_cfg.get("metric.expr")
        or ocfg.get("redistribution_metric")
        or ocfg.get("redistribution_metric_expr")
    )

    # upper/lower bound expressions (strings)
    upper_expr = None
    lower_expr = None
    ub_cfg = ocfg.get("upper_bound")
    lb_cfg = ocfg.get("lower_bound")
    if isinstance(ub_cfg, dict):
        upper_expr = ub_cfg.get("expr") or ub_cfg.get("EXPR")
    else:
        upper_expr = ub_cfg
    if isinstance(lb_cfg, dict):
        lower_expr = lb_cfg.get("expr") or lb_cfg.get("EXPR")
    else:
        lower_expr = lb_cfg

    # --- Compute Average and Standard deviation using Pre_cap_floor_growth_expectation (Excel STDEV sample) ---
    avg_growth = float(df[growth_expect_col].mean(skipna=True))
    std_growth = float(df[growth_expect_col].std(ddof=1, skipna=True))
    LOG.info("Average_goal_growth (from %s) = %.6f", growth_expect_col, avg_growth)
    LOG.info("Standard_deviation (from %s) = %.6f", growth_expect_col, std_growth)

    # compute global upper/lower bounds once
    up_bound = _safe_eval_bound(upper_expr, avg_growth, std_growth) if upper_expr else (avg_growth + 2 * std_growth)
    low_bound = _safe_eval_bound(lower_expr, avg_growth, std_growth) if lower_expr else (avg_growth - 2 * std_growth)
    LOG.info("Computed bounds -> LOWER_BOUND=%.6f UPPER_BOUND=%.6f", low_bound, up_bound)
    df["UPPER_BOUND"] = up_bound
    df["LOWER_BOUND"] = low_bound

    # --- Compute redistribution metric & allocation ONCE (if needed) ---
    if redistrib_flag:
        if not redistrib_expr:
            LOG.warning("Redistribution flag is YES but no redistribution_metric expression found; using uniform allocation.")
            metric = pd.Series(1.0, index=df.index)
        else:
            metric = _safe_eval_series(redistrib_expr, df).fillna(0).astype(float)
            if metric.sum(skipna=True) == 0:
                LOG.warning("Redistribution metric sums to zero; falling back to uniform allocation.")
                metric = pd.Series(1.0, index=df.index)
        alloc = metric / metric.sum(skipna=True)
        df["REDISTRIBUTION_METRIC"] = metric
        df["REDISTRIBUTION_ALLOC"] = alloc
        LOG.info("Redistribution metric computed (sum=%.3f)." , float(metric.sum(skipna=True)))
    else:
        alloc = pd.Series(1.0 / len(df), index=df.index)
        df["REDISTRIBUTION_METRIC"] = alloc * 0  # zeros
        df["REDISTRIBUTION_ALLOC"] = alloc

    # choose grouping keys for internal per-group actions if required (not used for global bounds)
    group_keys = _choose_group_keys(df)
    if group_keys:
        LOG.info("Group keys chosen for group-wise operations: %s", group_keys)

    # --- Iterations ---
    current_goals = df[pre_col].copy().astype(float)
    iteration_frames = {}

    for it in range(1, iteration_count + 1):
        LOG.info("Starting outlier iteration %d/%d", it, iteration_count)

        # compute row-wise growth for this iteration (based on current goals)
        denom = df[baseline_growth_col].replace({0: np.nan})
        iter_growth = (current_goals / denom - 1).replace([np.inf, -np.inf], np.nan)
        df[f"iter_{it}_growth"] = iter_growth

        # apply global bounds (we decided average/std are global)
        capped_growth = iter_growth.clip(lower=low_bound, upper=up_bound)
        df[f"iter_{it}_capped_growth"] = capped_growth

        # compute candidate iteration goals from capped growth and baseline
        iter_goals = (df[baseline_growth_col] * (1 + capped_growth)).round(0).fillna(0)
        df[f"iteration_{it}_cap_floor_goals"] = iter_goals

        iteration_total = float(iter_goals.sum(skipna=True))
        diff = iteration_total - pre_total
        LOG.info("iteration %d total = %.2f (pre_total=%.2f) diff=%.2f", it, iteration_total, pre_total, diff)

        # If redistribution is disabled just accept iter_goals as final
        if not redistrib_flag:
            LOG.info("Redistribution disabled; accepting iteration %d results.", it)
            current_goals = iter_goals.round(0)
            df[f"iteration_{it}_cap_floor_redistributed"] = current_goals
            iteration_frames[f"iteration_{it}"] = df[[pre_col, f"iteration_{it}_cap_floor_goals"]].copy()
            break

        # --- Proportional redistribution using precomputed alloc (same every iteration) ---
        # adjustment = -alloc * diff  (if diff > 0 we subtract; if diff < 0 we add)
        adjustment = (-alloc * diff)
        redistributed_float = (iter_goals + adjustment)
        redistributed = redistributed_float.round(0).astype(int)
        df[f"iteration_{it}_redistributed_prebalance"] = redistributed

        # balance integer residuals to match pre_total exactly
        redistributed_sum = int(redistributed.sum())
        residual = int(round(pre_total - redistributed_sum))
        LOG.info("After proportional redistribution sum=%d residual to fix=%d", redistributed_sum, residual)

        if residual != 0:
            # When residual > 0 we must add (pre_total > redistributed_sum): add to highest metric first
            # When residual < 0 we must subtract: remove from lowest metric first
            if residual > 0:
                rank_order = df["REDISTRIBUTION_METRIC"].sort_values(ascending=False).index.tolist()
            else:
                rank_order = df["REDISTRIBUTION_METRIC"].sort_values(ascending=True).index.tolist()

            to_apply = abs(residual)
            for j in range(to_apply):
                ridx = rank_order[j % len(rank_order)]
                redistributed.loc[ridx] += 1 if residual > 0 else -1
            LOG.info("Applied integer balancing of %d units", residual)

        # assign for next iteration
        current_goals = redistributed.astype(float)
        df[f"iteration_{it}_cap_floor_redistributed"] = current_goals
        iteration_frames[f"iteration_{it}"] = df[[pre_col, f"iteration_{it}_cap_floor_goals", f"iteration_{it}_cap_floor_redistributed"]].copy()

    # after iterations
    df["Capped_floored_goals"] = current_goals.round(0)
    df["CHANGE_IN_GOAL"] = (df["Capped_floored_goals"] - df[pre_col]).round(0)
    with np.errstate(divide="ignore", invalid="ignore"):
        denom = df[pre_col].replace({0: np.nan})
        df["CHANGE_PERCENT"] = ((df["CHANGE_IN_GOAL"] / denom).replace([np.inf, -np.inf], np.nan)).round(4)

    final_total = float(df["Capped_floored_goals"].sum(skipna=True))
    LOG.info("Final Capped_floored_goals total = %.2f (pre total = %.2f)", final_total, pre_total)

    # Debug write
    if debug:
        debug_path = out_dir / "outlier_handling_debug.xlsx"
        try:
            with pd.ExcelWriter(debug_path, engine="openpyxl") as writer:
                df.to_excel(writer, sheet_name="outlier_full", index=False)
                for name, fr in iteration_frames.items():
                    fr.to_excel(writer, sheet_name=name[:31], index=False)
                pd.DataFrame([{"pre_total": pre_total, "final_total": final_total, "iterations": iteration_count, "redistribution": bool(redistrib_flag)}]).to_excel(writer, sheet_name="meta", index=False)
            LOG.info("Wrote outlier debug workbook to %s", debug_path)
        except Exception as e:
            LOG.warning("Failed to write outlier debug workbook: %s", e)

    return df
