import http.server
import json
import subprocess
import sys
import threading
import time
import urllib.error
import zipfile
from pathlib import Path

import pytest

from app.updater import (
    UpdateStatus,
    check_for_updates,
    compare_versions,
    download_update_file,
    parse_version,
    stage_update_package,
    write_updater_script,
)


def test_parse_and_compare_versions():
    assert parse_version("v2.1.0") == (2, 1, 0)
    assert parse_version("2.10.3-beta.1") == (2, 10, 3)
    assert compare_versions("2.2.0", "2.10.0") == 1
    assert compare_versions("v2.1.0", "2.1") == 0
    assert compare_versions("2.1.0", "2.0.0") == -1


def test_update_from_github_release_with_asset():
    payload = {
        "tag_name": "v2.2.0",
        "name": "SerialDrop v2.2.0",
        "body": "1. 优化传输速度\n2. 修复已知问题",
        "published_at": "2026-12-23T10:00:00Z",
        "html_url": "https://github.com/jinlin-twin/SerialDrop/releases/tag/v2.2.0",
        "assets": [
            {"name": "source.tar.gz", "browser_download_url": "https://example.com/source.tar.gz"},
            {"name": "SerialDrop-v2.2.0-win64.zip", "browser_download_url": "https://example.com/win64.zip"},
        ],
    }

    def fake_fetch(url: str):
        if url.endswith("/releases/latest"):
            return 200, json.dumps(payload)
        raise AssertionError(f"Unexpected URL: {url}")

    res = check_for_updates(current_version="2.1.0", fetcher=fake_fetch)
    assert res.status == UpdateStatus.UPDATE_AVAILABLE
    assert res.latest_version == "2.2.0"
    assert res.source == "release"
    assert res.published_at == "2026-12-23"
    assert res.asset_name == "SerialDrop-v2.2.0-win64.zip"
    assert res.download_url == "https://example.com/win64.zip"
    assert "优化传输速度" in res.release_notes


def test_update_up_to_date_from_release():
    payload = {
        "tag_name": "v2.1.0",
        "html_url": "https://github.com/jinlin-twin/SerialDrop/releases/tag/v2.1.0",
        "assets": [],
    }
    res = check_for_updates(current_version="2.1.0", fetcher=lambda _u: (200, json.dumps(payload)))
    assert res.status == UpdateStatus.UP_TO_DATE
    assert res.source == "release"


def test_fallback_to_tags_when_no_release():
    def fake_fetch(url: str):
        if "/releases/latest" in url:
            return 404, "{}"
        if "/tags" in url:
            return 200, json.dumps([{"name": "v2.0.0"}, {"name": "v2.3.1"}, {"name": "v2.1.5"}])
        raise AssertionError(f"Unexpected URL: {url}")

    res = check_for_updates(current_version="2.1.0", fetcher=fake_fetch)
    assert res.status == UpdateStatus.UPDATE_AVAILABLE
    assert res.source == "tag"
    assert res.latest_version == "2.3.1"


def test_fallback_to_main_branch_ahead_and_update():
    def fake_fetch(url: str):
        if "/releases/latest" in url:
            return 404, "{}"
        if "/tags" in url:
            return 200, "[]"
        if url.endswith("/app/__init__.py"):
            return 200, '__version__ = "2.0.0"\nAPP_NAME = "RS-232 串口快传"\n'
        if url.endswith("/CHANGELOG.md"):
            return 200, "# 变更记录\n\n## 2.0.0 - 2026-11-30\n- 初始版本\n\n## 1.0.0\n- old\n"
        raise AssertionError(f"Unexpected URL: {url}")

    ahead = check_for_updates(current_version="2.1.0", fetcher=fake_fetch)
    assert ahead.status == UpdateStatus.AHEAD_OF_REMOTE
    assert ahead.source == "main"
    assert ahead.latest_version == "2.0.0"

    newer = check_for_updates(current_version="1.9.0", fetcher=fake_fetch)
    assert newer.status == UpdateStatus.UPDATE_AVAILABLE
    assert newer.source == "main"
    assert "初始版本" in newer.release_notes


def test_rate_limit_and_network_error():
    # 所有通道均被限流时返回清晰错误
    limited = check_for_updates(current_version="2.1.0", fetcher=lambda _u: (403, "rate limit"))
    assert limited.status == UpdateStatus.ERROR
    assert "限流" in limited.error

    def boom(_u: str):
        raise urllib.error.URLError("offline")

    offline = check_for_updates(current_version="2.1.0", fetcher=boom)
    assert offline.status == UpdateStatus.ERROR
    assert "无法连接到 GitHub" in offline.error


def test_rate_limit_fallback_to_releases_atom_and_expanded_assets():
    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Release notes from SerialDrop</title>
  <entry>
    <id>tag:github.com,2008:Repository/12345/v2.2.0</id>
    <updated>2026-12-23T12:00:00Z</updated>
    <link rel="alternate" type="text/html" href="https://github.com/jinlin-twin/SerialDrop/releases/tag/v2.2.0"/>
    <title>SerialDrop v2.2.0</title>
    <content type="html">&lt;p&gt;修复匿名限流与留言板右键菜单&lt;/p&gt;</content>
  </entry>
</feed>"""
    assets_html = (
        '<a href="/jinlin-twin/SerialDrop/releases/download/v2.2.0/SerialDrop-v2.2.0-win64.zip">'
        "SerialDrop-v2.2.0-win64.zip</a>"
    )

    def fake_fetch(url: str):
        if "api.github.com" in url:
            return 403, '{"message":"API rate limit exceeded"}'
        if url.endswith("/releases.atom"):
            return 200, atom_xml
        if url.endswith("/releases/expanded_assets/v2.2.0"):
            return 200, assets_html
        raise AssertionError(f"Unexpected URL: {url}")

    res = check_for_updates(current_version="2.1.0", fetcher=fake_fetch)
    assert res.status == UpdateStatus.UPDATE_AVAILABLE
    assert res.latest_version == "2.2.0"
    assert res.source == "release"
    assert res.published_at == "2026-12-23"
    assert res.asset_name == "SerialDrop-v2.2.0-win64.zip"
    assert res.download_url == "https://github.com/jinlin-twin/SerialDrop/releases/download/v2.2.0/SerialDrop-v2.2.0-win64.zip"
    assert "修复匿名限流" in res.release_notes


def test_rate_limit_fallback_to_raw_main_when_no_atom_release():
    def fake_fetch(url: str):
        if "api.github.com" in url:
            return 403, "rate limit"
        if url.endswith("/releases.atom"):
            return 200, '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        if url.endswith("/app/__init__.py"):
            return 200, '__version__ = "2.2.0"\n'
        if url.endswith("/CHANGELOG.md"):
            return 200, "## 2.2.0 - 2026-12-23\n- 新版本说明\n"
        raise AssertionError(f"Unexpected URL: {url}")

    res = check_for_updates(current_version="2.1.0", fetcher=fake_fetch)
    assert res.status == UpdateStatus.UPDATE_AVAILABLE
    assert res.latest_version == "2.2.0"
    assert res.source == "main"
    assert "新版本说明" in res.release_notes


def test_download_update_file_progress_and_cancel(tmp_path: Path):
    payload = b"SerialDrop-update-data-" * 5000

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        dest = tmp_path / "dl" / "update.zip"
        events: list[tuple[int, int]] = []
        result = download_update_file(
            f"http://127.0.0.1:{port}/update.zip",
            dest,
            on_progress=lambda d, tot: events.append((d, tot)),
        )
        assert result == dest and dest.read_bytes() == payload
        assert events and events[-1] == (len(payload), len(payload))

        cancel_ev = threading.Event()
        cancel_ev.set()
        cancel_dest = tmp_path / "dl" / "cancel.zip"
        with pytest.raises(RuntimeError, match="取消"):
            download_update_file(
                f"http://127.0.0.1:{port}/update.zip",
                cancel_dest,
                cancel_event=cancel_ev,
            )
        assert not cancel_dest.exists()
        assert not cancel_dest.with_name(cancel_dest.name + ".tmp").exists()
    finally:
        server.shutdown()
        server.server_close()


def test_stage_update_package_layouts_and_zip_slip(tmp_path: Path):
    # 1. 嵌套目录结构（SerialDrop/SerialDrop.exe）
    nested_zip = tmp_path / "nested.zip"
    with zipfile.ZipFile(nested_zip, "w") as zf:
        zf.writestr("SerialDrop/SerialDrop.exe", b"NEW_EXE")
        zf.writestr("SerialDrop/_internal/lib.dll", b"NEW_DLL")
    new_dir, exe_name = stage_update_package(nested_zip, tmp_path / "stage_nested")
    assert exe_name == "SerialDrop.exe"
    assert (new_dir / "SerialDrop.exe").read_bytes() == b"NEW_EXE"
    assert (new_dir / "_internal" / "lib.dll").read_bytes() == b"NEW_DLL"

    # 2. 扁平结构（根目录直放 SerialDrop.exe）
    flat_zip = tmp_path / "flat.zip"
    with zipfile.ZipFile(flat_zip, "w") as zf:
        zf.writestr("SerialDrop.exe", b"FLAT_EXE")
    new_dir2, exe_name2 = stage_update_package(flat_zip, tmp_path / "stage_flat")
    assert new_dir2 == (tmp_path / "stage_flat").resolve()
    assert exe_name2 == "SerialDrop.exe"

    # 3. 拦截 Zip-Slip 目录穿越
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.txt", b"boom")
    with pytest.raises(ValueError, match="不安全路径"):
        stage_update_package(evil_zip, tmp_path / "stage_evil")

    # 4. 缺少 exe 时给出明确错误
    no_exe_zip = tmp_path / "empty.zip"
    with zipfile.ZipFile(no_exe_zip, "w") as zf:
        zf.writestr("README.md", b"hello")
    with pytest.raises(ValueError, match="未找到可执行文件"):
        stage_update_package(no_exe_zip, tmp_path / "stage_empty")


def test_updater_ps1_replaces_old_exe_and_cleans_up_chinese_path(tmp_path: Path):
    base = tmp_path / "串口_更新测试"
    app_dir = base / "SerialDrop"
    (app_dir / "_internal").mkdir(parents=True)
    (app_dir / "SerialDrop.exe").write_bytes(b"OLD_EXE_V20")
    (app_dir / "_internal" / "old.dll").write_bytes(b"OLD_DLL")
    (app_dir / "user_note.txt").write_text("保留用户的说明文件", encoding="utf-8")

    work_dir = base / "tmp_dl"
    new_app_dir = work_dir / "extracted" / "SerialDrop"
    (new_app_dir / "_internal").mkdir(parents=True)
    (new_app_dir / "SerialDrop.exe").write_bytes(b"NEW_EXE_V22")
    (new_app_dir / "_internal" / "new.dll").write_bytes(b"NEW_DLL")
    dl_zip = work_dir / "SerialDrop-v2.2.0.zip"
    dl_zip.write_bytes(b"fakezip")

    script_path = work_dir / "apply_update.ps1"
    # 启动一个短暂子进程，模拟即将退出的旧版程序 PID
    dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
    write_updater_script(
        old_pid=dummy.pid,
        app_dir=app_dir,
        new_app_dir=new_app_dir,
        old_exe_name="SerialDrop.exe",
        new_exe_name="SerialDrop.exe",
        cleanup_paths=[work_dir],
        script_path=script_path,
        relaunch=False,
    )

    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
        capture_output=True,
        text=True,
        timeout=25,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}"

    assert (app_dir / "SerialDrop.exe").read_bytes() == b"NEW_EXE_V22"
    assert (app_dir / "_internal" / "new.dll").read_bytes() == b"NEW_DLL"
    assert not (app_dir / "_internal" / "old.dll").exists()
    assert not (app_dir / "SerialDrop.exe.old_bak").exists()
    assert not (app_dir / "_internal.old_bak").exists()
    assert (app_dir / "user_note.txt").read_text(encoding="utf-8") == "保留用户的说明文件"
    assert not work_dir.exists()

