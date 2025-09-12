# file: core/config_loader.py
import pandas as pd
import logging
from pathlib import Path
import yaml

log = logging.getLogger("config_loader")
log.setLevel(logging.INFO)


def load_config_from_excel(config_path: Path, out_dir: Path = None) -> dict:
    """
    Load config from Excel 'config' sheet into a nested dictionary.
    Structure: cfg[SECTION][SUBSECTION][KEY] = VALUE
    All keys are uppercased for consistency.
    """

    # --- Load the config sheet ---
    log.info(f"Loading config from {config_path}")
    df = pd.read_excel(config_path, sheet_name="config")

    # Normalize column names
    df.columns = [str(c).strip().upper() for c in df.columns]

    # Ensure required columns exist
    required = {"SECTION", "SUBSECTION", "KEY", "VALUE"}
    if not required.issubset(set(df.columns)):
        raise ValueError(f"Config sheet must have columns {required}, found {df.columns}")

    # --- Build nested dictionary ---
    cfg = {}
    for _, row in df.iterrows():
        sec = str(row["SECTION"]).strip().upper()
        sub = str(row["SUBSECTION"]).strip() if pd.notna(row["SUBSECTION"]) else ""
        key = str(row["KEY"]).strip().upper()
        val = row["VALUE"]

        if sec not in cfg:
            cfg[sec] = {}

        if sub:
            if sub.upper() not in cfg[sec]:
                cfg[sec][sub.upper()] = {}
            cfg[sec][sub.upper()][key] = val
        else:
            cfg[sec][key] = val

    # --- Save to YAML for debug (optional) ---
    if out_dir:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        yaml_path = out_dir / "config.yaml"
        with open(yaml_path, "w") as f:
            yaml.dump(cfg, f, sort_keys=False)
        log.info(f"Config written to {yaml_path}")

    return cfg
