"""SystemMonitor 및 포맷 유틸리티 단위 테스트."""

from __future__ import annotations

import os

from pclauncher.system_monitor import SystemMonitor, is_protected_process
from pclauncher.utils import format_bytes, format_uptime


def test_format_bytes() -> None:
    assert format_bytes(0) == "0 B"
    assert format_bytes(512) == "512 B"
    assert format_bytes(1024) == "1.0 KB"
    assert format_bytes(5 * 1024 * 1024) == "5.0 MB"
    assert format_bytes(2 * 1024**3) == "2.00 GB"


def test_format_uptime() -> None:
    assert format_uptime(65) == "1분 05초"
    assert format_uptime(3661) == "1시간 01분 01초"
    assert format_uptime(90061) == "1일 01시간 01분 01초"


def test_system_monitor_snapshot() -> None:
    monitor = SystemMonitor()
    snap = monitor.get_snapshot(top_n=5)

    assert 0.0 <= snap.cpu_percent <= 100.0
    assert snap.cpu_cores_physical >= 1
    assert snap.cpu_cores_logical >= snap.cpu_cores_physical
    assert snap.ram_total_bytes > 0
    assert snap.ram_available_bytes >= 0
    assert 0.0 <= snap.ram_percent <= 100.0
    assert snap.disk_total_bytes > 0
    assert snap.disk_free_bytes >= 0
    assert snap.uptime_seconds >= 0
    assert len(snap.top_processes) <= 5
    if len(snap.top_processes) >= 2:
        assert snap.top_processes[0].rss_bytes >= snap.top_processes[1].rss_bytes


def test_protected_process_guard() -> None:
    assert is_protected_process("explorer.exe") is True
    assert is_protected_process("svchost.exe") is True
    assert is_protected_process("MsMpEng.exe") is True
    assert is_protected_process("MemCompression") is True
    assert is_protected_process("python.exe", pid=os.getpid()) is True
    assert is_protected_process("unknown_sys.exe", exe_path=r"C:\Windows\System32\unknown_sys.exe") is True
    assert is_protected_process("chrome.exe", exe_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe") is False
    assert is_protected_process("notepad.exe", exe_path=r"C:\Windows\System32\notepad.exe") is False


def test_memory_app_groups_and_safe_termination() -> None:
    groups = SystemMonitor.get_memory_app_groups(min_bytes=1, include_protected=False)
    assert all(not g.is_protected for g in groups)
    if len(groups) >= 2:
        assert groups[0].rss_bytes >= groups[1].rss_bytes

    # 보호 프로세스와 미실행 프로세스는 안전하게 건너뜀
    res = SystemMonitor.terminate_app_groups(["explorer.exe", "definitely_not_running_99999.exe"])
    assert res.terminated_apps == 0
    assert len(res.entries) == 2
    assert all(e.status == "skipped" for e in res.entries)
