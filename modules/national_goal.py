# modules/national_goal.py
def calculate_national_goal(baseline_df, config):
    col = "BASELINE_SALES_FOR_NATIONAL_GOAL"
    if col not in baseline_df:
        raise KeyError(f"Missing required column: {col}")

    baseline = baseline_df[col].sum()
    growth = config.get("goal", {}).get("goal_growth_percent", 0)
    nat_goal = round(baseline * (1 + growth))

    print(f"✅ National Baseline: {baseline:.2f} | Growth: {growth*100:.2f}% | Goal: {nat_goal}")
    return nat_goal
