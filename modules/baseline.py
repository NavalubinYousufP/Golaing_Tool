# modules/baseline.py
import pandas as pd

def prepare_baseline(baseline_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    baseline_df.columns = baseline_df.columns.str.upper()
    sales_cols = [c for c in baseline_df.columns if c.startswith("PROD_SALES_")]

    baseline_df["LATEST_13_SUM"] = baseline_df[sales_cols[:13]].sum(axis=1).round(0)
    baseline_df["PRIOR_13_SUM"] = baseline_df[sales_cols[13:26]].sum(axis=1).round(0)
    baseline_df["LATEST_26_SUM"] = baseline_df[sales_cols[:26]].sum(axis=1).round(0)

    input_file = f"data/{config['general']['input_excel_file']}"
    ind_cfg = config.get("national_goal_calculation", {})
    merge_col = ind_cfg.get("indication_merge_column", "TERR_ID").upper()
    factor_col = ind_cfg.get("indication_column", "indication_factor").upper()
    sheet = ind_cfg.get("indication_sheet", "indication_factor")

    try:
        ind_df = pd.read_excel(input_file, sheet_name=sheet).rename(str.upper, axis=1)
        baseline_df = baseline_df.merge(ind_df[[merge_col, factor_col]], on=merge_col, how="left")
        baseline_df[factor_col] = baseline_df[factor_col].fillna(1)

        baseline_df["BASELINE_SALES_FOR_NATIONAL_GOAL"] = baseline_df["LATEST_13_SUM"] * baseline_df[factor_col]
        baseline_df["INDICATION_FACTOR_APPLIED_CURR13"] = baseline_df["LATEST_13_SUM"] * baseline_df[factor_col]
        baseline_df["INDICATION_FACTOR_APPLIED_PRIOR13"] = baseline_df["PRIOR_13_SUM"] * baseline_df[factor_col]
        baseline_df["INDICATION_FACTOR_APPLIED_26_SUM"] = (baseline_df["LATEST_26_SUM"] * baseline_df[factor_col]).round(0)

        base_col = config.get("goal_setting", {}).get("growth_baseline_column", "INDICATION_FACTOR_APPLIED_CURR13").upper()
        baseline_df["GROWTH_EXPECTATION_BASELINE"] = baseline_df.get(base_col, baseline_df["INDICATION_FACTOR_APPLIED_CURR13"]).round(0)

        prior = baseline_df["INDICATION_FACTOR_APPLIED_PRIOR13"].replace(0, pd.NA)
        baseline_df["GROWTH_SALES"] = (
            baseline_df["INDICATION_FACTOR_APPLIED_CURR13"] *
            (1 + ((baseline_df["INDICATION_FACTOR_APPLIED_CURR13"] - baseline_df["INDICATION_FACTOR_APPLIED_PRIOR13"]) / prior).round(4))
        ).round(0)

    except Exception as e:
        print("⚠️ Indication factor merge failed:", e)
        baseline_df["BASELINE_SALES_FOR_NATIONAL_GOAL"] = baseline_df["LATEST_13_SUM"]
        baseline_df["INDICATION_FACTOR_APPLIED_CURR13"] = baseline_df["LATEST_13_SUM"]
        baseline_df["INDICATION_FACTOR_APPLIED_PRIOR13"] = baseline_df["PRIOR_13_SUM"]
        baseline_df["GROWTH_SALES"] = pd.NA

    if "LEVEL_ID" in baseline_df.columns:
        baseline_df.loc[baseline_df["LEVEL_ID"] != 1, "BASELINE_SALES_FOR_NATIONAL_GOAL"] = 0

    return baseline_df
