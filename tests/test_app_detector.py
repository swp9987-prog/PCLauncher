"""app_detector 자동 탐지 및 기본 프리셋 생성 테스트."""

from __future__ import annotations

from pathlib import Path

from pclauncher.app_detector import (
    _infer_process_name,
    _is_excluded_shortcut,
    _is_excluded_uwp_app,
    build_default_modes_data,
    detect_installed_apps,
    discover_running_user_apps,
    get_installed_apps_catalog,
)
from pclauncher.mode_manager import infer_launch_kind


def test_detect_installed_apps_with_mock_paths() -> None:
    fake_existing = {
        r"c:\program files (x86)\steam\steam.exe",
        r"c:\program files\google\chrome\application\chrome.exe",
    }

    def fake_exists(path: Path) -> bool:
        return str(path).lower() in fake_existing

    detected = detect_installed_apps(exists_fn=fake_exists)
    names = {app.name for app in detected}
    assert "Steam" in names
    assert "Google Chrome" in names
    assert "Riot Client" not in names


def test_build_default_modes_structure() -> None:
    modes = build_default_modes_data()
    assert len(modes) == 2
    ids = {m["id"] for m in modes}
    assert ids == {"game_mode", "work_mode"}

    game = next(m for m in modes if m["id"] == "game_mode")
    work = next(m for m in modes if m["id"] == "work_mode")
    assert game["name"] == "게임 모드"
    assert work["name"] == "작업 모드"
    assert isinstance(game["launch_items"], list)
    assert isinstance(work["terminate_processes"], list)


def test_shortcut_filtering_and_process_inference() -> None:
    assert _is_excluded_shortcut("Uninstall MyApp", r"C:\Apps\unins000.exe") is True
    assert _is_excluded_shortcut("도움말", r"C:\Apps\app.exe") is True
    assert _is_excluded_shortcut("Google Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe") is False
    assert _infer_process_name(r"C:\Discord\Update.exe", "--processStart Discord.exe") == "Discord.exe"
    assert _infer_process_name(r"C:\Steam\steam.exe", "") == "steam.exe"
    assert _is_excluded_uwp_app("피드백 허브", "Microsoft.WindowsFeedbackHub_8wekyb3d8bbwe!App") is True
    assert _is_excluded_uwp_app("Slack", "com.tinyspeck.slackdesktop_8yrtsj140pw4g!Slack") is False
    assert infer_launch_kind(r"shell:AppsFolder\com.tinyspeck.slackdesktop_8yrtsj140pw4g!Slack") == "url"


def test_catalog_and_running_user_apps_deduplicated() -> None:
    catalog = get_installed_apps_catalog(force_refresh=True)
    names_lower = [a.name.lower() for a in catalog]
    assert len(names_lower) == len(set(names_lower))
    running = discover_running_user_apps()
    assert isinstance(running, list)
