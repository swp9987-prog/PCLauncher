"""원클릭 모드 관리(CRUD, JSON 영구 저장) 및 안전한 모드 전환 실행 모듈."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import uuid
import webbrowser
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, List

import psutil

from pclauncher.app_detector import build_default_modes_data
from pclauncher.utils import expand_path, get_project_root


@dataclass
class LaunchItem:
    """모드 전환 시 실행할 항목 (프로그램 .exe, URL, 폴더)."""

    name: str
    target: str
    kind: str = "app"  # "app" | "url" | "folder"
    args: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "LaunchItem":
        target = str(data.get("target", "")).strip()
        kind = str(data.get("kind", "")).strip().lower()
        if kind not in ("app", "url", "folder"):
            kind = infer_launch_kind(target)
        name = str(data.get("name", "")).strip() or target
        args = str(data.get("args", "")).strip()
        return cls(name=name, target=target, kind=kind, args=args)


@dataclass
class ModeConfig:
    """하나의 PC 운영 모드 설정."""

    id: str
    name: str
    description: str = ""
    accent_color: str = "#2563EB"
    launch_items: List[LaunchItem] = field(default_factory=list)
    terminate_processes: List[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "ModeConfig":
        raw_items = data.get("launch_items", [])
        items = [LaunchItem.from_dict(item) for item in raw_items if isinstance(item, dict)]
        raw_procs = data.get("terminate_processes", [])
        procs = [str(p).strip() for p in raw_procs if str(p).strip()]
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:8]),
            name=str(data.get("name", "새 모드")).strip() or "새 모드",
            description=str(data.get("description", "")).strip(),
            accent_color=str(data.get("accent_color", "#2563EB")).strip() or "#2563EB",
            launch_items=items,
            terminate_processes=procs,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "accent_color": self.accent_color,
            "launch_items": [asdict(item) for item in self.launch_items],
            "terminate_processes": list(self.terminate_processes),
        }


@dataclass
class ActionLogEntry:
    """모드 전환 중 수행된 개별 작업의 결과."""

    action: str  # "terminate" | "launch"
    target: str
    status: str  # "ok" | "skipped" | "error"
    message: str


@dataclass
class ModeSwitchResult:
    """모드 전환 전체 결과."""

    mode_id: str
    mode_name: str
    entries: List[ActionLogEntry] = field(default_factory=list)

    @property
    def ok_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "ok")

    @property
    def skipped_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "skipped")

    @property
    def error_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "error")


def infer_launch_kind(target: str) -> str:
    """대상 문자열로부터 실행 유형(url / folder / app)을 추론합니다."""
    lowered = target.strip().lower()
    if lowered.startswith(
        (
            "http://",
            "https://",
            "steam://",
            "com.epicgames.launcher://",
            "ms-settings:",
            "shell:appsfolder\\",
        )
    ):
        return "url"
    expanded = expand_path(target)
    if expanded.is_dir():
        return "folder"
    return "app"


class ModeManager:
    """modes.json 기반 모드 설정 관리 및 실행기."""

    def __init__(self, config_path: Path | str | None = None) -> None:
        self.config_path = Path(config_path) if config_path else (get_project_root() / "modes.json")
        self.modes: List[ModeConfig] = []
        self.load()

    def load(self) -> List[ModeConfig]:
        """modes.json을 불러오고, 파일이 없으면 PC 자동 탐지 프리셋으로 초기화합니다."""
        if not self.config_path.exists():
            self.modes = [ModeConfig.from_dict(d) for d in build_default_modes_data()]
            self.save()
            return self.modes

        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            modes_list = raw.get("modes", raw) if isinstance(raw, dict) else raw
            if not isinstance(modes_list, list):
                raise ValueError("modes.json 형식이 올바르지 않습니다.")
            self.modes = [ModeConfig.from_dict(item) for item in modes_list if isinstance(item, dict)]
        except Exception:
            # 손상된 파일일 경우 안전하게 기본 프리셋으로 복구
            self.modes = [ModeConfig.from_dict(d) for d in build_default_modes_data()]
            self.save()
        return self.modes

    def save(self) -> None:
        """현재 모드 목록을 modes.json에 저장합니다."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "modes": [mode.to_dict() for mode in self.modes]}
        self.config_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def reset_to_defaults(self) -> List[ModeConfig]:
        """설치된 앱을 다시 탐지해 기본 프리셋으로 초기화합니다."""
        self.modes = [ModeConfig.from_dict(d) for d in build_default_modes_data()]
        self.save()
        return self.modes

    def get_mode(self, mode_id: str) -> ModeConfig | None:
        return next((m for m in self.modes if m.id == mode_id), None)

    def add_mode(self, mode: ModeConfig) -> ModeConfig:
        if not mode.id:
            mode.id = f"mode_{uuid.uuid4().hex[:8]}"
        while any(m.id == mode.id for m in self.modes):
            mode.id = f"mode_{uuid.uuid4().hex[:8]}"
        self.modes.append(mode)
        self.save()
        return mode

    def update_mode(self, updated: ModeConfig) -> bool:
        for idx, existing in enumerate(self.modes):
            if existing.id == updated.id:
                self.modes[idx] = updated
                self.save()
                return True
        return False

    def delete_mode(self, mode_id: str) -> bool:
        before = len(self.modes)
        self.modes = [m for m in self.modes if m.id != mode_id]
        if len(self.modes) != before:
            self.save()
            return True
        return False

    def apply_mode(
        self,
        mode_id: str,
        on_entry: Callable[[ActionLogEntry], None] | None = None,
    ) -> ModeSwitchResult:
        """지정한 모드로 전환합니다 (종료 대상 정리 -> 실행 대상 시작)."""
        mode = self.get_mode(mode_id)
        if mode is None:
            entry = ActionLogEntry(
                action="launch",
                target=mode_id,
                status="error",
                message="선택한 모드를 찾을 수 없습니다.",
            )
            if on_entry:
                on_entry(entry)
            return ModeSwitchResult(mode_id=mode_id, mode_name="알 수 없음", entries=[entry])

        result = ModeSwitchResult(mode_id=mode.id, mode_name=mode.name)

        # 1) 종료할 프로세스 정리
        for proc_name in mode.terminate_processes:
            entry = self.terminate_process_by_name(proc_name)
            result.entries.append(entry)
            if on_entry:
                on_entry(entry)

        # 2) 실행할 앱 / URL / 폴더 실행
        for item in mode.launch_items:
            entry = self.launch_item(item)
            result.entries.append(entry)
            if on_entry:
                on_entry(entry)

        return result

    @staticmethod
    def terminate_process_by_name(process_name: str, wait_timeout: float = 1.5) -> ActionLogEntry:
        """프로세스 이름으로 실행 중인 앱을 안전하게 종료합니다."""
        clean_name = process_name.strip()
        if not clean_name:
            return ActionLogEntry("terminate", process_name, "skipped", "빈 프로세스 이름 (건너뜀)")

        target_lower = clean_name.lower()
        target_with_exe = target_lower if target_lower.endswith(".exe") else f"{target_lower}.exe"
        current_pid = os.getpid()

        matched: List[psutil.Process] = []
        for proc in psutil.process_iter(attrs=["pid", "name"]):
            try:
                pid = proc.info.get("pid")
                name = (proc.info.get("name") or "").lower()
                if pid == current_pid:
                    continue
                if name in (target_lower, target_with_exe):
                    matched.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        if not matched:
            return ActionLogEntry(
                action="terminate",
                target=clean_name,
                status="skipped",
                message=f"{clean_name}: 실행 중이 아님 (건너뜀)",
            )

        terminated = 0
        access_denied = 0
        for proc in matched:
            try:
                proc.terminate()
                terminated += 1
            except psutil.NoSuchProcess:
                terminated += 1
            except psutil.AccessDenied:
                access_denied += 1
            except Exception:
                access_denied += 1

        if matched:
            _, alive = psutil.wait_procs(matched, timeout=wait_timeout)
            for proc in alive:
                try:
                    proc.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

        if terminated > 0 and access_denied == 0:
            return ActionLogEntry(
                action="terminate",
                target=clean_name,
                status="ok",
                message=f"{clean_name}: 종료 완료 ({terminated}개 프로세스)",
            )
        if terminated > 0 and access_denied > 0:
            return ActionLogEntry(
                action="terminate",
                target=clean_name,
                status="ok",
                message=f"{clean_name}: 일부 종료 ({terminated}개 종료, {access_denied}개 권한 부족)",
            )
        return ActionLogEntry(
            action="terminate",
            target=clean_name,
            status="skipped",
            message=f"{clean_name}: 관리자 권한 필요로 종료 건너뜀",
        )

    @staticmethod
    def launch_item(item: LaunchItem) -> ActionLogEntry:
        """개별 실행 항목(앱/URL/폴더)을 안전하게 실행합니다."""
        kind = item.kind if item.kind in ("app", "url", "folder") else infer_launch_kind(item.target)

        if not item.target.strip():
            return ActionLogEntry("launch", item.name, "skipped", f"{item.name}: 대상 경로가 비어 있음")

        try:
            target_low = item.target.strip().lower()
            if target_low.startswith("shell:appsfolder\\"):
                if os.name == "nt":
                    subprocess.Popen(["explorer.exe", item.target.strip()])
                return ActionLogEntry(
                    action="launch",
                    target=item.name,
                    status="ok",
                    message=f"{item.name}: Microsoft Store 앱 실행 완료",
                )

            if kind == "url":
                if not target_low.startswith(("http://", "https://")) and hasattr(os, "startfile"):
                    os.startfile(item.target)  # type: ignore[attr-defined]
                else:
                    opened = webbrowser.open(item.target)
                    if not opened and hasattr(os, "startfile"):
                        os.startfile(item.target)  # type: ignore[attr-defined]
                return ActionLogEntry(
                    action="launch",
                    target=item.name,
                    status="ok",
                    message=f"{item.name}: 실행 완료 ({item.target})",
                )

            resolved = expand_path(item.target)

            if kind == "folder":
                if not resolved.exists():
                    return ActionLogEntry(
                        action="launch",
                        target=item.name,
                        status="skipped",
                        message=f"{item.name}: 폴더를 찾을 수 없음 ({resolved})",
                    )
                if hasattr(os, "startfile"):
                    os.startfile(str(resolved))  # type: ignore[attr-defined]
                else:
                    subprocess.Popen(["xdg-open", str(resolved)])
                return ActionLogEntry(
                    action="launch",
                    target=item.name,
                    status="ok",
                    message=f"{item.name}: 폴더 열기 완료",
                )

            # kind == "app"
            if not resolved.exists():
                return ActionLogEntry(
                    action="launch",
                    target=item.name,
                    status="skipped",
                    message=f"{item.name}: 실행 파일을 찾을 수 없음 ({resolved})",
                )

            if resolved.suffix.lower() == ".lnk" and hasattr(os, "startfile"):
                os.startfile(str(resolved))  # type: ignore[attr-defined]
                return ActionLogEntry(
                    action="launch",
                    target=item.name,
                    status="ok",
                    message=f"{item.name}: 바로가기 실행 완료",
                )

            cmd = [str(resolved)]
            if item.args.strip():
                cmd.extend(shlex.split(item.args, posix=False))

            creationflags = 0
            if os.name == "nt":
                creationflags = (
                    getattr(subprocess, "DETACHED_PROCESS", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                )

            subprocess.Popen(
                cmd,
                cwd=str(resolved.parent) if resolved.parent.exists() else None,
                creationflags=creationflags,
                close_fds=True,
            )
            return ActionLogEntry(
                action="launch",
                target=item.name,
                status="ok",
                message=f"{item.name}: 실행 완료",
            )
        except Exception as exc:
            return ActionLogEntry(
                action="launch",
                target=item.name,
                status="error",
                message=f"{item.name}: 실행 실패 ({exc})",
            )
