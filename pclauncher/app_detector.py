"""Windows PC에 설치된 주요 프로그램 자동 탐지 및 기본 프리셋 생성 모듈."""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List

import psutil


@dataclass
class DetectedApp:
    """탐지된 설치 프로그램 정보."""

    name: str
    target: str
    args: str = ""
    process_name: str = ""
    category: str = "general"  # "game" | "work" | "comm"


def _find_first_existing(candidates: List[str], exists_fn: Callable[[Path], bool]) -> str | None:
    for raw in candidates:
        expanded = Path(os.path.expandvars(raw))
        if exists_fn(expanded):
            return str(expanded)
    return None


def _detect_discord(exists_fn: Callable[[Path], bool]) -> DetectedApp | None:
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return None
    update_exe = Path(local_app) / "Discord" / "Update.exe"
    if exists_fn(update_exe):
        return DetectedApp(
            name="Discord",
            target=str(update_exe),
            args="--processStart Discord.exe",
            process_name="Discord.exe",
            category="game",
        )
    discord_dir = Path(local_app) / "Discord"
    if discord_dir.is_dir():
        app_dirs = sorted(discord_dir.glob("app-*"), reverse=True)
        for app_dir in app_dirs:
            exe = app_dir / "Discord.exe"
            if exists_fn(exe):
                return DetectedApp(
                    name="Discord",
                    target=str(exe),
                    process_name="Discord.exe",
                    category="game",
                )
    return None


def detect_installed_apps(exists_fn: Callable[[Path], bool] | None = None) -> List[DetectedApp]:
    """이 PC에 실제로 설치된 게임 런처 및 작업용 앱을 탐지합니다."""
    check_exists = exists_fn or (lambda p: p.is_file())
    detected: List[DetectedApp] = []

    app_specs = [
        # 게임 런처
        (
            "Steam",
            [
                r"C:\Program Files (x86)\Steam\steam.exe",
                r"C:\Program Files\Steam\steam.exe",
            ],
            "steam.exe",
            "game",
        ),
        (
            "Riot Client",
            [
                r"C:\Riot Games\Riot Client\RiotClientServices.exe",
            ],
            "RiotClientServices.exe",
            "game",
        ),
        (
            "Battle.net",
            [
                r"C:\Program Files (x86)\Battle.net\Battle.net Launcher.exe",
                r"C:\Program Files\Battle.net\Battle.net Launcher.exe",
            ],
            "Battle.net.exe",
            "game",
        ),
        (
            "Epic Games Launcher",
            [
                r"C:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
                r"C:\Program Files\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
            ],
            "EpicGamesLauncher.exe",
            "game",
        ),
        # 작업용 앱
        (
            "Visual Studio Code",
            [
                r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
                r"C:\Program Files\Microsoft VS Code\Code.exe",
            ],
            "Code.exe",
            "work",
        ),
        (
            "Cursor",
            [
                r"%LOCALAPPDATA%\Programs\cursor\Cursor.exe",
            ],
            "Cursor.exe",
            "work",
        ),
        (
            "Google Chrome",
            [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            ],
            "chrome.exe",
            "work",
        ),
        (
            "Microsoft Edge",
            [
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            ],
            "msedge.exe",
            "work",
        ),
        (
            "Windows Terminal",
            [
                r"%LOCALAPPDATA%\Microsoft\WindowsApps\wt.exe",
            ],
            "WindowsTerminal.exe",
            "work",
        ),
        (
            "Notion",
            [
                r"%LOCALAPPDATA%\Programs\Notion\Notion.exe",
            ],
            "Notion.exe",
            "work",
        ),
        (
            "Slack",
            [
                r"%LOCALAPPDATA%\Slack\slack.exe",
            ],
            "slack.exe",
            "work",
        ),
    ]

    for name, candidates, proc_name, category in app_specs:
        found = _find_first_existing(candidates, check_exists)
        if found:
            detected.append(
                DetectedApp(
                    name=name,
                    target=found,
                    process_name=proc_name,
                    category=category,
                )
            )

    discord = _detect_discord(check_exists)
    if discord:
        detected.append(discord)

    return detected


def build_default_modes_data(exists_fn: Callable[[Path], bool] | None = None) -> List[dict]:
    """탐지된 설치 프로그램을 기반으로 기본 게임 모드/작업 모드 프리셋을 생성합니다."""
    detected = detect_installed_apps(exists_fn=exists_fn)

    game_apps = [app for app in detected if app.category == "game"]
    work_apps = [app for app in detected if app.category == "work"]

    # 게임 모드: Steam, Discord 우선 실행 (다른 게임 런처도 탐지되면 포함하되 최대 3개로 깔끔하게 구성)
    game_priority = {"Steam": 0, "Discord": 1, "Riot Client": 2, "Battle.net": 3, "Epic Games Launcher": 4}
    game_apps_sorted = sorted(game_apps, key=lambda a: game_priority.get(a.name, 99))

    game_launch = [
        {
            "name": app.name,
            "kind": "app",
            "target": app.target,
            "args": app.args,
        }
        for app in game_apps_sorted[:3]
    ]

    # 게임 모드에서 정리할 작업용 앱 (에디터 등, 브라우저는 선택적으로 정리 가능)
    game_terminate: List[str] = []
    for app in work_apps:
        if app.process_name in ("Code.exe", "Cursor.exe", "Notion.exe", "slack.exe"):
            if app.process_name not in game_terminate:
                game_terminate.append(app.process_name)
    if not game_terminate:
        game_terminate = ["Code.exe"]

    # 작업 모드: 코드 에디터 + 주 브라우저(Chrome 우선, 없으면 Edge) + 자주 쓰는 폴더
    work_launch: List[dict] = []
    editor_names = ("Visual Studio Code", "Cursor")
    for editor in editor_names:
        match = next((a for a in work_apps if a.name == editor), None)
        if match:
            work_launch.append(
                {
                    "name": match.name,
                    "kind": "app",
                    "target": match.target,
                    "args": match.args,
                }
            )
            break

    browser_names = ("Google Chrome", "Microsoft Edge")
    for browser in browser_names:
        match = next((a for a in work_apps if a.name == browser), None)
        if match:
            work_launch.append(
                {
                    "name": match.name,
                    "kind": "app",
                    "target": match.target,
                    "args": match.args,
                }
            )
            break

    documents_dir = Path.home() / "Documents"
    if documents_dir.exists():
        work_launch.append(
            {
                "name": "문서 폴더",
                "kind": "folder",
                "target": str(documents_dir),
                "args": "",
            }
        )

    work_launch.append(
        {
            "name": "GitHub",
            "kind": "url",
            "target": "https://github.com",
            "args": "",
        }
    )

    work_terminate: List[str] = []
    for app in game_apps_sorted:
        if app.process_name and app.process_name not in work_terminate:
            work_terminate.append(app.process_name)
    if not work_terminate:
        work_terminate = ["steam.exe", "Discord.exe"]

    return [
        {
            "id": "game_mode",
            "name": "게임 모드",
            "description": "게임 런처와 디스코드를 실행하고 작업용 앱을 정리해 게임에 집중합니다.",
            "accent_color": "#7C3AED",
            "launch_items": game_launch,
            "terminate_processes": game_terminate,
        },
        {
            "id": "work_mode",
            "name": "작업 모드",
            "description": "코드 에디터·브라우저·작업 폴더를 열고 게임 런처를 정리해 업무 환경을 준비합니다.",
            "accent_color": "#2563EB",
            "launch_items": work_launch,
            "terminate_processes": work_terminate,
        },
    ]


# ── 전체 설치된 앱 / 실행 중인 앱 카탈로그 수집 (모드 편집 UX용) ─────────────

_EXCLUDED_SHORTCUT_KEYWORDS = (
    "uninstall",
    "uninstaller",
    "remove ",
    "제거",
    "삭제",
    "도움말",
    "매뉴얼",
    "readme",
    "manual",
    "documentation",
    "license",
    "release notes",
    "website",
    "홈페이지",
    "업데이트 확인",
    "bug report",
    "crash",
    "repair",
    "modify",
)

_EXCLUDED_EXE_NAMES = {
    "uninstall.exe",
    "unins000.exe",
    "unins001.exe",
    "uninst.exe",
    "msiexec.exe",
    "hh.exe",
    "rundll32.exe",
    "regsvr32.exe",
    "setup.exe",
    "svchost.exe",
    "csrss.exe",
    "dwm.exe",
    "smss.exe",
    "lsass.exe",
    "services.exe",
    "wininit.exe",
    "winlogon.exe",
    "sihost.exe",
    "fontdrvhost.exe",
    "conhost.exe",
    "ctfmon.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "runtimebroker.exe",
    "taskhostw.exe",
    "applicationframehost.exe",
    "textinputhost.exe",
    "dllhost.exe",
    "wmiprvse.exe",
    "spoolsv.exe",
    "audiodg.exe",
    "memory compression",
    "registry",
    "system",
    "system idle process",
    "python.exe",
    "pythonw.exe",
}

_ALLOWED_SYSTEM32_EXES = {
    "notepad.exe",
    "calc.exe",
    "mspaint.exe",
    "cmd.exe",
    "taskmgr.exe",
    "snippingtool.exe",
}

_PROCESS_START_RE = re.compile(r"--processStart\s+\"?([^\s\"]+\.exe)\"?", re.IGNORECASE)
_CATALOG_CACHE: List[DetectedApp] | None = None


def _is_excluded_shortcut(name: str, target_path: str) -> bool:
    name_low = name.strip().lower()
    if not name_low:
        return True
    if any(kw in name_low for kw in _EXCLUDED_SHORTCUT_KEYWORDS):
        return True
    exe_name = Path(target_path).name.lower()
    if exe_name in _EXCLUDED_EXE_NAMES or exe_name.startswith("unins"):
        return True
    win_dir = os.environ.get("WINDIR", r"C:\Windows").lower()
    target_low = target_path.lower()
    if (
        target_low.startswith(win_dir + "\\system32")
        or target_low.startswith(win_dir + "\\syswow64")
    ) and exe_name not in _ALLOWED_SYSTEM32_EXES:
        return True
    return False


def _infer_process_name(target_path: str, args: str) -> str:
    if args:
        match = _PROCESS_START_RE.search(args)
        if match:
            return match.group(1)
    return Path(target_path).name


_EXCLUDED_UWP_NAMES = {
    "get started",
    "피드백 허브",
    "feedback hub",
    "도움말",
    "get help",
    "windows backup",
    "click to do",
    "빠른 지원",
    "quick assist",
    "family",
    "microsoft family",
    "mixed reality portal",
    "tips",
    "팁",
    "cortana",
    "mobile plans",
    "phone link",
    "xbox game bar plugin",
}

_EXCLUDED_UWP_PREFIXES = (
    "microsoftwindows.client.",
    "microsoft.windowsapp",
    "microsoft.ui.",
    "microsoft.vclibs",
    "microsoft.net.",
    "microsoft.services.",
    "microsoft.advertising",
)


def _is_excluded_uwp_app(name: str, aumid: str) -> bool:
    name_low = name.strip().lower()
    aumid_low = aumid.strip().lower()
    if not name_low or "!" not in aumid_low:
        return True
    if name_low in _EXCLUDED_UWP_NAMES:
        return True
    if any(kw in name_low for kw in _EXCLUDED_SHORTCUT_KEYWORDS):
        return True
    if any(aumid_low.startswith(pref) for pref in _EXCLUDED_UWP_PREFIXES):
        return True
    return False


def _scan_windows_shortcuts_and_store() -> List[DetectedApp]:
    """단일 PowerShell 호출로 시작 메뉴·바탕화면 .lnk 바로가기와 Microsoft Store(UWP) 앱을 함께 수집합니다."""
    if os.name != "nt":
        return []

    ps_script = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
$sh = New-Object -ComObject WScript.Shell
$dirs = @(
  [Environment]::GetFolderPath('CommonPrograms'),
  [Environment]::GetFolderPath('Programs'),
  [Environment]::GetFolderPath('Desktop'),
  [Environment]::GetFolderPath('CommonDesktopDirectory')
) | Where-Object { $_ -and (Test-Path $_) }
$lnkList = foreach ($d in $dirs) {
  Get-ChildItem -Path $d -Filter '*.lnk' -Recurse -File | ForEach-Object {
    $sc = $sh.CreateShortcut($_.FullName)
    if ($sc.TargetPath) {
      [PSCustomObject]@{
        kind = 'lnk'
        name = $_.BaseName
        target = $sc.TargetPath
        args = $sc.Arguments
      }
    }
  }
}
$uwpList = (New-Object -ComObject Shell.Application).NameSpace('shell:AppsFolder').Items() | ForEach-Object {
  if ($_.Path -like '*!*') {
    [PSCustomObject]@{
      kind = 'store'
      name = $_.Name
      target = $_.Path
      args = ''
    }
  }
}
$all = @($lnkList) + @($uwpList)
if ($null -eq $all -or $all.Count -eq 0) { '[]' } else { @($all) | ConvertTo-Json -Compress }
"""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        raw = res.stdout.strip()
        if not raw:
            return []
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            parsed = [parsed]
        if not isinstance(parsed, list):
            return []
    except Exception:
        return []

    results: List[DetectedApp] = []
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        kind = str(entry.get("kind") or "").strip().lower()
        name = str(entry.get("name") or "").strip()
        target = str(entry.get("target") or "").strip()
        args = str(entry.get("args") or "").strip()

        if kind == "store":
            if _is_excluded_uwp_app(name, target):
                continue
            results.append(
                DetectedApp(
                    name=name,
                    target=f"shell:AppsFolder\\{target}",
                    args="",
                    process_name="Microsoft Store 앱",
                    category="store",
                )
            )
            continue

        if not target or not target.lower().endswith(".exe"):
            continue
        if _is_excluded_shortcut(name, target):
            continue
        target_p = Path(target)
        if not target_p.is_file():
            continue
        results.append(
            DetectedApp(
                name=name,
                target=str(target_p),
                args=args,
                process_name=_infer_process_name(str(target_p), args),
                category="shortcut",
            )
        )
    return results


def _get_visible_window_pids() -> set[int]:
    """현재 화면에 보이는 일반 창을 가진 프로세스 PID 집합을 반환합니다."""
    if os.name != "nt":
        return set()
    pids: set[int] = set()
    try:
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def callback(hwnd: int, _lparam: int) -> bool:
            if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
                pid = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value:
                    pids.add(int(pid.value))
            return True

        user32.EnumWindows(WNDENUMPROC(callback), 0)
    except Exception:
        pass
    return pids


def discover_running_user_apps(only_windowed: bool = False) -> List[DetectedApp]:
    """현재 실행 중인 일반 사용자 프로그램 목록을 수집합니다 (Windows 시스템 프로세스 제외)."""
    seen_proc: set[str] = set()
    apps: List[DetectedApp] = []
    win_dir = os.environ.get("WINDIR", r"C:\Windows").lower()
    my_pid = os.getpid()
    window_pids = _get_visible_window_pids()

    for proc in psutil.process_iter(attrs=["pid", "name", "exe"]):
        try:
            pid = proc.info.get("pid")
            name = (proc.info.get("name") or "").strip()
            exe = (proc.info.get("exe") or "").strip()
            if not name or not exe or pid == my_pid:
                continue
            if only_windowed and pid not in window_pids:
                continue
            name_low = name.lower()
            if name_low in _EXCLUDED_EXE_NAMES or name_low in seen_proc:
                continue
            exe_low = exe.lower()
            if (
                exe_low.startswith(win_dir + "\\system32")
                or exe_low.startswith(win_dir + "\\syswow64")
            ) and name_low not in _ALLOWED_SYSTEM32_EXES:
                continue
            if not Path(exe).is_file():
                continue
            seen_proc.add(name_low)
            display = Path(name).stem
            is_windowed = pid in window_pids
            apps.append(
                DetectedApp(
                    name=display,
                    target=exe,
                    args="",
                    process_name=name,
                    category="running_window" if is_windowed else "running",
                )
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    # 화면에 창이 떠 있는 앱을 최상단에 정렬
    apps.sort(key=lambda a: (0 if a.category == "running_window" else 1, a.name.lower()))
    return apps


def get_installed_apps_catalog(force_refresh: bool = False) -> List[DetectedApp]:
    """시작 메뉴·바탕화면 바로가기 + 주요 탐지 앱을 합쳐 중복 제거된 설치 앱 카탈로그를 반환합니다."""
    global _CATALOG_CACHE
    if _CATALOG_CACHE is not None and not force_refresh:
        return list(_CATALOG_CACHE)

    combined: dict[tuple[str, str], DetectedApp] = {}
    seen_names: set[str] = set()
    seen_plain_targets: set[str] = set()

    # 1) 주요 큐레이션 앱 먼저 등록 (이름이 깔끔함)
    for app in detect_installed_apps():
        key = (app.target.lower(), app.args.lower())
        combined[key] = app
        seen_names.add(app.name.lower())
        if not app.args:
            seen_plain_targets.add(app.target.lower())

    # 2) 시작 메뉴·바탕화면 바로가기 + Microsoft Store(UWP) 앱 병합
    for app in _scan_windows_shortcuts_and_store():
        key = (app.target.lower(), app.args.lower())
        name_low = app.name.lower()
        target_low = app.target.lower()
        if key in combined or name_low in seen_names:
            continue
        if not app.args and target_low in seen_plain_targets:
            continue
        combined[key] = app
        seen_names.add(name_low)
        if not app.args:
            seen_plain_targets.add(target_low)

    catalog = sorted(combined.values(), key=lambda a: a.name.lower())
    _CATALOG_CACHE = catalog
    return list(catalog)

