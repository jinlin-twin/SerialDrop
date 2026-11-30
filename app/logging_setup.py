from pathlib import Path
from logging.handlers import RotatingFileHandler
import logging
import os


def setup_logging() -> Path:
    root = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "SerialDrop" / "logs"
    root.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(root / "serialdrop.log", maxBytes=5 * 1024 * 1024, backupCount=7, encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(threadName)s %(message)s",
        handlers=[handler],
        force=True,
    )
    return root
