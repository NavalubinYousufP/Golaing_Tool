# modules/goal_inputs.py
import pandas as pd

def prepare_goal_inputs(config: dict, baseline_df: pd.DataFrame) -> pd.DataFrame:
    geo_df = pd.read_excel(
    f"data/{config['general']['input_excel_file']}",
    sheet_name = config["sheets"]["geo_detail_sheet"]

)

    geo_df.columns = geo_df.columns.str.upper()

    required = ["TERR_ID", "TERR_NAME", "PARENT_TERR_ID", "TEAM_ID", "PRODUCT_ID"]
    missing = set(required) - set(geo_df.columns)
    if missing:
        raise ValueError(f"Missing geo columns: {missing}")

    if "TEAM_ID" in baseline_df.columns:
        baseline_df = baseline_df.drop(columns=["TEAM_ID"])

    return baseline_df.merge(geo_df[required], on="TERR_ID", how="left")
