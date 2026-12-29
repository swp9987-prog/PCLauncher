"""주요 게임 플랫폼(Steam, Epic Games, Riot Games, Battle.net, Nexon) 설치 게임 자동 스캐너."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List


# Steamworks Common Redistributables, Proton 등 비게임 런타임 AppID 제외
_STEAM_EXCLUDED_APPIDS = {
    "228980",  # Steamworks Common Redistributables
    "1070560",  # Steam Linux Runtime
    "1391110",
    "1628350",
    "1493710",
}

_STEAM_EXCLUDED_KEYWORDS = (
    "redistributable",
    "dedicated server",
    "sdk",
    "proton ",
    "steam linux runtime",
)

_RIOT_PRODUCT_MAP = {
    "league of legends": ("League of Legends", "league_of_legends"),
    "teamfight tactics": ("Teamfight Tactics", "league_of_legends"),
    "valorant": ("VALORANT", "valorant"),
    "legends of runeterra": ("Legends of Runeterra", "bacon"),
    "2xko": ("2XKO", "lion"),
}

_BNET_KNOWN_GAMES = [
    ("Overwatch", "Overwatch", ("Overwatch Launcher.exe", "_retail_/Overwatch.exe")),
    ("Hearthstone", "Hearthstone", ("Hearthstone Beta Launcher.exe", "Hearthstone.exe")),
    ("Diablo IV", "Diablo IV", ("Diablo IV Launcher.exe", "Diablo IV.exe")),
    ("Diablo III", "Diablo III", ("Diablo III Launcher.exe", "Diablo III.exe")),
    ("Diablo II Resurrected", "Diablo II Resurrected", ("Diablo II Resurrected Launcher.exe", "D2R.exe")),
    ("World of Warcraft", "World of Warcraft", ("World of Warcraft Launcher.exe",)),
    ("StarCraft II", "StarCraft II", ("StarCraft II.exe",)),
    ("StarCraft", "StarCraft", ("StarCraft Launcher.exe",)),
    ("Heroes of the Storm", "Heroes of the Storm", ("Heroes of the Storm.exe",)),
]

_NEXON_KNOWN_GAMES = [
    ("Maple", "메이플스토리 (MapleStory)", ("GameLauncher.exe", "MapleStory.exe")),
    ("MapleStoryM", "메이플스토리M", ("MapleStoryM.exe",)),
    ("DungeonAndFighter", "던전앤파이터", ("DNF.exe",)),
    ("FCOnline", "FC 온라인", ("fclauncher.exe",)),
    ("SuddenAttack", "서든어택", ("suddenattack.exe",)),
]

_VDF_KV_RE = re.compile(r'"([^"]+)"\s+"([^"]*)"')
_GAMES_CACHE: List["DetectedGame"] | None = None


@dataclass(frozen=True)
class DetectedGame:
    """게임 플랫폼에서 탐지된 설치 게임 정보."""

    id: str
    name: str
    platform: str  # "Steam" | "Epic Games" | "Riot Games" | "Battle.net" | "Nexon"
    launch_kind: str  # "url" | "app"
    launch_target: str
    launch_args: str = ""
    install_dir: str = ""
    size_bytes: int = 0  # 0이면 용량 미제공(매니페스트 미포함)


def _parse_vdf_kv_pairs(text: str) -> dict[str, str]:
    """단순 VDF/ACF 키-값 쌍을 딕셔너리로 파싱합니다."""
    result: dict[str, str] = {}
    for key, val in _VDF_KV_RE.findall(text):
        key_low = key.lower()
        if key_low not in result:
            result[key_low] = val.replace("\\\\", "\\")
    return result


def scan_steam_games(steam_root: Path | None = None) -> List[DetectedGame]:
    """Steam libraryfolders.vdf 및 appmanifest_*.acf를 파싱해 설치된 모든 Steam 게임을 반환합니다."""
    candidates = (
        [steam_root]
        if steam_root is not None
        else [
            Path(r"C:\Program Files (x86)\Steam"),
            Path(r"C:\Program Files\Steam"),
        ]
    )

    library_roots: List[Path] = []
    seen_libs: set[str] = set()

    for root in candidates:
        if not root or not root.exists():
            continue
        norm = str(root.resolve()).lower()
        if norm not in seen_libs:
            seen_libs.add(norm)
            library_roots.append(root)

        vdf = root / "steamapps" / "libraryfolders.vdf"
        if vdf.is_file():
            try:
                content = vdf.read_text(encoding="utf-8", errors="ignore")
                for key, val in _VDF_KV_RE.findall(content):
                    if key.lower() == "path" and val:
                        lib_path = Path(val.replace("\\\\", "\\"))
                        if lib_path.exists():
                            lib_norm = str(lib_path.resolve()).lower()
                            if lib_norm not in seen_libs:
                                seen_libs.add(lib_norm)
                                library_roots.append(lib_path)
            except OSError:
                pass

    games: List[DetectedGame] = []
    seen_appids: set[str] = set()

    for lib in library_roots:
        steamapps = lib / "steamapps"
        if not steamapps.is_dir():
            continue
        for acf in steamapps.glob("appmanifest_*.acf"):
            try:
                kv = _parse_vdf_kv_pairs(acf.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                continue
            appid = kv.get("appid", "").strip()
            name = kv.get("name", "").strip()
            if not appid or not name or appid in seen_appids or appid in _STEAM_EXCLUDED_APPIDS:
                continue
            if any(kw in name.lower() for kw in _STEAM_EXCLUDED_KEYWORDS):
                continue

            seen_appids.add(appid)
            try:
                size_bytes = int(kv.get("sizeondisk") or 0)
            except ValueError:
                size_bytes = 0
            installdir = kv.get("installdir", "").strip()
            full_install = str(steamapps / "common" / installdir) if installdir else str(steamapps)

            games.append(
                DetectedGame(
                    id=f"steam_{appid}",
                    name=name,
                    platform="Steam",
                    launch_kind="url",
                    launch_target=f"steam://rungameid/{appid}",
                    install_dir=full_install,
                    size_bytes=max(0, size_bytes),
                )
            )

    return games


def scan_epic_games(manifests_dir: Path | None = None) -> List[DetectedGame]:
    """Epic Games Launcher 매니페스트(*.item)를 읽어 설치된 게임을 반환합니다."""
    folder = manifests_dir or Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests")
    if not folder.is_dir():
        return []

    games: List[DetectedGame] = []
    seen_ids: set[str] = set()

    for item_file in folder.glob("*.item"):
        try:
            data = json.loads(item_file.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        if data.get("bIsIncompleteInstall"):
            continue
        name = str(data.get("DisplayName") or "").strip()
        app_name = str(data.get("AppName") or "").strip()
        install_loc = str(data.get("InstallLocation") or "").strip()
        if not name or not app_name or app_name in seen_ids:
            continue
        if install_loc and not Path(install_loc).exists():
            continue

        seen_ids.add(app_name)
        try:
            size_bytes = int(data.get("InstallSize") or 0)
        except (ValueError, TypeError):
            size_bytes = 0

        games.append(
            DetectedGame(
                id=f"epic_{app_name}",
                name=name,
                platform="Epic Games",
                launch_kind="url",
                launch_target=f"com.epicgames.launcher://apps/{app_name}?action=launch&silent=true",
                install_dir=install_loc,
                size_bytes=max(0, size_bytes),
            )
        )

    return games


def scan_riot_games(installs_json: Path | None = None) -> List[DetectedGame]:
    """RiotClientInstalls.json을 읽어 설치된 Riot 게임을 반환합니다."""
    meta_file = installs_json or Path(r"C:\ProgramData\Riot Games\RiotClientInstalls.json")
    if not meta_file.is_file():
        return []

    try:
        data = json.loads(meta_file.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return []

    associated = data.get("associated_client")
    if not isinstance(associated, dict):
        return []

    games: List[DetectedGame] = []
    seen_names: set[str] = set()

    for raw_install_dir, raw_client_exe in associated.items():
        install_path = Path(str(raw_install_dir))
        client_exe = Path(str(raw_client_exe))
        if not install_path.exists() or not client_exe.is_file():
            continue

        # 상위/폴더명에서 게임 식별
        low_path = str(install_path).lower()
        display_name = install_path.name
        product_code = ""
        for key, (friendly, code) in _RIOT_PRODUCT_MAP.items():
            if key in low_path:
                display_name = friendly
                product_code = code
                break

        if display_name.lower() in seen_names:
            continue
        seen_names.add(display_name.lower())

        args = f"--launch-product={product_code} --launch-patchline=live" if product_code else ""
        games.append(
            DetectedGame(
                id=f"riot_{display_name.lower().replace(' ', '_')}",
                name=display_name,
                platform="Riot Games",
                launch_kind="app",
                launch_target=str(client_exe),
                launch_args=args,
                install_dir=str(install_path),
                size_bytes=0,
            )
        )

    return games


def scan_battlenet_games(search_roots: List[Path] | None = None) -> List[DetectedGame]:
    """Battle.net 기본 설치 경로에서 설치된 블리자드 게임을 탐지합니다."""
    roots = search_roots or [
        Path(r"C:\Program Files (x86)"),
        Path(r"C:\Program Files"),
        Path(r"D:\Games"),
    ]
    bnet_launcher = next(
        (
            p
            for p in (
                Path(r"C:\Program Files (x86)\Battle.net\Battle.net Launcher.exe"),
                Path(r"C:\Program Files\Battle.net\Battle.net Launcher.exe"),
            )
            if p.is_file()
        ),
        None,
    )

    games: List[DetectedGame] = []
    seen_names: set[str] = set()

    for root in roots:
        if not root.is_dir():
            continue
        for folder_name, display_name, exe_candidates in _BNET_KNOWN_GAMES:
            if display_name in seen_names:
                continue
            game_dir = root / folder_name
            if not game_dir.is_dir():
                continue

            launch_exe = None
            for rel_exe in exe_candidates:
                candidate = game_dir / rel_exe
                if candidate.is_file():
                    launch_exe = candidate
                    break
            if launch_exe is None:
                launch_exe = bnet_launcher
            if launch_exe is None:
                continue

            seen_names.add(display_name)
            games.append(
                DetectedGame(
                    id=f"bnet_{folder_name.lower().replace(' ', '_')}",
                    name=display_name,
                    platform="Battle.net",
                    launch_kind="app",
                    launch_target=str(launch_exe),
                    install_dir=str(game_dir),
                    size_bytes=0,
                )
            )

    return games


def scan_nexon_games(nexon_root: Path | None = None) -> List[DetectedGame]:
    """Nexon 기본 설치 폴더에서 설치된 넥슨 게임을 탐지합니다."""
    root = nexon_root or Path(r"C:\Nexon")
    if not root.is_dir():
        return []

    games: List[DetectedGame] = []
    for folder_name, display_name, exe_candidates in _NEXON_KNOWN_GAMES:
        game_dir = root / folder_name
        if not game_dir.is_dir():
            continue
        launch_exe = next((game_dir / rel for rel in exe_candidates if (game_dir / rel).is_file()), None)
        if launch_exe is None:
            continue
        games.append(
            DetectedGame(
                id=f"nexon_{folder_name.lower()}",
                name=display_name,
                platform="Nexon",
                launch_kind="app",
                launch_target=str(launch_exe),
                install_dir=str(game_dir),
                size_bytes=0,
            )
        )
    return games


def scan_all_game_platforms(force_refresh: bool = False) -> List[DetectedGame]:
    """지원하는 모든 게임 플랫폼을 스캔해 통합 게임 목록을 반환합니다."""
    global _GAMES_CACHE
    if _GAMES_CACHE is not None and not force_refresh:
        return list(_GAMES_CACHE)

    all_games: List[DetectedGame] = []
    all_games.extend(scan_steam_games())
    all_games.extend(scan_epic_games())
    all_games.extend(scan_riot_games())
    all_games.extend(scan_battlenet_games())
    all_games.extend(scan_nexon_games())

    # 용량이 큰 게임 또는 이름순 정렬 (플랫폼별/이름순으로 깔끔하게)
    all_games.sort(key=lambda g: (g.platform.lower(), g.name.lower()))
    _GAMES_CACHE = all_games
    return list(all_games)
