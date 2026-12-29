"""AppCatalogManager 범용 앱·게임 카테고리 자동 분류 및 커스텀 카테고리 영구 저장 테스트."""

from __future__ import annotations

from pathlib import Path

from pclauncher.app_catalog import AppCatalogManager, classify_app_category
from pclauncher.app_detector import DetectedApp
from pclauncher.game_scanner import DetectedGame


def test_classify_app_category_rules() -> None:
    assert classify_app_category("Google Chrome", process_name="chrome.exe") == "브라우저"
    assert classify_app_category("Visual Studio Code", process_name="Code.exe") == "개발"
    assert classify_app_category("Discord", process_name="Discord.exe") == "커뮤니케이션"
    assert (
        classify_app_category("Microsoft Teams", target=r"shell:AppsFolder\MSTeams_8wekyb3d8bbwe!MSTeams")
        == "커뮤니케이션"
    )
    assert classify_app_category("Steam", process_name="steam.exe") == "게임"
    assert classify_app_category("Bandizip", process_name="Bandizip.exe") == "유틸리티"
    assert classify_app_category("Notion", process_name="Notion.exe") == "문서 · 생산성"
    assert classify_app_category("OBS Studio", process_name="obs64.exe") == "미디어 · 디자인"
    assert classify_app_category("Unknown Custom Tool", process_name="mytool.exe") == "기타"


def test_custom_categories_and_overrides_persistence(tmp_path: Path) -> None:
    cfg = tmp_path / "categories.json"
    mgr = AppCatalogManager(config_path=cfg)

    ok, _ = mgr.add_custom_category("업무 필수")
    assert ok is True
    assert "업무 필수" in mgr.get_all_categories()

    # 중복 추가 거부
    ok_dup, _ = mgr.add_custom_category("업무 필수")
    assert ok_dup is False

    fake_apps = [
        DetectedApp(name="Google Chrome", target=r"C:\chrome.exe", process_name="chrome.exe"),
        DetectedApp(name="Bandizip", target=r"C:\Bandizip.exe", process_name="Bandizip.exe"),
    ]
    fake_games = [
        DetectedGame(
            id="steam_730",
            name="Counter-Strike 2",
            platform="Steam",
            launch_kind="url",
            launch_target="steam://rungameid/730",
            size_bytes=50_000_000_000,
        )
    ]

    entries = mgr.build_entries(apps=fake_apps, games=fake_games)
    chrome = next(e for e in entries if e.name == "Google Chrome")
    assert chrome.category == "브라우저"

    # 사용자 재분류 후 재로딩 검증
    mgr.set_entry_category(chrome.key, "업무 필수")
    reloaded = AppCatalogManager(config_path=cfg)
    assert "업무 필수" in reloaded.custom_categories
    reloaded_entries = reloaded.build_entries(apps=fake_apps, games=fake_games)
    chrome_after = next(e for e in reloaded_entries if e.name == "Google Chrome")
    assert chrome_after.category == "업무 필수"

    # 커스텀 카테고리 삭제 시 자동 분류 복원
    assert reloaded.delete_custom_category("업무 필수") is True
    restored = reloaded.build_entries(apps=fake_apps, games=fake_games)
    assert next(e for e in restored if e.name == "Google Chrome").category == "브라우저"


def test_custom_app_add_persist_and_delete(tmp_path: Path) -> None:
    cfg = tmp_path / "categories.json"
    mgr = AppCatalogManager(config_path=cfg)

    ok, _, entry = mgr.add_custom_app(
        name="포터블 도구",
        target=r"D:\Portable\MyTool.exe",
        category="유틸리티",
    )
    assert ok is True
    assert entry is not None
    assert entry.is_custom is True
    assert entry.category == "유틸리티"

    # 중복 등록 방지
    ok_dup, _, _ = mgr.add_custom_app(name="포터블 도구", target=r"D:\Portable\MyTool.exe")
    assert ok_dup is False

    # 디스크 재로딩 후 유지 확인
    reloaded = AppCatalogManager(config_path=cfg)
    entries = reloaded.build_entries(apps=[], games=[])
    assert len(entries) == 1
    assert entries[0].name == "포터블 도구"
    assert entries[0].is_custom is True

    # 삭제 후 제거 확인
    assert reloaded.delete_custom_app(entries[0].key) is True
    assert AppCatalogManager(config_path=cfg).build_entries(apps=[], games=[]) == []


def test_store_app_entry_classification(tmp_path: Path) -> None:
    cfg = tmp_path / "categories.json"
    mgr = AppCatalogManager(config_path=cfg)
    store_apps = [
        DetectedApp(
            name="Slack",
            target=r"shell:AppsFolder\com.tinyspeck.slackdesktop_8yrtsj140pw4g!Slack",
            process_name="Microsoft Store 앱",
            category="store",
        ),
        DetectedApp(
            name="Minecraft Launcher",
            target=r"shell:AppsFolder\Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft",
            process_name="Microsoft Store 앱",
            category="store",
        ),
    ]
    entries = mgr.build_entries(apps=store_apps, games=[])
    by_name = {e.name: e for e in entries}
    assert by_name["Slack"].category == "커뮤니케이션"
    assert by_name["Slack"].is_store is True
    assert by_name["Minecraft Launcher"].category == "게임"
    assert by_name["Minecraft Launcher"].is_store is True
