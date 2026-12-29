"""ModeManager CRUD, 영구 저장(modes.json), 안전한 실행/종료 테스트."""

from __future__ import annotations

from pathlib import Path

from pclauncher.mode_manager import LaunchItem, ModeConfig, ModeManager


def test_mode_manager_crud_and_persistence(tmp_path: Path) -> None:
    config_file = tmp_path / "modes.json"
    manager = ModeManager(config_path=config_file)

    assert config_file.exists()
    assert len(manager.modes) == 2

    # Add custom mode
    custom = ModeConfig(
        id="focus_mode",
        name="집중 모드",
        description="테스트용 커스텀 모드",
        accent_color="#059669",
        launch_items=[LaunchItem(name="GitHub", target="https://github.com", kind="url")],
        terminate_processes=["nonexistent_app_xyz.exe"],
    )
    manager.add_mode(custom)
    assert manager.get_mode("focus_mode") is not None

    # Reload from disk to verify persistence
    reloaded = ModeManager(config_path=config_file)
    loaded_custom = reloaded.get_mode("focus_mode")
    assert loaded_custom is not None
    assert loaded_custom.name == "집중 모드"
    assert loaded_custom.launch_items[0].target == "https://github.com"

    # Update mode
    loaded_custom.name = "초집중 모드"
    assert reloaded.update_mode(loaded_custom) is True
    assert ModeManager(config_path=config_file).get_mode("focus_mode").name == "초집중 모드"

    # Delete mode
    assert reloaded.delete_mode("focus_mode") is True
    assert ModeManager(config_path=config_file).get_mode("focus_mode") is None


def test_terminate_nonexistent_process_skips_safely() -> None:
    entry = ModeManager.terminate_process_by_name("definitely_not_running_process_99999.exe")
    assert entry.status == "skipped"
    assert "건너뜀" in entry.message


def test_launch_missing_file_skips_safely(tmp_path: Path) -> None:
    missing = LaunchItem(name="없는앱", target=str(tmp_path / "missing.exe"), kind="app")
    entry = ModeManager.launch_item(missing)
    assert entry.status == "skipped"
    assert "찾을 수 없음" in entry.message


def test_apply_mode_skips_gracefully(tmp_path: Path) -> None:
    config_file = tmp_path / "modes.json"
    manager = ModeManager(config_path=config_file)
    safe_mode = ModeConfig(
        id="safe_test",
        name="안전 테스트",
        launch_items=[LaunchItem(name="없는폴더", target=str(tmp_path / "no_dir"), kind="folder")],
        terminate_processes=["not_running_proc_12345.exe"],
    )
    manager.add_mode(safe_mode)

    result = manager.apply_mode("safe_test")
    assert result.error_count == 0
    assert result.skipped_count == 2
    assert len(result.entries) == 2
