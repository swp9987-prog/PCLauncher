"""게임 플랫폼 스캐너(Steam, Epic, Riot, Battle.net, Nexon) 단위 테스트."""

from __future__ import annotations

import json
from pathlib import Path

from pclauncher.game_scanner import (
    scan_all_game_platforms,
    scan_epic_games,
    scan_riot_games,
    scan_steam_games,
)
from pclauncher.mode_manager import infer_launch_kind


def test_scan_steam_games_parses_acf_and_excludes_redist(tmp_path: Path) -> None:
    steamapps = tmp_path / "steamapps"
    steamapps.mkdir(parents=True)

    # 정상 게임
    (steamapps / "appmanifest_1091500.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"1091500"\n\t"name"\t\t"Cyberpunk 2077"\n'
        '\t"installdir"\t\t"Cyberpunk 2077"\n\t"SizeOnDisk"\t\t"81445041657"\n}\n',
        encoding="utf-8",
    )
    # Steamworks Common Redistributables (제외되어야 함)
    (steamapps / "appmanifest_228980.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"228980"\n\t"name"\t\t"Steamworks Common Redistributables"\n'
        '\t"SizeOnDisk"\t\t"275306772"\n}\n',
        encoding="utf-8",
    )

    games = scan_steam_games(steam_root=tmp_path)
    assert len(games) == 1
    assert games[0].name == "Cyberpunk 2077"
    assert games[0].platform == "Steam"
    assert games[0].launch_target == "steam://rungameid/1091500"
    assert games[0].size_bytes == 81445041657


def test_scan_epic_games_parses_manifest(tmp_path: Path) -> None:
    game_dir = tmp_path / "Fortnite"
    game_dir.mkdir()
    manifest_dir = tmp_path / "Manifests"
    manifest_dir.mkdir()

    payload = {
        "DisplayName": "Fortnite",
        "AppName": "Fortnite",
        "InstallLocation": str(game_dir),
        "InstallSize": 45000000000,
        "bIsIncompleteInstall": False,
    }
    (manifest_dir / "fortnite.item").write_text(json.dumps(payload), encoding="utf-8")

    games = scan_epic_games(manifests_dir=manifest_dir)
    assert len(games) == 1
    assert games[0].name == "Fortnite"
    assert games[0].platform == "Epic Games"
    assert games[0].launch_target.startswith("com.epicgames.launcher://apps/Fortnite")
    assert infer_launch_kind(games[0].launch_target) == "url"


def test_scan_riot_games_parses_installs_json(tmp_path: Path) -> None:
    lol_dir = tmp_path / "League of Legends"
    lol_dir.mkdir()
    client_exe = tmp_path / "RiotClientServices.exe"
    client_exe.write_bytes(b"")

    meta = tmp_path / "RiotClientInstalls.json"
    meta.write_text(
        json.dumps({"associated_client": {str(lol_dir): str(client_exe)}}),
        encoding="utf-8",
    )

    games = scan_riot_games(installs_json=meta)
    assert len(games) == 1
    assert games[0].name == "League of Legends"
    assert games[0].platform == "Riot Games"
    assert "--launch-product=league_of_legends" in games[0].launch_args


def test_scan_all_game_platforms_runs_cleanly() -> None:
    games = scan_all_game_platforms(force_refresh=True)
    assert isinstance(games, list)
