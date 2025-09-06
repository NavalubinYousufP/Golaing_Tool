# modules/goal_distribution.py
import pandas as pd

METHOD_MAP = {
    "historical_contribution": "INDICATION_FACTOR_APPLIED_26_SUM",
    "growth": "GROWTH_SALES",
    "even": None,
}

def apply_goal_distribution(goal_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    methods = config.get("goal_distribution", [])
    goal_df["GOAL"] = 0.0

    for method_cfg in methods:
        name = method_cfg["method"].upper()
        for col in ["NATIONAL_GOAL_PART_", "_CONTRIBUTION", "_ALLOCATION"]:
            goal_df[f"{col.replace('_', '')}{name}"] = 0.0

    for (team, prod), seg in goal_df.groupby(["TEAM_ID", "PRODUCT_ID"]):
        nat_goal = seg["NATIONAL_GOAL"].iloc[0]

        for method_cfg in methods:
            method, weight = method_cfg["method"], method_cfg.get("weight", 0)
            name, part_goal = method.upper(), nat_goal * weight
            metric_col = METHOD_MAP.get(method)

            weights = seg[metric_col].fillna(0) if metric_col else pd.Series(1.0, index=seg.index)
            shares = weights / weights.sum() if weights.sum() > 0 else pd.Series(1.0 / len(seg), index=seg.index)
            alloc = shares * part_goal

            goal_df.loc[seg.index, f"NATIONAL_GOAL_PART_{name}"] = part_goal
            goal_df.loc[seg.index, f"{name}_CONTRIBUTION"] = shares
            goal_df.loc[seg.index, f"{name}_ALLOCATION"] = alloc
            goal_df.loc[seg.index, "GOAL"] += alloc

    goal_df["GROWTH_EXPECTATION"] = (goal_df["GOAL"] / goal_df["GROWTH_EXPECTATION_BASELINE"] - 1).round(4)
    return goal_df
