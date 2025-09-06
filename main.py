# main.py
import pandas as pd
from modules.baseline import prepare_baseline
from modules.goal_engine import calculate_territory_goals
from utils.config_loader import load_config

def main():
    # Load config from Excel (via config_loader)
    config = load_config("data/goaling_input.xlsx")

    # Get Excel input file and baseline sheet from "general" section
    input_file = f"data/{config['general']['input_excel_file']}"
    baseline_sheet = config["general"]["baseline_sheet"]

    print(f"📂 Using Excel input file: {input_file}")
    print(f"📑 Baseline sheet: {baseline_sheet}")

    # Load baseline data
    baseline_df = pd.read_excel(input_file, sheet_name=baseline_sheet)
    baseline_df = prepare_baseline(baseline_df, config)

    # Run goal engine
    result_df = calculate_territory_goals(config, baseline_df)

    # Save final results
    output_file = "data/final_goal_output.xlsx"
    result_df.to_excel(output_file, index=False)
    print(f"\n✅ Results saved: {output_file}")

if __name__ == "__main__":
    main()
