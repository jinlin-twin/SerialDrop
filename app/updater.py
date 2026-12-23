from dataclasses import dataclass
from enum import Enum
import html
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from typing import Callable

from app import APP_ID, GITHUB_REPO, __version__

_VERSION_RE = re.compile(r"__version__\s*=\s*[\"']([^\"']+)[\"']")
_WIN_ASSET_EXTS = (".zip", ".exe", ".7z", ".rar", ".msi")
_AUTO_INSTALL_EXTS = (".zip", ".exe")
Fetcher = Callable[[str], tuple[int, str]]
ProgressFn = Callable[[int, int], None]


class UpdateStatus(str, Enum):
    UPDATE_AVAILABLE = "update_available"
    UP_TO_DATE = "up_to_date"
    AHEAD_OF_REMOTE = "ahead_of_remote"
    ERROR = "error"


@dataclass(frozen=True)
class UpdateCheckResult:
    status: UpdateStatus
    current_version: str
    latest_version: str = ""
    release_title: str = ""
    release_notes: str = ""
    published_at: str = ""
    page_url: str = ""
    download_url: str = ""
    asset_name: str = ""
    source: str = ""
    error: str = ""


def parse_version(text: str) -> tuple[int, ...]:
    cleaned = str(text or "").strip().lstrip("vV")
    # 去掉预发布后缀（如 2.1.0-beta.1）仅提取数字段
    main_part = re.split(r"[-+]", cleaned, maxsplit=1)[0]
    nums = [int(p) for p in re.findall(r"\d+", main_part)]
    return tuple(nums) if nums else (0,)


def compare_versions(current: str, latest: str) -> int:
    """比较两个版本号：latest > current 返回 1，相等返回 0，latest < current 返回 -1。"""
    a = list(parse_version(current))
    b = list(parse_version(latest))
    max_len = max(len(a), len(b), 3)
    a.extend([0] * (max_len - len(a)))
    b.extend([0] * (max_len - len(b)))
    if b > a:
        return 1
    if b < a:
        return -1
    return 0


def _pick_windows_asset(assets: list) -> tuple[str, str]:
    if not isinstance(assets, list):
        return "", ""
    # 优先挑选带 Windows / exe / zip 的发布附件
    for ext in _WIN_ASSET_EXTS:
        for item in assets:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            url = str(item.get("browser_download_url") or "")
            if url and name.lower().endswith(ext):
                return name, url
    for item in assets:
        if isinstance(item, dict) and item.get("browser_download_url"):
            return str(item.get("name") or "安装包"), str(item["browser_download_url"])
    return "", ""


def _extract_latest_changelog_section(text: str) -> str:
    match = re.search(r"(##\s+.+?)(?=\n##\s+|\Z)", text, flags=re.DOTALL)
    if match:
        return match.group(1).strip()
    return text.strip()[:1200]


def _default_fetcher(url: str, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"{APP_ID}/{__version__}",
            "Accept": "application/vnd.github+json, text/plain;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return int(exc.code), body


def _make_status_result(
    current_version: str,
    latest_version: str,
    page_url: str,
    source: str,
    release_title: str = "",
    release_notes: str = "",
    published_at: str = "",
    download_url: str = "",
    asset_name: str = "",
) -> UpdateCheckResult:
    cmp_val = compare_versions(current_version, latest_version)
    if cmp_val > 0:
        status = UpdateStatus.UPDATE_AVAILABLE
    elif cmp_val == 0:
        status = UpdateStatus.UP_TO_DATE
    else:
        status = UpdateStatus.AHEAD_OF_REMOTE
    return UpdateCheckResult(
        status=status,
        current_version=current_version.lstrip("vV"),
        latest_version=latest_version.lstrip("vV"),
        release_title=release_title,
        release_notes=release_notes,
        published_at=published_at,
        page_url=page_url,
        download_url=download_url,
        asset_name=asset_name,
        source=source,
    )


def _strip_html(raw: str) -> str:
    text = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    text = re.sub(r"(?i)</(p|div|li|h[1-6]|tr)>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [ln.rstrip() for ln in text.splitlines()]
    return "\n".join(lines).strip()


def _parse_release_atom(xml_text: str, repo_url: str) -> tuple[str, str, str, str, str] | None:
    """解析 GitHub releases.atom，返回 (tag, title, notes, published_date, page_url)。"""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entry = root.find("a:entry", ns)
    if entry is None:
        return None

    page_url = ""
    link_el = entry.find("a:link", ns)
    if link_el is not None:
        page_url = str(link_el.attrib.get("href") or "").strip()
    if page_url.startswith("/"):
        page_url = f"https://github.com{page_url}"

    tag = ""
    if "/releases/tag/" in page_url:
        tag = page_url.rsplit("/releases/tag/", 1)[-1].split("?", 1)[0].strip("/")
    if not tag:
        id_el = entry.find("a:id", ns)
        if id_el is not None and id_el.text:
            tag = id_el.text.strip().rsplit("/", 1)[-1]
    if not tag:
        return None

    title_el = entry.find("a:title", ns)
    title = (title_el.text or "").strip() if title_el is not None else tag
    updated_el = entry.find("a:updated", ns)
    published = (updated_el.text or "").strip()[:10] if updated_el is not None else ""
    content_el = entry.find("a:content", ns)
    notes = _strip_html(content_el.text or "") if content_el is not None else ""
    return tag, title or tag, notes, published, page_url or f"{repo_url}/releases/tag/{tag}"


def _pick_asset_from_expanded_html(html_text: str, repo: str, tag: str) -> tuple[str, str]:
    pattern = re.compile(
        rf'href="(/[^"\s]+/releases/download/{re.escape(tag)}/([^"/?#]+))"',
        flags=re.IGNORECASE,
    )
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    for match in pattern.finditer(html_text):
        rel_url, raw_name = match.group(1), match.group(2)
        name = html.unescape(raw_name)
        if name in seen:
            continue
        seen.add(name)
        found.append({"name": name, "browser_download_url": f"https://github.com{rel_url}"})
    return _pick_windows_asset(found)


def _check_release_via_web(
    fetch: Fetcher,
    current_version: str,
    repo: str,
    repo_url: str,
) -> UpdateCheckResult | None:
    """免 GitHub REST API 限流的 Release 降级查询：通过 releases.atom + expanded_assets 获取最新版本与附件。"""
    code, body = fetch(f"{repo_url}/releases.atom")
    if code != 200 or not body.strip():
        return None
    parsed = _parse_release_atom(body, repo_url)
    if parsed is None:
        return None
    tag, title, notes, published, page_url = parsed
    asset_name, download_url = "", ""
    try:
        acode, abody = fetch(f"{repo_url}/releases/expanded_assets/{tag}")
        if acode == 200 and abody:
            asset_name, download_url = _pick_asset_from_expanded_html(abody, repo, tag)
    except Exception:
        pass
    return _make_status_result(
        current_version=current_version,
        latest_version=tag,
        page_url=page_url,
        source="release",
        release_title=title,
        release_notes=notes,
        published_at=published,
        download_url=download_url,
        asset_name=asset_name,
    )


def check_for_updates(
    current_version: str = __version__,
    repo: str = GITHUB_REPO,
    timeout: float = 8.0,
    fetcher: Fetcher | None = None,
) -> UpdateCheckResult:
    """查询 GitHub 仓库最新版本号（依次检查 Releases API -> 免限流 Releases Atom -> Tags -> main 分支源码）。"""
    repo_url = f"https://github.com/{repo}"
    fetch = fetcher if fetcher is not None else (lambda url: _default_fetcher(url, timeout))
    api_rate_limited = False

    try:
        # 1. 优先查询 GitHub Latest Release API
        code, body = fetch(f"https://api.github.com/repos/{repo}/releases/latest")
        if code == 200:
            data = json.loads(body)
            latest_tag = str(data.get("tag_name") or "").strip()
            if latest_tag:
                asset_name, download_url = _pick_windows_asset(data.get("assets") or [])
                published = str(data.get("published_at") or "")[:10]
                return _make_status_result(
                    current_version=current_version,
                    latest_version=latest_tag,
                    page_url=str(data.get("html_url") or f"{repo_url}/releases/latest"),
                    source="release",
                    release_title=str(data.get("name") or latest_tag),
                    release_notes=str(data.get("body") or "").strip(),
                    published_at=published,
                    download_url=download_url,
                    asset_name=asset_name,
                )
        elif code in (403, 429):
            api_rate_limited = True
        elif code != 404:
            return UpdateCheckResult(
                status=UpdateStatus.ERROR,
                current_version=current_version.lstrip("vV"),
                page_url=repo_url,
                error=f"查询 GitHub Release 失败（HTTP {code}），请稍后重试。",
            )

        # 1b. 若 API 触发匿名限流（如共享出口 IP / 代理），自动改用免限流的 releases.atom + expanded_assets
        if api_rate_limited:
            web_res = _check_release_via_web(fetch, current_version, repo, repo_url)
            if web_res is not None:
                return web_res

        # 2. 尚未发布 Release 且未被限流时，降级查询 Git Tags
        if not api_rate_limited:
            code, body = fetch(f"https://api.github.com/repos/{repo}/tags?per_page=10")
            if code == 200:
                tags = json.loads(body)
                if isinstance(tags, list) and tags:
                    names = [str(t.get("name") or "").strip() for t in tags if isinstance(t, dict) and t.get("name")]
                    if names:
                        best = max(names, key=parse_version)
                        return _make_status_result(
                            current_version=current_version,
                            latest_version=best,
                            page_url=f"{repo_url}/releases/tag/{best}",
                            source="tag",
                            release_title=best,
                            release_notes="该版本以 Git 标签形式发布，可前往仓库页面查看详情或拉取源码。",
                        )
            elif code in (403, 429):
                api_rate_limited = True

        # 3. 降级读取 main 分支源码中的 __version__（raw.githubusercontent.com 无 60次/h API 限流）
        code, body = fetch(f"https://raw.githubusercontent.com/{repo}/main/app/__init__.py")
        if code == 200:
            match = _VERSION_RE.search(body)
            if match:
                latest_ver = match.group(1).strip()
                notes = ""
                try:
                    c_log, b_log = fetch(f"https://raw.githubusercontent.com/{repo}/main/CHANGELOG.md")
                    if c_log == 200 and b_log.strip():
                        notes = _extract_latest_changelog_section(b_log)
                except Exception:
                    pass
                return _make_status_result(
                    current_version=current_version,
                    latest_version=latest_ver,
                    page_url=repo_url,
                    source="main",
                    release_title=f"v{latest_ver.lstrip('vV')}",
                    release_notes=notes or "仓库当前尚未发布 Release 安装包，可前往 GitHub 查看最新源码。",
                )

        if api_rate_limited:
            return UpdateCheckResult(
                status=UpdateStatus.ERROR,
                current_version=current_version.lstrip("vV"),
                page_url=repo_url,
                error="GitHub 接口请求过于频繁（触发匿名限流），且备用通道暂不可用，请稍后再试或直接访问仓库查看。",
            )

        return UpdateCheckResult(
            status=UpdateStatus.ERROR,
            current_version=current_version.lstrip("vV"),
            page_url=repo_url,
            error=f"未能从 GitHub 仓库读取到有效版本信息（HTTP {code}）。",
        )
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        return UpdateCheckResult(
            status=UpdateStatus.ERROR,
            current_version=current_version.lstrip("vV"),
            page_url=repo_url,
            error=f"无法连接到 GitHub，请检查本机网络或代理设置后重试。\n详情：{reason}",
        )
    except TimeoutError:
        return UpdateCheckResult(
            status=UpdateStatus.ERROR,
            current_version=current_version.lstrip("vV"),
            page_url=repo_url,
            error="连接 GitHub 超时，请检查网络状况后重试。",
        )
    except Exception as exc:
        return UpdateCheckResult(
            status=UpdateStatus.ERROR,
            current_version=current_version.lstrip("vV"),
            page_url=repo_url,
            error=f"检查更新时发生异常：{exc}",
        )


def is_frozen_app() -> bool:
    return bool(getattr(sys, "frozen", False))


def current_app_dir() -> Path:
    if is_frozen_app():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def current_exe_name() -> str:
    if is_frozen_app():
        return Path(sys.executable).name
    return "SerialDrop.exe"


def can_auto_install(result: UpdateCheckResult) -> bool:
    if not is_frozen_app() or result.status != UpdateStatus.UPDATE_AVAILABLE:
        return False
    target = (result.asset_name or result.download_url).lower().split("?", 1)[0]
    return bool(result.download_url and target.endswith(_AUTO_INSTALL_EXTS))


def _ps_quote(value: str | Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def download_update_file(
    url: str,
    dest_path: Path,
    on_progress: ProgressFn | None = None,
    cancel_event: threading.Event | None = None,
    timeout: float = 20.0,
) -> Path:
    """流式下载更新包至临时文件，校验完成并支持取消。"""
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_name(dest.name + ".tmp")

    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_ID}/{__version__}"})
    downloaded = 0
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total_hdr = resp.headers.get("Content-Length")
            total = int(total_hdr) if total_hdr and total_hdr.isdigit() else 0
            with tmp_path.open("wb") as out:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError("已取消下载")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    if on_progress is not None:
                        on_progress(downloaded, total)
        if total > 0 and downloaded != total:
            raise RuntimeError(f"下载不完整（已下载 {downloaded} / {total} 字节）")
        if downloaded == 0:
            raise RuntimeError("下载的文件为空")
        os.replace(tmp_path, dest)
        return dest
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def stage_update_package(
    downloaded_file: Path,
    stage_dir: Path,
    expected_exe_name: str = "SerialDrop.exe",
) -> tuple[Path, str]:
    """安全解压并校验更新包，返回 (新版程序目录, 新版exe文件名)。"""
    pkg = Path(downloaded_file)
    stage = Path(stage_dir).resolve()
    if stage.exists():
        shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True, exist_ok=True)

    lower = pkg.name.lower()
    if lower.endswith(".zip"):
        with zipfile.ZipFile(pkg, "r") as zf:
            for member in zf.infolist():
                target = (stage / member.filename).resolve()
                if target != stage and stage not in target.parents:
                    raise ValueError(f"更新包包含不安全路径：{member.filename}")
            zf.extractall(stage)

        # 兼容两种常见压缩结构：根目录直放 exe 或单层 SerialDrop/ 子目录
        candidates: list[Path] = []
        direct = stage / expected_exe_name
        if direct.is_file():
            candidates.append(direct)
        else:
            candidates.extend(sorted(p for p in stage.rglob(expected_exe_name) if p.is_file()))
        if not candidates:
            # 兜底查找任意顶层或一层子目录 exe
            candidates = sorted(
                p for p in stage.rglob("*.exe") if p.is_file() and "_internal" not in p.parts
            )
        if not candidates:
            raise ValueError(f"更新包中未找到可执行文件（{expected_exe_name}）")
        exe_path = candidates[0]
        return exe_path.parent, exe_path.name

    if lower.endswith(".exe"):
        dest_exe = stage / pkg.name
        shutil.copy2(pkg, dest_exe)
        return stage, dest_exe.name

    raise ValueError(f"暂不支持自动安装该格式：{pkg.name}")


def write_updater_script(
    old_pid: int,
    app_dir: Path,
    new_app_dir: Path,
    old_exe_name: str,
    new_exe_name: str,
    cleanup_paths: list[Path],
    script_path: Path,
    relaunch: bool = True,
) -> Path:
    """生成 UTF-8 BOM PowerShell 更新脚本：等旧进程退出 -> 备份替换旧 exe/_internal -> 清理并重启。"""
    log_dir = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_ID / "logs"
    log_file = log_dir / "updater.log"
    cleanup_literal = "@(" + ", ".join(_ps_quote(p) for p in cleanup_paths) + ")"
    relaunch_literal = "$true" if relaunch else "$false"

    script = f"""$ErrorActionPreference = 'Stop'
$oldPid = {int(old_pid)}
$appDir = {_ps_quote(app_dir)}
$newAppDir = {_ps_quote(new_app_dir)}
$oldExeName = {_ps_quote(old_exe_name)}
$newExeName = {_ps_quote(new_exe_name)}
$cleanupPaths = {cleanup_literal}
$logFile = {_ps_quote(log_file)}
$relaunch = {relaunch_literal}
$selfPath = $MyInvocation.MyCommand.Path

function Write-UpdateLog([string]$msg) {{
    try {{
        $parent = Split-Path -Parent $logFile
        if (-not (Test-Path -LiteralPath $parent)) {{ New-Item -ItemType Directory -Path $parent -Force | Out-Null }}
        $line = "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $msg"
        Add-Content -LiteralPath $logFile -Value $line -Encoding UTF8
    }} catch {{}}
}}

function Move-WithRetry([string]$src, [string]$dst, [int]$retries = 20) {{
    for ($i = 0; $i -lt $retries; $i++) {{
        try {{
            Move-Item -LiteralPath $src -Destination $dst -Force
            return
        }} catch {{
            Start-Sleep -Milliseconds 300
        }}
    }}
    Move-Item -LiteralPath $src -Destination $dst -Force
}}

# 1. 等待旧程序进程退出释放文件锁
for ($i = 0; $i -lt 100; $i++) {{
    $proc = Get-Process -Id $oldPid -ErrorAction SilentlyContinue
    if (-not $proc) {{ break }}
    Start-Sleep -Milliseconds 300
}}
Start-Sleep -Milliseconds 300

$backedUp = @()
$movedIn = @()
try {{
    # 2. 仅备份/替换旧程序自身文件（不触碰同目录其他用户文件）
    $oldItems = @($oldExeName, '_internal')
    foreach ($name in $oldItems) {{
        $target = Join-Path $appDir $name
        if (Test-Path -LiteralPath $target) {{
            $bak = Join-Path $appDir ($name + '.old_bak')
            if (Test-Path -LiteralPath $bak) {{ Remove-Item -LiteralPath $bak -Recurse -Force }}
            Move-WithRetry $target $bak
            $backedUp += @{{ target = $target; bak = $bak }}
        }}
    }}

    # 3. 移入新版文件
    $newItems = Get-ChildItem -LiteralPath $newAppDir -Force
    foreach ($item in $newItems) {{
        $dst = Join-Path $appDir $item.Name
        if (Test-Path -LiteralPath $dst) {{
            $bak = Join-Path $appDir ($item.Name + '.old_bak')
            if (Test-Path -LiteralPath $bak) {{ Remove-Item -LiteralPath $bak -Recurse -Force }}
            Move-WithRetry $dst $bak
            $backedUp += @{{ target = $dst; bak = $bak }}
        }}
        Move-WithRetry $item.FullName $dst
        $movedIn += $dst
    }}

    # 4. 替换成功：删除旧备份与临时更新包
    foreach ($entry in $backedUp) {{
        if (Test-Path -LiteralPath $entry.bak) {{
            Remove-Item -LiteralPath $entry.bak -Recurse -Force -ErrorAction SilentlyContinue
        }}
    }}
    foreach ($p in $cleanupPaths) {{
        if ($p -and (Test-Path -LiteralPath $p)) {{
            Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction SilentlyContinue
        }}
    }}
    Write-UpdateLog "更新成功：$newExeName -> $appDir"

    if ($relaunch) {{
        $newExe = Join-Path $appDir $newExeName
        if (Test-Path -LiteralPath $newExe) {{
            Start-Process -FilePath $newExe -WorkingDirectory $appDir
        }}
    }}
}} catch {{
    Write-UpdateLog "更新失败，正在回滚：$($_.Exception.Message)"
    foreach ($dst in $movedIn) {{
        if (Test-Path -LiteralPath $dst) {{
            Remove-Item -LiteralPath $dst -Recurse -Force -ErrorAction SilentlyContinue
        }}
    }}
    foreach ($entry in $backedUp) {{
        if ((Test-Path -LiteralPath $entry.bak) -and (-not (Test-Path -LiteralPath $entry.target))) {{
            Move-Item -LiteralPath $entry.bak -Destination $entry.target -Force -ErrorAction SilentlyContinue
        }}
    }}
    exit 1
}} finally {{
    if ($selfPath -and (Test-Path -LiteralPath $selfPath)) {{
        Remove-Item -LiteralPath $selfPath -Force -ErrorAction SilentlyContinue
    }}
}}
"""
    script_file = Path(script_path)
    script_file.parent.mkdir(parents=True, exist_ok=True)
    # PowerShell 5.1 需要 UTF-8 BOM 才能稳定解析含中文字符的路径
    script_file.write_text(script, encoding="utf-8-sig")
    return script_file


def launch_updater_script(script_path: Path):
    flags = 0
    if sys.platform.startswith("win"):
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script_path),
        ],
        creationflags=flags,
        close_fds=True,
    )

