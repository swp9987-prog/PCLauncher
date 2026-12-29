"""공통 유틸리티 함수."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def format_bytes(num_bytes: int | float) -> str:
    """바이트 크기를 읽기 쉬운 문자열(B, KB, MB, GB, TB)로 변환합니다."""
    size = max(0.0, float(num_bytes))
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units[:-1]:
        if size < 1024.0:
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.2f} {unit}" if unit in ("GB", "TB") else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.2f} {units[-1]}"


def format_uptime(seconds: float) -> str:
    """초 단위 가동 시간을 한국어 문자열로 변환합니다."""
    total_seconds = max(0, int(seconds))
    days, rem = divmod(total_seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days > 0:
        return f"{days}일 {hours:02d}시간 {minutes:02d}분 {secs:02d}초"
    if hours > 0:
        return f"{hours}시간 {minutes:02d}분 {secs:02d}초"
    return f"{minutes}분 {secs:02d}초"


def expand_path(raw_path: str) -> Path:
    """환경 변수(%LOCALAPPDATA% 등)와 ~ 경로를 확장합니다."""
    expanded = os.path.expandvars(os.path.expanduser(raw_path.strip()))
    return Path(expanded)


def get_project_root() -> Path:
    """프로젝트 루트 디렉터리를 반환합니다."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def enable_windows_dpi_awareness() -> None:
    """Windows 고해상도 디스플레이에서 선명한 폰트 렌더링을 활성화합니다."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
