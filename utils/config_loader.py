# utils/config_loader.py
import yaml
from pathlib import Path
from utils.excel_config_loader import load_excel_config, export_config_to_yaml


CONFIG_NAME = "goaling_config"
CONFIG_PATH = Path(f"configs/{CONFIG_NAME}.yaml")

def load_config(excel_file: str = None, force_refresh: bool = False) -> dict:
    if excel_file:
        excel_path = Path(excel_file)
        if (force_refresh 
            or not CONFIG_PATH.exists() 
            or excel_path.stat().st_mtime > CONFIG_PATH.stat().st_mtime):
            config = load_excel_config(excel_file)
            export_config_to_yaml(config, CONFIG_NAME)

    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"Missing config: {CONFIG_PATH}")

    with open(CONFIG_PATH, "r") as f:
        return yaml.safe_load(f)
