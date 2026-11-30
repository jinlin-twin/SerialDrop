from pathlib import Path
import json
import os
import socket


class SettingsStore:
    DEFAULTS = {
        "device_name": socket.gethostname() or "Windows-PC",
        "port": "",
        "baudrate": 115200,
        "bytesize": 8,
        "parity": "N",
        "stopbits": 1,
        "flow_control": "none",
        "performance": "rs232_standard",
        "receive_dir": str(Path.home() / "Documents" / "SerialDrop_Receive"),
        "auto_accept": False,
    }

    def __init__(self):
        root = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "SerialDrop"
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "settings.json"
        self.data = dict(self.DEFAULTS)
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
