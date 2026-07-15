from pathlib import Path
import json,os
class SettingsStore:
    DEFAULTS={"mode":"serial","port":"","baudrate":115200,"receive_dir":str(Path.home()/"Documents"/"HC08_Receive"),"auto_accept":True,"performance":"balanced","chunk_size":256,"window_size":2,"timeout":1.5,"max_retries":10,"ble_write_size":0,"ble_interval":5}
    def __init__(self):
        root=Path(os.getenv("LOCALAPPDATA",Path.home()/"AppData"/"Local"))/"HC08FileTransfer"; root.mkdir(parents=True,exist_ok=True); self.path=root/"settings.json"; self.data=dict(self.DEFAULTS)
        try:self.data.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError,ValueError):pass
    def save(self):self.path.write_text(json.dumps(self.data,ensure_ascii=False,indent=2),encoding="utf-8")
