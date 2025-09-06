# modules/outlier_handler.py
import pandas as pd

def apply_outlier_handling(goal_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    out_cfg = config.get("outlier_handling", {})
    if out_cfg.get("method") != "std_dev_cap":
        return goal_df

    ub, lb = out_cfg.get("upper_bound_sd"), out_cfg.get("lower_bound_sd")
    col = "GROWTH_EXPECTATION_BASELINE"
    group_cols = ["TEAM_ID", "PRODUCT_ID"]

    goal_df = goal_df.assign(
        GROUP_MEAN=pd.NA, GROUP_STD=pd.NA, UPPER_BOUND=pd.NA, LOWER_BOUND=pd.NA,
        OUTLIER_FLAG="No", GROWTH_CAPPED=goal_df["GROWTH_EXPECTATION"],
        GOAL_AFTER_CAP_FLOOR=goal_df["GOAL"], CHANGE_IN_GOAL=0.0, CHANGE_PERCENT=0.0
    )

    for _, group in goal_df.groupby(group_cols):
        idx, vals = group.index, group["GROWTH_EXPECTATION"]
        mean, std = vals.mean(), vals.std(ddof=1)
        up, low = mean + ub * std, mean - lb * std

        goal_df.loc[idx, ["GROUP_MEAN", "GROUP_STD", "UPPER_BOUND", "LOWER_BOUND"]] = [mean, std, up, low]

        outliers = (vals > up) | (vals < low)
        goal_df.loc[idx[outliers], "OUTLIER_FLAG"] = "Yes"

        capped = vals.clip(low, up)
        updated = group["GOAL"].copy()
        updated.loc[outliers] = group[col].loc[outliers] * (1 + capped.loc[outliers])
        goal_df.loc[idx, "GOAL_AFTER_CAP_FLOOR"] = updated

        delta = updated - group["GOAL"]
        goal_df.loc[idx, ["CHANGE_IN_GOAL", "CHANGE_PERCENT"]] = [delta, (delta / group["GOAL"]).fillna(0)]

    return goal_df
