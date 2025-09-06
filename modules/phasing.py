# modules/phasing.py
import pandas as pd

def apply_forecast_proportional_phasing(goal_df, config):
    fc = pd.read_excel(
    f"data/{config['general']['input_excel_file']}",
    sheet_name=config["forecast_sheet"]
)

    fc.columns = [str(c) for c in fc.columns]

    month_cols = [c for c in fc if c.upper() != "TERR_ID"]
    if not month_cols:
        raise ValueError("No forecast month columns found.")

    labels = {c: pd.to_datetime(c, errors="coerce").strftime("%b-%Y") if pd.to_datetime(c, errors="coerce") else c for c in month_cols}

    values, total = fc.iloc[0][month_cols].astype(float), fc.iloc[0][month_cols].sum()
    if total <= 0:
        raise ValueError("Forecast sum must be positive")

    props = (values / total).to_dict()
    for raw, lbl in labels.items():
        goal_df[f"GOAL_{lbl}"] = goal_df["GOAL_AFTER_CAP_FLOOR"] * props[raw]

    for lbl in list(labels.values())[:-1]:
        goal_df[f"GOAL_{lbl}"] = goal_df[f"GOAL_{lbl}"].round(0)

    last = list(labels.values())[-1]
    goal_df[f"GOAL_{last}"] = goal_df["GOAL_AFTER_CAP_FLOOR"] - goal_df[[f"GOAL_{l}" for l in list(labels.values())[:-1]]].sum(axis=1)

    return goal_df
