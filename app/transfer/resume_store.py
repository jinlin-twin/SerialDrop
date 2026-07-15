from dataclasses import dataclass,asdict
from datetime import datetime,timezone
from pathlib import Path
import json, os
@dataclass
class ResumeInfo:
    name:str; size:int; sha256:str; chunk_size:int; next_seq:int=0; received_bytes:int=0; updated_at:str=""
class ResumeStore:
    def __init__(self,part_path: Path): self.part=Path(part_path); self.meta=Path(str(part_path)+".meta.json")
    def save(self,info):
        info.updated_at=datetime.now(timezone.utc).astimezone().isoformat()
        temp=Path(str(self.meta)+".tmp"); temp.write_text(json.dumps(asdict(info),ensure_ascii=False),encoding="utf-8"); os.replace(temp,self.meta)
    def load(self,offer):
        if not self.part.exists() or not self.meta.exists(): return None
        try: info=ResumeInfo(**json.loads(self.meta.read_text(encoding="utf-8")))
        except (OSError,ValueError,TypeError): return None
        if any(getattr(info,k)!=offer[k] for k in ("name","size","sha256","chunk_size")): return None
        valid=min(self.part.stat().st_size,info.received_bytes)//info.chunk_size*info.chunk_size
        if valid!=self.part.stat().st_size:
            with self.part.open("r+b") as f: f.truncate(valid)
        info.received_bytes=valid; info.next_seq=valid//info.chunk_size; self.save(info); return info
    def clear(self):
        if self.meta.exists(): self.meta.unlink()
