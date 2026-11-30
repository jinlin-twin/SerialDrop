from pathlib import Path
import hashlib
import os
import shutil
import tempfile
import zipfile

from app.models import PreparedFile

ARCHIVES = {".zip", ".rar", ".7z", ".gz", ".bz2", ".xz"}


def prepare(path: Path) -> PreparedFile:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"路径不存在：{path}")

    if path.is_dir():
        fd, temp_name = tempfile.mkstemp(prefix="serialdrop_", suffix=".zip")
        os.close(fd)
        target = Path(temp_name)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            for item in path.rglob("*"):
                if item.is_file():
                    zf.write(item, item.relative_to(path.parent))
        display = path.name + ".zip"
        prepared_path = target
        is_dir_zip = True
    else:
        # 哈希与传输必须基于同一份不可变快照，防止传输期间原文件被外部程序改写
        display = path.name
        fd, temp_name = tempfile.mkstemp(prefix="serialdrop_file_", suffix=path.suffix)
        os.close(fd)
        target = Path(temp_name)
        shutil.copy2(path, target)
        prepared_path = target
        is_dir_zip = False

    digest = hashlib.sha256()
    with prepared_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)

    return PreparedFile(
        path=prepared_path,
        display_name=display,
        size=prepared_path.stat().st_size,
        sha256=digest.hexdigest(),
        temporary=True,
        is_dir_zip=is_dir_zip,
    )
