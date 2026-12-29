"""범용 PC 앱 & 게임 통합 카테고리 분류 및 사용자 커스텀 카테고리 관리 모듈."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from pclauncher.app_detector import DetectedApp, get_installed_apps_catalog
from pclauncher.game_scanner import DetectedGame, scan_all_game_platforms
from pclauncher.mode_manager import infer_launch_kind
from pclauncher.utils import get_project_root


DEFAULT_CATEGORIES: List[str] = [
    "게임",
    "개발",
    "브라우저",
    "커뮤니케이션",
    "미디어 · 디자인",
    "문서 · 생산성",
    "유틸리티",
    "기타",
]

CATEGORY_COLORS: Dict[str, str] = {
    "게임": "#7C3AED",
    "개발": "#2563EB",
    "브라우저": "#0891B2",
    "커뮤니케이션": "#10B981",
    "미디어 · 디자인": "#EC4899",
    "문서 · 생산성": "#D97706",
    "유틸리티": "#4B5563",
    "기타": "#374151",
}

_CATEGORY_RULES: List[tuple[str, tuple[str, ...]]] = [
    (
        "커뮤니케이션",
        (
            "discord",
            "kakaotalk",
            "카카오톡",
            "slack",
            "teams",
            "msteams",
            "zoom",
            "telegram",
            "line",
            "skype",
            "webex",
            "messenger",
        ),
    ),
    (
        "게임",
        (
            "steam",
            "riot",
            "battle.net",
            "epic games",
            "nexon",
            "maple",
            "league of legends",
            "valorant",
            "overwatch",
            "hearthstone",
            "diablo",
            "starcraft",
            "ubisoft",
            "ea app",
            "origin",
            "gog galaxy",
            "xbox",
            "geforce",
            "gamelauncher",
            "hd2",
            "lossless scaling",
            "minecraft",
            "solitaire",
            "game bar",
        ),
    ),
    (
        "개발",
        (
            "visual studio",
            "vs code",
            "code.exe",
            "cursor",
            "git",
            "terminal",
            "터미널",
            "wt.exe",
            "python",
            "idle (",
            "pycharm",
            "intellij",
            "webstorm",
            "android studio",
            "docker",
            "postman",
            "insomnia",
            "dbeaver",
            "sublime",
            "notepad++",
            "cmd.exe",
            "powershell",
            "node",
            "anaconda",
            "mysql",
            "pgadmin",
            "unity",
            "unreal",
            "godot",
        ),
    ),
    (
        "브라우저",
        (
            "chrome",
            "msedge",
            "edge",
            "firefox",
            "whale",
            "brave",
            "opera",
            "vivaldi",
            "arc",
        ),
    ),
    (
        "미디어 · 디자인",
        (
            "obs",
            "photoshop",
            "premiere",
            "illustrator",
            "after effects",
            "lightroom",
            "figma",
            "blender",
            "vlc",
            "potplayer",
            "팟플레이어",
            "spotify",
            "itunes",
            "melon",
            "audacity",
            "davinci",
            "mspaint",
            "paint",
            "gimp",
            "krita",
            "snipping",
            "bandicam",
            "capcut",
            "disney",
            "netflix",
            "영화 및 tv",
            "그림판",
            "녹음기",
            "카메라",
            "사진",
        ),
    ),
    (
        "문서 · 생산성",
        (
            "notion",
            "obsidian",
            "onenote",
            "word",
            "excel",
            "powerpoint",
            "outlook",
            "office",
            "acrobat",
            "hancom",
            "한글",
            "hwp",
            "notepad",
            "메모장",
            "calc",
            "계산기",
            "todo",
            "to do",
            "스티커 메모",
            "일정",
            "메일",
            "evernote",
            "trello",
            "alfred",
        ),
    ),
    (
        "유틸리티",
        (
            "bandizip",
            "반디집",
            "7-zip",
            "7z",
            "winrar",
            "alzip",
            "알집",
            "lghub",
            "logitech",
            "razer",
            "corsair",
            "armoury",
            "asus",
            "myasus",
            "aura creator",
            "realtek",
            "제어 센터",
            "settings",
            "날씨",
            "지도",
            "everything",
            "powertoys",
            "cpuz",
            "hwmonitor",
            "hwinfo",
            "afterburner",
            "nvidia",
            "amd",
            "intel",
            "taskmgr",
            "cleanmgr",
            "vpn",
            "anydesk",
            "teamviewer",
            "parsec",
            "filezilla",
            "winscp",
            "putty",
            "rufus",
            "vmware",
            "virtualbox",
        ),
    ),
]


@dataclass(frozen=True)
class LibraryEntry:
    """앱·게임 통합 라이브러리의 단일 항목."""

    key: str  # 고유 식별자 (overrides 저장용)
    name: str
    category: str
    sub_tag: str  # 게임일 때 플랫폼(Steam 등), Store 앱, 일반 앱 프로세스명
    launch_kind: str  # "app" | "url" | "folder"
    launch_target: str
    launch_args: str = ""
    install_dir: str = ""
    size_bytes: int = 0
    is_game: bool = False
    platform: str = ""
    is_store: bool = False
    is_custom: bool = False


def classify_app_category(name: str, target: str = "", process_name: str = "") -> str:
    """앱 이름·실행 경로·프로세스명을 분석해 기본 카테고리를 자동 판별합니다."""
    haystack = f"{name} {process_name} {target}".lower()
    for category, keywords in _CATEGORY_RULES:
        if any(kw in haystack for kw in keywords):
            return category
    return "기타"


def category_color(category: str) -> str:
    """카테고리 배지 색상을 반환합니다 (커스텀 카테고리는 안정적인 해시 색상 부여)."""
    if category in CATEGORY_COLORS:
        return CATEGORY_COLORS[category]
    palette = ("#0D9488", "#6366F1", "#EA580C", "#DB2777", "#0284C7", "#65A30D")
    idx = sum(ord(ch) for ch in category) % len(palette)
    return palette[idx]


class AppCatalogManager:
    """설치된 앱 + Store 앱 + 게임 플랫폼 + 사용자 수동 앱을 통합 관리합니다."""

    def __init__(self, config_path: Path | str | None = None) -> None:
        self.config_path = Path(config_path) if config_path else (get_project_root() / "categories.json")
        self.custom_categories: List[str] = []
        self.overrides: Dict[str, str] = {}
        self.custom_apps: List[dict] = []
        self.load_config()

    def load_config(self) -> None:
        if not self.config_path.exists():
            self.custom_categories = []
            self.overrides = {}
            self.custom_apps = []
            return
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cats = raw.get("custom_categories", [])
                ov = raw.get("overrides", {})
                c_apps = raw.get("custom_apps", [])
                self.custom_categories = [
                    str(c).strip() for c in cats if str(c).strip() and str(c).strip() not in DEFAULT_CATEGORIES
                ]
                self.overrides = {str(k): str(v).strip() for k, v in ov.items() if str(v).strip()}
                self.custom_apps = [
                    dict(a) for a in c_apps if isinstance(a, dict) and str(a.get("target", "")).strip()
                ]
        except Exception:
            self.custom_categories = []
            self.overrides = {}
            self.custom_apps = []

    def save_config(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "custom_categories": self.custom_categories,
            "overrides": self.overrides,
            "custom_apps": self.custom_apps,
        }
        self.config_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def add_custom_app(
        self,
        name: str,
        target: str,
        category: str = "",
        args: str = "",
    ) -> tuple[bool, str, LibraryEntry | None]:
        """포터블 .exe / 바로가기 / URL을 사용자 수동 앱으로 라이브러리에 영구 등록합니다."""
        clean_target = target.strip()
        if not clean_target:
            return False, "실행 파일 경로 또는 URL을 입력해 주세요.", None

        kind = infer_launch_kind(clean_target)
        clean_name = name.strip()
        if not clean_name:
            clean_name = clean_target if kind == "url" else (Path(clean_target).stem or Path(clean_target).name)

        clean_args = args.strip()
        clean_cat = category.strip() or classify_app_category(clean_name, clean_target)
        if clean_cat not in self.get_all_categories():
            self.custom_categories.append(clean_cat)

        # 중복 대상 방지
        if any(
            str(a.get("target", "")).lower() == clean_target.lower()
            and str(a.get("args", "")).lower() == clean_args.lower()
            for a in self.custom_apps
        ):
            return False, "이미 수동으로 등록된 항목입니다.", None

        app_id = f"custom_{uuid.uuid4().hex[:8]}"
        record = {
            "id": app_id,
            "name": clean_name,
            "category": clean_cat,
            "kind": kind,
            "target": clean_target,
            "args": clean_args,
        }
        self.custom_apps.append(record)
        self.save_config()

        entry = self._custom_record_to_entry(record)
        return True, f"'{clean_name}'을(를) [{clean_cat}] 카테고리에 추가했습니다.", entry

    def delete_custom_app(self, entry_key: str) -> bool:
        """사용자가 수동으로 등록한 앱을 라이브러리에서 삭제합니다."""
        if not entry_key.startswith("custom::"):
            return False
        target_id = entry_key.split("custom::", 1)[1]
        before = len(self.custom_apps)
        self.custom_apps = [a for a in self.custom_apps if str(a.get("id")) != target_id]
        if len(self.custom_apps) != before:
            self.overrides.pop(entry_key, None)
            self.save_config()
            return True
        return False

    def _custom_record_to_entry(self, record: dict) -> LibraryEntry:
        app_id = str(record.get("id") or uuid.uuid4().hex[:8])
        key = f"custom::{app_id}"
        name = str(record.get("name") or "").strip() or "사용자 앱"
        target = str(record.get("target") or "").strip()
        args = str(record.get("args") or "").strip()
        kind = str(record.get("kind") or "").strip() or infer_launch_kind(target)
        base_cat = str(record.get("category") or "").strip() or classify_app_category(name, target)
        cat = self.overrides.get(key, base_cat)
        install_dir = str(Path(target).parent) if (kind == "app" and target) else (target if kind == "folder" else "")
        sub_tag = f"직접 추가 · {Path(target).name}" if kind == "app" else f"직접 추가 · {target}"
        return LibraryEntry(
            key=key,
            name=name,
            category=cat,
            sub_tag=sub_tag,
            launch_kind=kind,
            launch_target=target,
            launch_args=args,
            install_dir=install_dir,
            size_bytes=0,
            is_game=(cat == "게임"),
            platform="",
            is_store=False,
            is_custom=True,
        )

    def get_all_categories(self) -> List[str]:
        """기본 카테고리 + 사용자 커스텀 카테고리 목록을 반환합니다."""
        ordered = list(DEFAULT_CATEGORIES)
        # '기타' 바로 앞에 사용자 커스텀 카테고리를 배치해 보기 좋게 정렬
        if self.custom_categories and "기타" in ordered:
            etc_idx = ordered.index("기타")
            for cat in self.custom_categories:
                if cat not in ordered:
                    ordered.insert(etc_idx, cat)
                    etc_idx += 1
        return ordered

    def add_custom_category(self, name: str) -> tuple[bool, str]:
        clean = name.strip()
        if not clean:
            return False, "카테고리 이름을 입력해 주세요."
        if clean == "전체" or clean in self.get_all_categories():
            return False, f"'{clean}' 카테고리가 이미 존재합니다."
        self.custom_categories.append(clean)
        self.save_config()
        return True, f"'{clean}' 카테고리를 추가했습니다."

    def delete_custom_category(self, name: str) -> bool:
        if name not in self.custom_categories:
            return False
        self.custom_categories.remove(name)
        # 삭제된 카테고리에 지정되어 있던 override는 자동 분류로 복원
        self.overrides = {k: v for k, v in self.overrides.items() if v != name}
        self.save_config()
        return True

    def set_entry_category(self, entry_key: str, category: str) -> None:
        clean = category.strip()
        if not clean:
            return
        if clean not in self.get_all_categories():
            self.custom_categories.append(clean)
        self.overrides[entry_key] = clean
        self.save_config()

    def build_entries(
        self,
        force_refresh: bool = False,
        apps: List[DetectedApp] | None = None,
        games: List[DetectedGame] | None = None,
    ) -> List[LibraryEntry]:
        """설치된 게임과 앱을 합쳐 카테고리별로 정리된 통합 라이브러리 항목을 반환합니다."""
        scanned_games = games if games is not None else scan_all_game_platforms(force_refresh=force_refresh)
        scanned_apps = apps if apps is not None else get_installed_apps_catalog(force_refresh=force_refresh)

        entries: List[LibraryEntry] = []
        seen_keys: set[str] = set()
        seen_names: set[str] = set()

        # 1) 사용자 수동 추가 앱 등록 (재스캔 시에도 항상 최우선 유지)
        for rec in self.custom_apps:
            entry = self._custom_record_to_entry(rec)
            seen_keys.add(entry.key)
            seen_names.add(entry.name.lower())
            entries.append(entry)

        # 2) 게임 플랫폼 스캔 결과 등록 (설치 용량, 플랫폼 정보 풍부)
        for g in scanned_games:
            key = f"game::{g.id}"
            if key in seen_keys or g.name.lower() in seen_names:
                continue
            seen_keys.add(key)
            seen_names.add(g.name.lower())
            cat = self.overrides.get(key, "게임")
            entries.append(
                LibraryEntry(
                    key=key,
                    name=g.name,
                    category=cat,
                    sub_tag=g.platform,
                    launch_kind=g.launch_kind,
                    launch_target=g.launch_target,
                    launch_args=g.launch_args,
                    install_dir=g.install_dir,
                    size_bytes=g.size_bytes,
                    is_game=True,
                    platform=g.platform,
                    is_store=False,
                    is_custom=False,
                )
            )

        # 3) 설치된 일반 앱 + Microsoft Store(UWP) 앱 병합
        for app in scanned_apps:
            if app.name.lower() in seen_names:
                continue
            key = f"app::{app.target.lower()}|{app.args.lower()}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            seen_names.add(app.name.lower())

            is_store = app.category == "store" or app.target.lower().startswith("shell:appsfolder\\")
            auto_cat = classify_app_category(app.name, app.target, app.process_name)
            cat = self.overrides.get(key, auto_cat)
            install_dir = "" if is_store else (str(Path(app.target).parent) if app.target else "")
            launch_kind = "url" if is_store else "app"
            sub_tag = "Microsoft Store" if is_store else (app.process_name or Path(app.target).name)
            entries.append(
                LibraryEntry(
                    key=key,
                    name=app.name,
                    category=cat,
                    sub_tag=sub_tag,
                    launch_kind=launch_kind,
                    launch_target=app.target,
                    launch_args=app.args,
                    install_dir=install_dir,
                    size_bytes=0,
                    is_game=(cat == "게임"),
                    platform="",
                    is_store=is_store,
                    is_custom=False,
                )
            )

        cat_order = {c: idx for idx, c in enumerate(self.get_all_categories())}
        entries.sort(key=lambda e: (cat_order.get(e.category, 99), e.name.lower()))
        return entries
