# debug_pipeline.py
"""
Debug helper to trace pipeline intermediate DataFrames and find where
new vs old behavior diverges.

Usage (from project root):
    python debug_pipeline.py --excel data/goaling_input.xlsx

This script:
- loads config via utils.config_loader.load_config()
- reads baseline sheet, runs prepare_baseline()
- runs prepare_goal_inputs(), calculate_national_goal(), apply_goal_distribution()
- prints shapes, columns, dtypes, basic stats and saves CSV snapshots to data/
- runs apply_outlier_handling() wrapped in try/except and prints extra debug info on failure

Drop the generated CSVs in a diff tool or paste snippets here so I can inspect.
"""

import argparse
import sys
from pathlib import Path
import traceback

import pandas as pd


def info_df(df: pd.DataFrame, name: str, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"debug_{name}.csv"
    try:
        df.to_csv(path, index=False)
    except Exception as e:
        print(f"⚠️ Failed to save CSV for {name}: {e}")

    print(f"\n=== {name} ===")
    print("shape:", df.shape)
    print("cols:", list(df.columns))
    print("dtypes:\n", df.dtypes)
    print("null counts:\n", df.isna().sum().to_dict())
    print("head:\n", df.head(5).to_string())
    # numeric summary
    try:
        print("describe:\n", df.describe(include='all').transpose().head(10).to_string())
    except Exception:
        pass
    print(f"saved: {path}")


def safe_imports():
    errors = []
    try:
        from utils.config_loader import load_config
    except Exception as e:
        errors.append(("config_loader", e))
        load_config = None

    try:
        from modules.baseline import prepare_baseline
    except Exception as e:
        errors.append(("baseline.prepare_baseline", e))
        prepare_baseline = None

    try:
        from modules.goal_inputs import prepare_goal_inputs
    except Exception as e:
        errors.append(("goal_inputs.prepare_goal_inputs", e))
        prepare_goal_inputs = None

    try:
        from modules.national_goal import calculate_national_goal
    except Exception as e:
        errors.append(("national_goal.calculate_national_goal", e))
        calculate_national_goal = None

    try:
        from modules.goal_distribution import apply_goal_distribution
    except Exception as e:
        errors.append(("goal_distribution.apply_goal_distribution", e))
        apply_goal_distribution = None

    try:
        from modules.outlier_handler import apply_outlier_handling
    except Exception as e:
        errors.append(("outlier_handler.apply_outlier_handling", e))
        apply_outlier_handling = None

    try:
        from modules.phasing import apply_forecast_proportional_phasing
    except Exception as e:
        # phasing optional
        apply_forecast_proportional_phasing = None

    return {
        'load_config': load_config,
        'prepare_baseline': prepare_baseline,
        'prepare_goal_inputs': prepare_goal_inputs,
        'calculate_national_goal': calculate_national_goal,
        'apply_goal_distribution': apply_goal_distribution,
        'apply_outlier_handling': apply_outlier_handling,
        'apply_phasing': apply_forecast_proportional_phasing,
        'errors': errors
    }


def replicate_outlier_logic_check(goal_df, config, out_dir: Path):
    """
    Re-run the outlier grouping checks similar to outlier_handler to find
    mismatching shapes or NaNs that could cause assignment errors.
    """
    print("\n--- Replicating outlier logic checks ---")
    out_cfg = config.get('outlier_handling', {})
    method = out_cfg.get('method')
    if method != 'std_dev_cap':
        print("Outlier handler method is not 'std_dev_cap' — skipping deep checks")
        return

    ub = out_cfg.get('upper_bound_sd')
    lb = out_cfg.get('lower_bound_sd')
    group_cols = ['TEAM_ID', 'PRODUCT_ID']

    if not set(group_cols).issubset(set(goal_df.columns)):
        print(f"Missing group cols for checks: required {group_cols}, found {list(goal_df.columns)}")
        return

    for (team, prod), grp in goal_df.groupby(group_cols):
        idx = grp.index
        vals = grp['GROWTH_EXPECTATION'] if 'GROWTH_EXPECTATION' in grp else None
        if vals is None:
            print(f"Group {team, prod} missing GROWTH_EXPECTATION column")
            continue

        mean = vals.mean()
        std = vals.std(ddof=1)
        up = mean + ub * std
        low = mean - lb * std

        outliers = (vals > up) | (vals < low)
        print(f"Group (team={team},prod={prod}) rows={len(grp)} mean={mean:.4f} std={std:.4f} up={up:.4f} low={low:.4f} outliers={outliers.sum()}")

        # check the shapes
        capped = vals.clip(low, up)
        # updated_goal computation compatibility check
        if 'GROWTH_EXPECTATION_BASELINE' not in grp or 'GOAL' not in grp:
            print(f"  Missing baseline/goal cols in group — required: GROWTH_EXPECTATION_BASELINE, GOAL")
            continue

        baseline_vals = grp['GROWTH_EXPECTATION_BASELINE']
        updated_goal = grp['GOAL'].copy()
        try:
            updated_goal.loc[outliers] = baseline_vals.loc[outliers] * (1 + capped.loc[outliers])
        except Exception as e:
            print(f"  ERROR applying updated_goal assignment in group: {e}")
            # dump the subgroup to CSV for inspection
            grp.to_csv(out_dir / f"problem_group_{team}_{prod}.csv", index=False)
            print(f"  Wrote problem group CSV: problem_group_{team}_{prod}.csv")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--excel', default='data/goaling_input.xlsx', help='Path to the Excel input used for config and data')
    parser.add_argument('--out', default='data', help='Directory to write debug CSVs')
    args = parser.parse_args()

    out_dir = Path(args.out)
    excel_path = Path(args.excel)

    print(f"📂 Using Excel input file: {excel_path}")

    impl = safe_imports()
    if impl['errors']:
        print("\n⚠️ Import errors detected:")
        for name, err in impl['errors']:
            print(name, ':', err)
        print("Please fix these import errors before running debug.")
        return

    load_config = impl['load_config']
    prepare_baseline = impl['prepare_baseline']
    prepare_goal_inputs = impl['prepare_goal_inputs']
    calculate_national_goal = impl['calculate_national_goal']
    apply_goal_distribution = impl['apply_goal_distribution']
    apply_outlier_handling = impl['apply_outlier_handling']
    apply_phasing = impl['apply_phasing']

    try:
        config = load_config(str(excel_path))
    except Exception as e:
        print(f"Failed to load config from '{excel_path}': {e}")
        traceback.print_exc()
        return

    # safe resolution of actual data workbook (where baseline/forecast sheets live)
    input_file = None
    if isinstance(config, dict) and 'general' in config and isinstance(config['general'], dict):
        input_name = config['general'].get('input_excel_file')
        baseline_sheet = config['general'].get('baseline_sheet')
    else:
        input_name = config.get('input_excel_file')
        baseline_sheet = config.get('baseline_sheet')

    if input_name:
        candidate = Path('data') / input_name
        if candidate.exists():
            input_file = candidate
        else:
            # fallback: maybe the provided excel path is itself the data file
            if excel_path.exists() and excel_path.suffix in ['.xlsx', '.xls']:
                input_file = excel_path
            else:
                print(f"❌ Could not find data workbook: {candidate}")
                print("Please ensure the configured input_excel_file exists under /data or pass the correct --excel path.")
                return
    else:
        input_file = excel_path

    print(f"📑 Baseline sheet: {baseline_sheet}")

    # 1) read baseline raw
    try:
        baseline_raw = pd.read_excel(input_file, sheet_name=baseline_sheet)
    except Exception as e:
        print(f"Failed to read baseline sheet '{baseline_sheet}' from {input_file}: {e}")
        traceback.print_exc()
        return

    info_df(baseline_raw, 'baseline_raw', out_dir)

    # 2) prepare_baseline
    try:
        baseline_prepared = prepare_baseline(baseline_raw.copy(), config)
    except Exception as e:
        print(f"Error in prepare_baseline: {e}")
        traceback.print_exc()
        info_df(baseline_raw, 'baseline_raw_on_failure', out_dir)
        return

    info_df(baseline_prepared, 'baseline_prepared', out_dir)

    # 3) prepare_goal_inputs
    try:
        goal_inputs_df = prepare_goal_inputs(config, baseline_prepared.copy())
    except Exception as e:
        print(f"Error in prepare_goal_inputs: {e}")
        traceback.print_exc()
        info_df(baseline_prepared, 'baseline_prepared_on_goal_inputs_failure', out_dir)
        return

    info_df(goal_inputs_df, 'goal_inputs', out_dir)

    # 4) national goal
    try:
        nat_goal = calculate_national_goal(baseline_prepared.copy(), config)
        print(f"✅ National goal (calculated): {nat_goal}")
    except Exception as e:
        print(f"Error in calculate_national_goal: {e}")
        traceback.print_exc()
        return

    goal_inputs_df['NATIONAL_GOAL'] = nat_goal
    info_df(goal_inputs_df, 'goal_with_national_goal', out_dir)

    # 5) distribution
    try:
        after_dist = apply_goal_distribution(goal_inputs_df.copy(), config)
    except Exception as e:
        print(f"Error in apply_goal_distribution: {e}")
        traceback.print_exc()
        info_df(goal_inputs_df, 'goal_with_national_goal_on_dist_fail', out_dir)
        return

    info_df(after_dist, 'after_distribution', out_dir)

    # 6) pre-outlier checks
    print('\n--- Pre-outlier checks ---')
    required_cols = ['GROWTH_EXPECTATION', 'GOAL', 'GROWTH_EXPECTATION_BASELINE']
    for c in required_cols:
        print(c, 'present=' , c in after_dist.columns, 'non-null count=', after_dist[c].notna().sum() if c in after_dist.columns else 'N/A')

    # show group-level stats for the groups used by outlier handler
    if set(['TEAM_ID', 'PRODUCT_ID']).issubset(set(after_dist.columns)):
        grp_sizes = after_dist.groupby(['TEAM_ID', 'PRODUCT_ID']).size().reset_index(name='count')
        print('\nGroup sizes (sample 10):')
        print(grp_sizes.head(10).to_string())
        grp_sizes.head(50).to_csv(out_dir / 'group_sizes.csv', index=False)
        print('saved: group_sizes.csv')

    # 7) apply outlier handling with debug
    try:
        after_outlier = apply_outlier_handling(after_dist.copy(), config)
        info_df(after_outlier, 'after_outlier', out_dir)
    except Exception as e:
        print(f"Exception in apply_outlier_handling: {e}")
        traceback.print_exc()
        # attempt replicate subset logic to find failing group
        try:
            replicate_outlier_logic_check(after_dist.copy(), config, out_dir)
        except Exception as ex:
            print("Failed replicate check:", ex)
        return

    # 8) optional phasing
    if isinstance(config, dict) and config.get('phasing') == 'forecast_proportional' or (isinstance(config, dict) and 'phasing' in config and config['phasing'] == 'forecast_proportional'):
        if apply_phasing:
            try:
                after_phase = apply_phasing(after_outlier.copy(), config)
                info_df(after_phase, 'after_phasing', out_dir)
            except Exception as e:
                print(f"Error in phasing: {e}")
                traceback.print_exc()
        else:
            print('Phasing requested but phasing implementation not found')

    print('\n✅ Debug run completed. Check CSVs in', out_dir)


if __name__ == '__main__':
    main()
