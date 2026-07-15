from pathlib import Path
import hashlib,os,shutil,tempfile,zipfile
from app.models import PreparedFile
ARCHIVES={".zip",".rar",".7z",".gz",".bz2",".xz"}
def prepare(path: Path)->PreparedFile:
    path=Path(path); temporary=False
    if path.is_dir():
        fd,temp_name=tempfile.mkstemp(prefix="hc08_",suffix=".zip");os.close(fd);target=Path(temp_name);temporary=True
        with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED) as zf:
            for item in path.rglob("*"):
                if item.is_file(): zf.write(item,item.relative_to(path.parent))
        display=path.name+".zip"; path=target
    else:
        # 哈希和实际发送必须针对同一份不可变内容。Office、同步盘等可能在准备后改写原文件。
        display=path.name;fd,temp_name=tempfile.mkstemp(prefix="hc08_file_",suffix=path.suffix);os.close(fd)
        target=Path(temp_name);shutil.copy2(path,target);path=target;temporary=True
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
    return PreparedFile(path,display,path.stat().st_size,digest.hexdigest(),temporary)
