"""실시간 PC 자원 상태 모니터링 모듈."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Sequence

import psutil


# 자동 보호되는 Windows 핵심 시스템 / 보안 프로세스 (종료 대상에서 제외)
PROTECTED_PROCESS_NAMES = {
    "system",
    "system idle process",
    "secure system",
    "registry",
    "memory compression",
    "memcompression",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "dwm.exe",
    "explorer.exe",
    "sihost.exe",
    "taskhostw.exe",
    "fontdrvhost.exe",
    "ctfmon.exe",
    "conhost.exe",
    "audiodg.exe",
    "spoolsv.exe",
    "msmpeng.exe",
    "nissrv.exe",
    "mpdefendercoreservice.exe",
    "securityhealthservice.exe",
    "securityhealthsystray.exe",
    "searchindexer.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "runtimebroker.exe",
    "textinputhost.exe",
    "applicationframehost.exe",
    "wmiprvse.exe",
    "dllhost.exe",
    "dashost.exe",
    "wlanext.exe",
    "lsaiso.exe",
    "nvdisplay.container.exe",
    "nvcontainer.exe",
}

_USER_ALLOWED_SYSTEM32 = {
    "notepad.exe",
    "mspaint.exe",
    "calc.exe",
    "snippingtool.exe",
}


@dataclass
class ProcessMemoryInfo:
    """메모리 점유 상위 프로세스 정보."""

    pid: int
    name: str
    rss_bytes: int
    memory_percent: float


@dataclass
class AppMemoryGroup:
    """동일 실행 파일(앱) 기준으로 합산된 메모리 점유 정보."""

    process_name: str
    display_name: str
    process_count: int
    rss_bytes: int
    memory_percent: float
    is_protected: bool = False


@dataclass
class RamCleanupEntry:
    """RAM 정리 중 단일 앱 종료 결과."""

    process_name: str
    status: str  # "ok" | "skipped" | "error"
    terminated_count: int
    message: str


@dataclass
class RamCleanupResult:
    """RAM 정리 전체 결과."""

    available_before_bytes: int
    available_after_bytes: int
    estimated_rss_bytes: int
    entries: List[RamCleanupEntry] = field(default_factory=list)

    @property
    def freed_bytes(self) -> int:
        # OS의 즉각적 여유 메모리 증가분과 실제 종료된 프로세스 RSS 추정치 중 양수 반환
        delta = max(0, self.available_after_bytes - self.available_before_bytes)
        return delta if delta > 0 else self.estimated_rss_bytes

    @property
    def terminated_apps(self) -> int:
        return sum(1 for e in self.entries if e.status == "ok")


def is_protected_process(name: str, exe_path: str = "", pid: int | None = None) -> bool:
    """Windows 핵심 시스템 프로세스나 PCLauncher 본인 여부를 판별합니다."""
    if pid is not None and pid in (0, 4, os.getpid()):
        return True
    name_low = (name or "").strip().lower()
    if not name_low or name_low in PROTECTED_PROCESS_NAMES:
        return True
    if name_low in _USER_ALLOWED_SYSTEM32:
        return False

    if exe_path:
        win_dir = os.environ.get("WINDIR", r"C:\Windows").lower()
        exe_low = exe_path.lower()
        if (
            exe_low.startswith(win_dir + "\\system32\\")
            or exe_low.startswith(win_dir + "\\syswow64\\")
            or exe_low.startswith(win_dir + "\\systemapps\\")
        ):
            return True
    return False


@dataclass
class SystemSnapshot:
    """특정 시점의 시스템 자원 스냅샷."""

    cpu_percent: float
    cpu_cores_physical: int
    cpu_cores_logical: int
    ram_total_bytes: int
    ram_used_bytes: int
    ram_available_bytes: int
    ram_percent: float
    disk_path: str
    disk_total_bytes: int
    disk_used_bytes: int
    disk_free_bytes: int
    disk_percent: float
    uptime_seconds: float
    top_processes: List[ProcessMemoryInfo] = field(default_factory=list)


class SystemMonitor:
    """psutil 기반 실시간 시스템 모니터."""

    def __init__(self, disk_path: str | None = None) -> None:
        if disk_path is None:
            disk_path = "C:\\" if os.name == "nt" else "/"
        self.disk_path = disk_path
        # 첫 번째 cpu_percent 호출을 미리 실행해 이후 논블로킹 호출이 정확한 값을 반환하도록 초기화
        psutil.cpu_percent(interval=None)

    def get_snapshot(self, top_n: int = 5) -> SystemSnapshot:
        """현재 CPU, RAM, 디스크, 가동 시간, 메모리 TOP N 프로세스를 수집합니다."""
        cpu_percent = psutil.cpu_percent(interval=None)
        cpu_physical = psutil.cpu_count(logical=False) or 1
        cpu_logical = psutil.cpu_count(logical=True) or cpu_physical

        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(self.disk_path)
        uptime_seconds = max(0.0, time.time() - psutil.boot_time())

        top_processes = self.get_top_memory_processes(limit=top_n, total_ram=vm.total)

        return SystemSnapshot(
            cpu_percent=cpu_percent,
            cpu_cores_physical=cpu_physical,
            cpu_cores_logical=cpu_logical,
            ram_total_bytes=vm.total,
            ram_used_bytes=vm.used,
            ram_available_bytes=vm.available,
            ram_percent=vm.percent,
            disk_path=self.disk_path,
            disk_total_bytes=disk.total,
            disk_used_bytes=disk.used,
            disk_free_bytes=disk.free,
            disk_percent=disk.percent,
            uptime_seconds=uptime_seconds,
            top_processes=top_processes,
        )

    @staticmethod
    def get_top_memory_processes(
        limit: int = 5,
        total_ram: int | None = None,
    ) -> List[ProcessMemoryInfo]:
        """메모리(RSS) 점유량 기준 상위 프로세스 목록을 반환합니다."""
        if total_ram is None:
            total_ram = psutil.virtual_memory().total

        processes: List[ProcessMemoryInfo] = []
        for proc in psutil.process_iter(attrs=["pid", "name", "memory_info"]):
            try:
                info = proc.info
                pid = info.get("pid")
                name = info.get("name") or "Unknown"
                mem_info = info.get("memory_info")
                if pid in (0, None) or mem_info is None:
                    continue
                rss = int(mem_info.rss)
                if rss <= 0:
                    continue
                mem_pct = (rss / total_ram * 100.0) if total_ram > 0 else 0.0
                processes.append(
                    ProcessMemoryInfo(
                        pid=int(pid),
                        name=str(name),
                        rss_bytes=rss,
                        memory_percent=mem_pct,
                    )
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        processes.sort(key=lambda p: p.rss_bytes, reverse=True)
        return processes[:limit]

    @staticmethod
    def get_running_process_names() -> List[str]:
        """현재 실행 중인 고유 프로세스 이름 목록(정렬)을 반환합니다."""
        names: set[str] = set()
        for proc in psutil.process_iter(attrs=["name"]):
            try:
                name = proc.info.get("name")
                if name and name.lower() not in ("system idle process", "system", "registry"):
                    names.add(str(name))
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return sorted(names, key=str.lower)

    @staticmethod
    def get_memory_app_groups(
        min_bytes: int = 100 * 1024 * 1024,
        include_protected: bool = False,
    ) -> List[AppMemoryGroup]:
        """동일 프로세스(앱)끼리 RAM을 합산해 점유량 내림차순으로 반환합니다."""
        total_ram = psutil.virtual_memory().total
        my_pid = os.getpid()

        # key: process_name.lower() -> [original_name, count, rss_sum, is_protected]
        buckets: Dict[str, List[object]] = {}
        for proc in psutil.process_iter(attrs=["pid", "name", "memory_info", "exe"]):
            try:
                info = proc.info
                pid = info.get("pid")
                name = (info.get("name") or "").strip()
                mem_info = info.get("memory_info")
                exe = (info.get("exe") or "").strip()
                if pid in (0, None) or not name or mem_info is None:
                    continue
                rss = int(mem_info.rss)
                if rss <= 0:
                    continue

                prot = is_protected_process(name, exe, int(pid)) or int(pid) == my_pid
                key = name.lower()
                if key not in buckets:
                    buckets[key] = [name, 1, rss, prot]
                else:
                    buckets[key][1] = int(buckets[key][1]) + 1
                    buckets[key][2] = int(buckets[key][2]) + rss
                    buckets[key][3] = bool(buckets[key][3]) or prot
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        groups: List[AppMemoryGroup] = []
        for orig_name, count, rss_sum, prot in buckets.values():
            name_str = str(orig_name)
            rss_val = int(rss_sum)
            is_prot = bool(prot)
            if is_prot and not include_protected:
                continue
            if rss_val < min_bytes:
                continue
            mem_pct = (rss_val / total_ram * 100.0) if total_ram > 0 else 0.0
            groups.append(
                AppMemoryGroup(
                    process_name=name_str,
                    display_name=Path(name_str).stem or name_str,
                    process_count=int(count),
                    rss_bytes=rss_val,
                    memory_percent=mem_pct,
                    is_protected=is_prot,
                )
            )

        groups.sort(key=lambda g: g.rss_bytes, reverse=True)
        return groups

    @staticmethod
    def terminate_app_groups(
        process_names: Sequence[str],
        wait_timeout: float = 1.5,
    ) -> RamCleanupResult:
        """선택된 사용자 앱 그룹을 안전하게 종료하고 확보된 메모리 리포트를 반환합니다."""
        avail_before = psutil.virtual_memory().available
        my_pid = os.getpid()
        entries: List[RamCleanupEntry] = []
        estimated_rss = 0

        for raw_name in process_names:
            clean = raw_name.strip()
            if not clean:
                continue
            if is_protected_process(clean):
                entries.append(
                    RamCleanupEntry(clean, "skipped", 0, f"{clean}: 보호된 시스템 프로세스 (건너뜀)")
                )
                continue

            target_low = clean.lower()
            matched: List[psutil.Process] = []
            group_rss = 0
            for proc in psutil.process_iter(attrs=["pid", "name", "memory_info", "exe"]):
                try:
                    info = proc.info
                    pid = info.get("pid")
                    pname = (info.get("name") or "").lower()
                    exe = (info.get("exe") or "").strip()
                    if pid == my_pid or pname != target_low:
                        continue
                    if is_protected_process(pname, exe, int(pid)):
                        continue
                    matched.append(proc)
                    if info.get("memory_info") is not None:
                        group_rss += int(info["memory_info"].rss)
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue

            if not matched:
                entries.append(RamCleanupEntry(clean, "skipped", 0, f"{clean}: 이미 종료됨"))
                continue

            terminated = 0
            denied = 0
            for proc in matched:
                try:
                    proc.terminate()
                    terminated += 1
                except psutil.NoSuchProcess:
                    terminated += 1
                except (psutil.AccessDenied, Exception):
                    denied += 1

            _, alive = psutil.wait_procs(matched, timeout=wait_timeout)
            for proc in alive:
                try:
                    proc.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            if terminated > 0:
                estimated_rss += group_rss
                msg = (
                    f"{clean}: 종료 완료 ({terminated}개 프로세스)"
                    if denied == 0
                    else f"{clean}: 일부 종료 ({terminated}개 종료, {denied}개 권한 부족)"
                )
                entries.append(RamCleanupEntry(clean, "ok", terminated, msg))
            else:
                entries.append(RamCleanupEntry(clean, "skipped", 0, f"{clean}: 권한 부족으로 건너뜀"))

        if entries:
            time.sleep(0.25)
        avail_after = psutil.virtual_memory().available
        return RamCleanupResult(
            available_before_bytes=avail_before,
            available_after_bytes=avail_after,
            estimated_rss_bytes=estimated_rss,
            entries=entries,
        )
