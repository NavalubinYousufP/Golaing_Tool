import pandas as pd
import yaml
from collections import defaultdict

def load_excel_config(excel_path: str, sheet_name: str = "config") -> dict:
    """
    Load configuration from Excel sheet with columns:
    Section | Subsection | Key | Value
    Supports nested and list-style sections.
    """
    df = pd.read_excel(excel_path, sheet_name=sheet_name)
    df.columns = df.columns.str.strip().str.lower()

    required_cols = {"section", "key", "value"}
    if not required_cols.issubset(df.columns):
        raise ValueError(f"Config sheet must have columns: {required_cols}")

    config = defaultdict(dict)

    for _, row in df.iterrows():
        section = str(row["section"]).strip()
        key = str(row["key"]).strip()
        value = row["value"]

        # Handle subsection
        raw_subsection = row.get("subsection", "")
        if pd.isna(raw_subsection) or str(raw_subsection).strip() == "":
            subsection = None
        else:
            try:
                subsection = int(float(raw_subsection))
            except (ValueError, TypeError):
                raise ValueError(f"Subsection must be a number if provided, got: {raw_subsection}")

        # Build config structure
        if subsection is not None:
            if section not in config or not isinstance(config[section], list):
                config[section] = []
            while len(config[section]) <= subsection:
                config[section].append({})
            config[section][subsection][key] = value
        else:
            if section not in config or not isinstance(config[section], dict):
                config[section] = {}
            config[section][key] = value

    return dict(config)

def export_config_to_yaml(config: dict, yaml_path: str):
    """Save config dictionary into YAML file."""
    with open(yaml_path, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)
