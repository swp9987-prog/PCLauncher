"""드라이브 용량 확보 모듈 (드라이브 현황, 휴지통·브라우저/시스템 캐시 정리, 대용량 파일 탐색, 휴지통 안전 삭제)."""

from __future__ import annotations

import ctypes
import os
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Sequence

import psutil

from pclauncher.utils import expand_path


# Windows Shell API 상수
_SHERB_NOCONFIRMATION = 0x00000001
_SHERB_NOPROGRESSUI = 0x00000002
_SHERB_NOSOUND = 0x00000004

_FO_DELETE = 0x0003
_FOF_SILENT = 0x0004
_FOF_NOCONFIRMATION = 0x0010
_FOF_ALLOWUNDO = 0x0040
_FOF_NOERRORUI = 0x0400

# 전체 드라이브/홈 스캔 시 시스템 보호 및 속도를 위해 건너뛸 디렉터리 이름(소문자)
_PROTECTED_DIR_NAMES = {
    "$recycle.bin",
    "system volume information",
    "windows",
    "program files",
    "program files (x86)",
    "programdata",
    "recovery",
    "perflogs",
    "msocache",
    "config.msi",
}


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("i64Size", ctypes.c_int64),
        ("i64NumItems", ctypes.c_int64),
    ]


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", ctypes.c_int),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


@dataclass(frozen=True)
class DriveUsageInfo:
    """로컬 고정 드라이브 용량 정보."""

    device: str
    mountpoint: str
    fstype: str
    total_bytes: int
    used_bytes: int
    free_bytes: int
    percent: float


@dataclass(frozen=True)
class StorageCleanupItem:
    """추가 드라이브 공간 확보 정리 항목 정의."""

    id: str
    name: str
    description: str
    kind: str  # "recycle_bin" | "directory"
    raw_paths: tuple[str, ...] = ()

    @property
    def resolved_paths(self) -> List[Path]:
        return [expand_path(p) for p in self.raw_paths]


@dataclass
class StorageCleanupScan:
    """추가 정리 항목 스캔 결과."""

    item: StorageCleanupItem
    exists: bool
    size_bytes: int
    file_count: int
    error: str | None = None


@dataclass
class StorageCleanupResult:
    """추가 정리 항목 실행 결과."""

    item: StorageCleanupItem
    freed_bytes: int
    deleted_files: int
    skipped_files: int
    note: str = ""
    error: str | None = None


@dataclass(frozen=True)
class LargeFileEntry:
    """대용량 파일 스캔 결과 항목."""

    path: Path
    name: str
    size_bytes: int
    modified_ts: float

    @property
    def parent_dir(self) -> str:
        return str(self.path.parent)


DEFAULT_STORAGE_ITEMS: List[StorageCleanupItem] = [
    StorageCleanupItem(
        id="recycle_bin",
        name="Windows 휴지통",
        description="삭제 후 휴지통에 보관 중인 파일들을 비워 즉시 여유 공간을 확보합니다",
        kind="recycle_bin",
    ),
    StorageCleanupItem(
        id="chrome_cache",
        name="Google Chrome 순수 캐시",
        description="웹 페이지 임시 캐시만 정리 (로그인·북마크·방문 기록은 유지)",
        kind="directory",
        raw_paths=(
            r"%LOCALAPPDATA%\Google\Chrome\User Data\Default\Cache\Cache_Data",
            r"%LOCALAPPDATA%\Google\Chrome\User Data\Default\Code Cache",
        ),
    ),
    StorageCleanupItem(
        id="edge_cache",
        name="Microsoft Edge 순수 캐시",
        description="웹 페이지 임시 캐시만 정리 (로그인·북마크·방문 기록은 유지)",
        kind="directory",
        raw_paths=(
            r"%LOCALAPPDATA%\Microsoft\Edge\User Data\Default\Cache\Cache_Data",
            r"%LOCALAPPDATA%\Microsoft\Edge\User Data\Default\Code Cache",
        ),
    ),
    StorageCleanupItem(
        id="crash_dumps",
        name="앱 크래시 덤프 & 오류 보고서",
        description="프로그램 비정상 종료 시 남은 대용량 덤프(.dmp) 및 오류 보고 파일",
        kind="directory",
        raw_paths=(
            r"%LOCALAPPDATA%\CrashDumps",
            r"C:\ProgramData\Microsoft\Windows\WER\ReportArchive",
        ),
    ),
    StorageCleanupItem(
        id="pip_cache",
        name="Python pip 패키지 캐시",
        description="과거 패키지 설치 시 다운로드된 wheel/압축 파일 캐시 (재설치 시 자동 다운로드)",
        kind="directory",
        raw_paths=(r"%LOCALAPPDATA%\pip\cache",),
    ),
    StorageCleanupItem(
        id="windows_temp",
        name="Windows 공용 임시 폴더",
        description="C:\\Windows\\Temp 내 불필요한 임시 파일 (권한 필요·사용 중 파일은 자동 보호)",
        kind="directory",
        raw_paths=(r"C:\Windows\Temp",),
    ),
]


def get_fixed_drives() -> List[DriveUsageInfo]:
    """시스템에 연결된 로컬 드라이브들의 용량 정보를 반환합니다."""
    drives: List[DriveUsageInfo] = []
    seen: set[str] = set()
    for part in psutil.disk_partitions(all=False):
        if not part.mountpoint or part.mountpoint in seen:
            continue
        if os.name == "nt" and "cdrom" in (part.opts or "").lower():
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        seen.add(part.mountpoint)
        drives.append(
            DriveUsageInfo(
                device=part.device,
                mountpoint=part.mountpoint,
                fstype=part.fstype or "",
                total_bytes=usage.total,
                used_bytes=usage.used,
                free_bytes=usage.free,
                percent=usage.percent,
            )
        )
    return drives


def query_recycle_bin(root_path: str | None = None) -> tuple[int, int]:
    """Windows 휴지통의 현재 용량(바이트)과 항목 수를 조회합니다."""
    if os.name != "nt":
        return 0, 0
    try:
        info = _SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(_SHQUERYRBINFO)
        hr = ctypes.windll.shell32.SHQueryRecycleBinW(root_path, ctypes.byref(info))
        if hr == 0:
            return max(0, int(info.i64Size)), max(0, int(info.i64NumItems))
    except Exception:
        pass
    return 0, 0


def empty_recycle_bin(root_path: str | None = None) -> tuple[bool, int, int, str]:
    """Windows 휴지통을 안전하게 비우고 (성공 여부, 확보 바이트, 삭제 항목 수, 메시지)를 반환합니다."""
    size_before, items_before = query_recycle_bin(root_path)
    if size_before == 0 and items_before == 0:
        return True, 0, 0, "휴지통이 이미 비어 있습니다."
    if os.name != "nt":
        return False, 0, 0, "Windows 환경에서만 지원됩니다."

    try:
        flags = _SHERB_NOCONFIRMATION | _SHERB_NOPROGRESSUI | _SHERB_NOSOUND
        hr = ctypes.windll.shell32.SHEmptyRecycleBinW(None, root_path, flags)
        # S_OK (0) 또는 이미 비어있는 상태(0x8000FFFF / 1)
        if hr == 0:
            size_after, items_after = query_recycle_bin(root_path)
            freed = max(0, size_before - size_after)
            deleted = max(0, items_before - items_after)
            return True, freed, deleted, "휴지통 비우기 완료"
        return False, 0, 0, f"휴지통 비우기 실패 (코드: {hr})"
    except Exception as exc:
        return False, 0, 0, f"휴지통 비우기 오류: {exc}"


def move_to_recycle_bin(file_path: Path | str) -> tuple[bool, str]:
    """지정된 파일을 영구 삭제하지 않고 Windows 휴지통으로 안전하게 이동합니다."""
    target = Path(file_path).resolve()
    if not target.exists():
        return False, "파일이 이미 존재하지 않습니다."
    if os.name != "nt":
        return False, "Windows 환경에서만 휴지통 이동을 지원합니다."

    try:
        op = _SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = _FO_DELETE
        # SHFileOperationW pFrom은 double-null 종료 문자열이어야 함
        op.pFrom = f"{target}\0\0"
        op.pTo = None
        op.fFlags = _FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT | _FOF_NOERRORUI
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if res == 0 and not op.fAnyOperationsAborted:
            return True, "휴지통으로 이동 완료 (휴지통에서 복구 가능)"
        return False, f"휴지통 이동 실패 (코드: {res})"
    except Exception as exc:
        return False, f"휴지통 이동 오류: {exc}"


def reveal_in_explorer(file_path: Path | str) -> bool:
    """Windows 탐색기에서 해당 파일의 위치를 열어 선택 표시합니다."""
    target = Path(file_path)
    if not target.exists():
        return False
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer", f"/select,{target}"])
            return True
    except Exception:
        pass
    return False


def open_windows_disk_cleanup(drive_letter: str = "C") -> bool:
    """Windows 내장 디스크 정리 도구(cleanmgr.exe)를 실행합니다."""
    if os.name != "nt":
        return False
    try:
        letter = drive_letter.strip().rstrip(":\\")[:1] or "C"
        subprocess.Popen(["cleanmgr.exe", "/d", letter])
        return True
    except Exception:
        return False


def open_windows_storage_settings() -> bool:
    """Windows 저장소 설정(저장소 센스) 화면을 엽니다."""
    if os.name != "nt":
        return False
    try:
        os.startfile("ms-settings:storagesense")  # type: ignore[attr-defined]
        return True
    except Exception:
        return False


class StorageOptimizer:
    """추가 드라이브 공간 정리 및 대용량 파일 탐색기."""

    def __init__(self, items: Sequence[StorageCleanupItem] | None = None) -> None:
        self.items: List[StorageCleanupItem] = (
            list(items) if items is not None else list(DEFAULT_STORAGE_ITEMS)
        )

    def scan_item(self, item: StorageCleanupItem) -> StorageCleanupScan:
        """단일 정리 항목의 현재 누적 용량과 파일 수를 스캔합니다."""
        if item.kind == "recycle_bin":
            size_bytes, count = query_recycle_bin()
            return StorageCleanupScan(
                item=item,
                exists=True,
                size_bytes=size_bytes,
                file_count=count,
            )

        any_exists = False
        total_bytes = 0
        file_count = 0
        for root in item.resolved_paths:
            if not root.exists():
                continue
            any_exists = True
            for dirpath, _, filenames in os.walk(root, onerror=lambda _e: None):
                for fname in filenames:
                    fpath = os.path.join(dirpath, fname)
                    try:
                        if os.path.islink(fpath):
                            continue
                        total_bytes += os.path.getsize(fpath)
                        file_count += 1
                    except OSError:
                        continue

        return StorageCleanupScan(
            item=item,
            exists=any_exists,
            size_bytes=total_bytes,
            file_count=file_count,
        )

    def scan_all_items(
        self,
        on_progress: Callable[[StorageCleanupScan], None] | None = None,
    ) -> List[StorageCleanupScan]:
        """모든 추가 정리 항목을 스캔합니다."""
        results: List[StorageCleanupScan] = []
        for item in self.items:
            res = self.scan_item(item)
            results.append(res)
            if on_progress:
                on_progress(res)
        return results

    def clean_item(self, item: StorageCleanupItem) -> StorageCleanupResult:
        """단일 정리 항목을 안전하게 정리합니다."""
        if item.kind == "recycle_bin":
            ok, freed, deleted, msg = empty_recycle_bin()
            return StorageCleanupResult(
                item=item,
                freed_bytes=freed,
                deleted_files=deleted,
                skipped_files=0,
                note=msg,
                error=None if ok else msg,
            )

        freed_bytes = 0
        deleted_files = 0
        skipped_files = 0

        for root in item.resolved_paths:
            if not root.exists():
                continue
            for dirpath, dirnames, filenames in os.walk(root, topdown=False, onerror=lambda _e: None):
                for fname in filenames:
                    fpath = os.path.join(dirpath, fname)
                    try:
                        if os.path.islink(fpath):
                            os.unlink(fpath)
                            deleted_files += 1
                            continue
                        try:
                            size = os.path.getsize(fpath)
                        except OSError:
                            size = 0
                        os.remove(fpath)
                        freed_bytes += size
                        deleted_files += 1
                    except (PermissionError, OSError):
                        skipped_files += 1

                for dname in dirnames:
                    subdir = os.path.join(dirpath, dname)
                    try:
                        if os.path.islink(subdir):
                            os.unlink(subdir)
                        else:
                            os.rmdir(subdir)
                    except (PermissionError, OSError):
                        pass

        return StorageCleanupResult(
            item=item,
            freed_bytes=freed_bytes,
            deleted_files=deleted_files,
            skipped_files=skipped_files,
        )

    def clean_selected(
        self,
        item_ids: Sequence[str],
        on_progress: Callable[[StorageCleanupResult], None] | None = None,
    ) -> List[StorageCleanupResult]:
        """선택한 ID의 항목들만 안전하게 정리합니다."""
        selected = set(item_ids)
        results: List[StorageCleanupResult] = []
        for item in self.items:
            if item.id not in selected:
                continue
            res = self.clean_item(item)
            results.append(res)
            if on_progress:
                on_progress(res)
        return results

    @staticmethod
    def find_large_files(
        roots: Sequence[Path | str],
        min_size_bytes: int = 100 * 1024 * 1024,
        limit: int = 30,
        skip_protected_dirs: bool = True,
        cancel_event: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> List[LargeFileEntry]:
        """지정한 경로들에서 min_size_bytes 이상인 대용량 파일 TOP N을 빠르게 스캔합니다."""
        found: List[LargeFileEntry] = []
        scanned_files = 0
        stack: List[Path] = []
        for r in roots:
            p = expand_path(str(r))
            if p.exists() and p.is_dir():
                stack.append(p)

        while stack:
            if cancel_event and cancel_event.is_set():
                break
            current_dir = stack.pop()
            try:
                with os.scandir(current_dir) as it:
                    for entry in it:
                        if cancel_event and cancel_event.is_set():
                            break
                        try:
                            if entry.is_symlink():
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                if skip_protected_dirs and entry.name.lower() in _PROTECTED_DIR_NAMES:
                                    continue
                                stack.append(Path(entry.path))
                            elif entry.is_file(follow_symlinks=False):
                                scanned_files += 1
                                st = entry.stat(follow_symlinks=False)
                                if st.st_size >= min_size_bytes:
                                    found.append(
                                        LargeFileEntry(
                                            path=Path(entry.path),
                                            name=entry.name,
                                            size_bytes=int(st.st_size),
                                            modified_ts=float(st.st_mtime),
                                        )
                                    )
                                if on_progress and scanned_files % 400 == 0:
                                    on_progress(scanned_files, len(found))
                        except (PermissionError, OSError):
                            continue
            except (PermissionError, OSError):
                continue

        if on_progress:
            on_progress(scanned_files, len(found))

        found.sort(key=lambda f: f.size_bytes, reverse=True)
        return found[:limit]


def get_default_scan_presets() -> List[tuple[str, List[Path]]]:
    """대용량 파일 탐색을 위한 안전한 기본 탐색 범위 프리셋을 반환합니다."""
    home = Path.home()
    user_media = [
        p
        for p in (
            home / "Downloads",
            home / "Desktop",
            home / "Documents",
            home / "Videos",
            home / "Pictures",
        )
        if p.exists()
    ]
    presets: List[tuple[str, List[Path]]] = []
    if (home / "Downloads").exists():
        presets.append(("다운로드 폴더", [home / "Downloads"]))
    if user_media:
        presets.append(("사용자 주요 폴더 (다운로드·문서·동영상 등)", user_media))
    presets.append(("사용자 전체 폴더 (Home)", [home]))
    if os.name == "nt" and Path("C:\\").exists():
        presets.append(("C: 드라이브 (시스템 폴더 제외)", [Path("C:\\")]))
    return presets
