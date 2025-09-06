# modules/goal_engine.py
import pandas as pd
from modules.goal_inputs import prepare_goal_inputs
from modules.national_goal import calculate_national_goal
from modules.goal_distribution import apply_goal_distribution
from modules.outlier_handler import apply_outlier_handling
from modules.phasing import apply_forecast_proportional_phasing

def calculate_territory_goals(config: dict, baseline_df: pd.DataFrame) -> pd.DataFrame:
    goal_df = prepare_goal_inputs(config, baseline_df)

    nat_goal = calculate_national_goal(baseline_df, config)
    goal_df["NATIONAL_GOAL"] = nat_goal

    goal_df = apply_goal_distribution(goal_df, config)
    goal_df["GOAL"] = goal_df["GOAL"].round(0)
    goal_df["GROWTH_EXPECTATION_BASELINE"] = goal_df["GROWTH_EXPECTATION_BASELINE"].round(0)

    goal_df = apply_outlier_handling(goal_df, config)
    goal_df["GOAL_AFTER_CAP_FLOOR"] = goal_df["GOAL_AFTER_CAP_FLOOR"].round(0)
    goal_df["CHANGE_IN_GOAL"] = goal_df["CHANGE_IN_GOAL"].round(0)
    goal_df["CHANGE_PERCENT"] = (goal_df["CHANGE_PERCENT"] * 100).round(2)

    if config.get("phasing") == "forecast_proportional":
        goal_df = apply_forecast_proportional_phasing(goal_df, config)

    return goal_df
