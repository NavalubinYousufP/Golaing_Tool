# file: main.py
from pathlib import Path
import logging

import pandas as pd

from core.config_loader import load_config_from_excel
from core.baseline import prepare_baseline
from core.national_goal import calculate_national_goal
from core.goal_distribution import calculate_goal_distribution
from core.outlier_handling import apply_outlier_handling  # <- new import

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

def main():
    # Define paths
    config_file = Path("data/input/goaling_input.xlsx")
    out_dir = Path("data/output")
    out_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: Load config
    cfg = load_config_from_excel(config_file, out_dir)
    logging.info("Config sections: %s", list(cfg.keys()))

    # Step 2: Prepare baseline
    df_baseline = prepare_baseline(cfg, config_file, out_dir, debug=True)
    logging.info("Baseline prepared. Final shape: %s", df_baseline.shape)

    # Step 3: Calculate national goal
    national_goal = calculate_national_goal(cfg, df_baseline)
    logging.info("National goal calculation complete: %.0f", national_goal)

    # Step 4: Calculate goal distribution
    df_goals = calculate_goal_distribution(cfg, df_baseline, national_goal, out_dir, debug=True)
    logging.info("Goal distribution calculation complete. Shape: %s", df_goals.shape)

    # Step 5: Apply outlier handling
    df_goals_outliered = apply_outlier_handling(cfg, df_goals, out_dir, debug=True)
    logging.info("Outlier handling complete. Shape: %s", df_goals_outliered.shape)

    # Step 6: Write final output to Excel
    final_file = out_dir / "baseline_final.xlsx"
    with pd.ExcelWriter(final_file, engine="openpyxl", mode="w") as writer:
        df_goals_outliered.to_excel(writer, sheet_name="final_goals", index=False)
        pd.DataFrame([{"National_Goal": national_goal}]).to_excel(writer, sheet_name="national_goal", index=False)
    logging.info("Final results written to %s", final_file)

    # Final info
    logging.info("Pipeline complete. Outputs are in %s", out_dir)

if __name__ == "__main__":
    main()
