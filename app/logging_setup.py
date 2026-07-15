from pathlib import Path
import logging,os
from logging.handlers import RotatingFileHandler
def setup_logging():
    root=Path(os.getenv("LOCALAPPDATA",Path.home()/"AppData"/"Local"))/"HC08FileTransfer"/"logs"; root.mkdir(parents=True,exist_ok=True)
    handler=RotatingFileHandler(root/"hc08.log",maxBytes=5*1024*1024,backupCount=7,encoding="utf-8")
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(threadName)s %(message)s",handlers=[handler])
    return root
