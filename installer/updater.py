"""GitHub Releases online update checker and installer downloader for Gemini IME."""

from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

from version import APP_VERSION, GITHUB_REPO

DownloadProgressCallback = Optional[Callable[[int, int], None]]


@dataclass
class ReleaseInfo:
    tag_name: str
    version: str
    title: str
    notes: str
    html_url: str
    asset_name: str = ""
    asset_url: str = ""
    asset_size: int = 0


def parse_version(ver: str) -> tuple[int, ...]:
    """Extract numeric version segments, stripping leading v/V or suffixes."""
    cleaned = (ver or "").strip().lstrip("vV")
    nums = [int(part) for part in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    """Compare padded numeric version tuples accurately."""
    v_lat = list(parse_version(latest))
    v_cur = list(parse_version(current))
    max_len = max(len(v_lat), len(v_cur))
    v_lat.extend([0] * (max_len - len(v_lat)))
    v_cur.extend([0] * (max_len - len(v_cur)))
    return tuple(v_lat) > tuple(v_cur)


def parse_release_payload(data: dict) -> ReleaseInfo:
    """Parse a GitHub Release JSON object and select the best Windows .exe Setup asset."""
    tag = str(data.get("tag_name") or "").strip()
    version = tag.lstrip("vV") or "0.0.0"
    title = str(data.get("name") or tag or f"v{version}").strip()
    notes = str(data.get("body") or "").strip()
    html_url = str(data.get("html_url") or "").strip()

    assets = data.get("assets") or []
    exe_assets = [
        a for a in assets
        if isinstance(a, dict)
        and str(a.get("name") or "").lower().endswith(".exe")
        and a.get("browser_download_url")
    ]
    chosen = None
    for a in exe_assets:
        if "setup" in str(a.get("name") or "").lower():
            chosen = a
            break
    if chosen is None and exe_assets:
        chosen = exe_assets[0]

    return ReleaseInfo(
        tag_name=tag,
        version=version,
        title=title,
        notes=notes,
        html_url=html_url,
        asset_name=str(chosen.get("name") or "") if chosen else "",
        asset_url=str(chosen.get("browser_download_url") or "") if chosen else "",
        asset_size=int(chosen.get("size") or 0) if chosen else 0,
    )


def fetch_latest_release(repo: str = GITHUB_REPO, timeout: float = 10.0) -> ReleaseInfo:
    """Fetch latest release metadata from GitHub Releases API."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"GeminiIME/{APP_VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            return parse_release_payload(data)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RuntimeError("仓库暂未发布任何 Release 版本。") from exc
        if exc.code == 403:
            raise RuntimeError("GitHub API 请求过于频繁，请稍后再试。") from exc
        raise RuntimeError(f"检查更新失败（HTTP {exc.code}）。") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接 GitHub（请检查网络或代理）：{exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("连接 GitHub 超时，请稍后重试。") from exc
    except Exception as exc:
        raise RuntimeError(f"解析更新信息失败：{exc}") from exc


def download_release_asset(
    asset_url: str,
    filename: str,
    dest_dir: Optional[str] = None,
    progress_cb: DownloadProgressCallback = None,
    timeout: float = 30.0,
) -> str:
    """Download a GitHub Release asset atomically to %TEMP%\\GeminiIME_Updates."""
    if not asset_url:
        raise ValueError("安装包下载地址为空。")
    target_dir = dest_dir or os.path.join(tempfile.gettempdir(), "GeminiIME_Updates")
    os.makedirs(target_dir, exist_ok=True)
    safe_name = os.path.basename(filename or "GeminiIME-Setup.exe")
    if not safe_name.lower().endswith(".exe"):
        safe_name += ".exe"
    final_path = os.path.join(target_dir, safe_name)
    part_path = final_path + ".part"

    req = urllib.request.Request(
        asset_url,
        headers={"User-Agent": f"GeminiIME/{APP_VERSION}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            with open(part_path, "wb") as out_f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out_f.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)
        os.replace(part_path, final_path)
        return final_path
    except Exception as exc:
        if os.path.exists(part_path):
            try:
                os.remove(part_path)
            except OSError:
                pass
        if isinstance(exc, urllib.error.URLError):
            raise RuntimeError(f"下载安装包失败（请检查网络或代理）：{exc.reason}") from exc
        raise RuntimeError(f"下载安装包失败：{exc}") from exc
