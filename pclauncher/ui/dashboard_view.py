"""실시간 PC 상태 대시보드 뷰."""

from __future__ import annotations

import platform
import threading
import tkinter as tk
from datetime import datetime
from typing import Callable, List

import customtkinter as ctk

from pclauncher.system_monitor import SystemMonitor, SystemSnapshot
from pclauncher.ui import theme
from pclauncher.ui.ram_cleaner_dialog import RamCleanerDialog
from pclauncher.utils import format_bytes, format_uptime


class DashboardView(ctk.CTkFrame):
    """CPU, RAM, C: 디스크, 가동 시간 및 메모리 TOP 5 프로세스를 표시합니다."""

    REFRESH_INTERVAL_MS = 2500
    BACKGROUND_INTERVAL_MS = 4000

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        monitor: SystemMonitor,
        on_snapshot: Callable[[SystemSnapshot], None] | None = None,
        on_open_storage: Callable[[], None] | None = None,
        on_light_stats: Callable[[float, float], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color=theme.BG_WINDOW, corner_radius=0)
        self.monitor = monitor
        self.on_snapshot = on_snapshot
        self.on_open_storage = on_open_storage
        self.on_light_stats = on_light_stats
        self._auto_refresh = ctk.BooleanVar(value=True)
        self._refresh_job: str | None = None
        self._is_fetching = False
        self._is_active = True
        self._destroyed = False

        # 불필요한 CTkCanvas 리드로우 방지를 위한 이전 상태 캐시
        self._last_cpu_color = ""
        self._last_ram_color = ""
        self._last_disk_color = ""
        self._last_cpu_sub = ""
        self._last_disk_sub = ""
        self._last_procs_state: List[tuple[str, str, str, str]] = [("", "", "", "")] * 5

        self._build_ui()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # 헤더 (군더더기 부제 제거, 간결한 유틸리티 스타일)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="시스템 상태",
            font=theme.font(18, bold=True),
            text_color=theme.TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        controls = ctk.CTkFrame(header, fg_color="transparent")
        controls.grid(row=0, column=1, sticky="e")

        self.auto_switch = ctk.CTkSwitch(
            controls,
            text="자동 갱신",
            variable=self._auto_refresh,
            command=self._on_toggle_auto_refresh,
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
            progress_color=theme.ACCENT,
            fg_color=theme.BG_SURFACE,
            switch_width=36,
            switch_height=18,
        )
        self.auto_switch.pack(side="left", padx=(0, 10))

        self.refresh_btn = ctk.CTkButton(
            controls,
            text="새로고침",
            width=76,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self.refresh_now,
        )
        self.refresh_btn.pack(side="left")

        # 2x2 자원 상태 카드 영역 (단정한 여백과 6px 라운드)
        cards_grid = ctk.CTkFrame(self, fg_color="transparent")
        cards_grid.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        cards_grid.grid_columnconfigure((0, 1), weight=1, uniform="metric")

        # CPU 카드
        self.cpu_value, self.cpu_sub, self.cpu_bar, self.cpu_badge = self._create_metric_card(
            cards_grid, row=0, col=0, title="CPU", padx=(0, 6), pady=(0, 6)
        )
        # RAM 카드
        self.ram_value, self.ram_sub, self.ram_bar, self.ram_badge = self._create_metric_card(
            cards_grid,
            row=0,
            col=1,
            title="메모리 (RAM)",
            padx=(6, 0),
            pady=(0, 6),
            action_text="정리",
            action_command=self._open_ram_cleaner,
        )
        # C: 드라이브 카드
        self.disk_value, self.disk_sub, self.disk_bar, self.disk_badge = self._create_metric_card(
            cards_grid,
            row=1,
            col=0,
            title="C: 드라이브",
            padx=(0, 6),
            pady=(6, 0),
            action_text="정리" if self.on_open_storage else None,
            action_command=self.on_open_storage,
        )
        # 가동 시간 카드
        self._create_uptime_card(cards_grid, row=1, col=1, padx=(6, 0), pady=(6, 0))

        # 메모리 점유 상위 TOP 5 프로세스 영역
        proc_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        proc_card.grid(row=2, column=0, sticky="nsew")
        proc_card.grid_columnconfigure(0, weight=1)
        proc_card.grid_rowconfigure(2, weight=1)

        proc_header = ctk.CTkFrame(proc_card, fg_color="transparent")
        proc_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        proc_header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            proc_header,
            text="메모리 상위 프로세스 TOP 5",
            font=theme.font(13, bold=True),
            text_color=theme.TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        self.last_updated_label = ctk.CTkLabel(
            proc_header,
            text="",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
        )
        self.last_updated_label.grid(row=0, column=1, sticky="e")

        # 테이블 컬럼 헤더 (심플한 하단 1px 구분선 스타일)
        col_header = ctk.CTkFrame(proc_card, fg_color=theme.BG_SURFACE, corner_radius=theme.RADIUS_CTRL, height=28)
        col_header.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 4))
        col_header.grid_propagate(False)
        col_header.grid_columnconfigure(0, weight=0, minsize=48)
        col_header.grid_columnconfigure(1, weight=3)
        col_header.grid_columnconfigure(2, weight=1, minsize=80)
        col_header.grid_columnconfigure(3, weight=1, minsize=110)
        col_header.grid_columnconfigure(4, weight=1, minsize=86)

        headers = [("#", "w"), ("프로세스", "w"), ("PID", "e"), ("메모리", "e"), ("점유율", "e")]
        for idx, (text, anchor) in enumerate(headers):
            ctk.CTkLabel(
                col_header,
                text=text,
                font=theme.font(11, bold=True),
                text_color=theme.TEXT_SECONDARY,
                anchor=anchor,
            ).grid(row=0, column=idx, sticky="ew", padx=10, pady=4)

        # 프로세스 행 컨테이너 (경량 네이티브 tk 위젯)
        rows_container = tk.Frame(proc_card, bg=theme.BG_CARD, bd=0, highlightthickness=0)
        rows_container.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 12))
        rows_container.grid_columnconfigure(0, weight=1)

        self._proc_rows: List[tuple[tk.Label, tk.Label, tk.Label, tk.Label, tk.Label]] = []
        for idx in range(5):
            row_bg = theme.BG_CARD if idx % 2 == 0 else theme.BG_ROW_ALT
            row_frame = tk.Frame(rows_container, bg=row_bg, height=34, bd=0, highlightthickness=0)
            row_frame.grid(row=idx, column=0, sticky="ew", pady=1)
            row_frame.grid_propagate(False)
            row_frame.grid_columnconfigure(0, weight=0, minsize=48)
            row_frame.grid_columnconfigure(1, weight=3)
            row_frame.grid_columnconfigure(2, weight=1, minsize=80)
            row_frame.grid_columnconfigure(3, weight=1, minsize=110)
            row_frame.grid_columnconfigure(4, weight=1, minsize=86)

            rank_lbl = tk.Label(
                row_frame, text=f"{idx + 1}", font=theme.tk_font(9), bg=row_bg, fg=theme.TEXT_MUTED, anchor="w"
            )
            name_lbl = tk.Label(
                row_frame, text="-", font=theme.tk_font(9, bold=(idx == 0)), bg=row_bg, fg=theme.TEXT_PRIMARY, anchor="w"
            )
            pid_lbl = tk.Label(
                row_frame, text="-", font=theme.tk_font(9), bg=row_bg, fg=theme.TEXT_MUTED, anchor="e"
            )
            mem_lbl = tk.Label(
                row_frame, text="-", font=theme.tk_font(9, bold=True), bg=row_bg, fg=theme.TEXT_PRIMARY, anchor="e"
            )
            pct_lbl = tk.Label(
                row_frame, text="-", font=theme.tk_font(9), bg=row_bg, fg=theme.TEXT_SECONDARY, anchor="e"
            )

            for col_idx, lbl in enumerate((rank_lbl, name_lbl, pid_lbl, mem_lbl, pct_lbl)):
                lbl.grid(row=0, column=col_idx, sticky="ew", padx=10, pady=5)

            self._proc_rows.append((rank_lbl, name_lbl, pid_lbl, mem_lbl, pct_lbl))

    def _create_metric_card(
        self,
        parent: ctk.CTkFrame,
        row: int,
        col: int,
        title: str,
        padx: tuple[int, int],
        pady: tuple[int, int],
        action_text: str | None = None,
        action_command: Callable[[], None] | None = None,
    ) -> tuple[ctk.CTkLabel, ctk.CTkLabel, ctk.CTkProgressBar, ctk.CTkLabel]:
        card = ctk.CTkFrame(
            parent,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        card.grid(row=row, column=col, sticky="nsew", padx=padx, pady=pady)
        card.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(11, 2))
        top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top, text=title, font=theme.font(12, bold=True), text_color=theme.TEXT_SECONDARY
        ).grid(row=0, column=0, sticky="w")

        right_top = ctk.CTkFrame(top, fg_color="transparent")
        right_top.grid(row=0, column=1, sticky="e")

        if action_text and action_command:
            ctk.CTkButton(
                right_top,
                text=action_text,
                width=46,
                height=20,
                corner_radius=theme.RADIUS_CTRL,
                font=theme.font(10),
                fg_color=theme.BG_SURFACE,
                hover_color=theme.BG_HOVER,
                text_color=theme.TEXT_SECONDARY,
                border_width=1,
                border_color=theme.BORDER_CONTROL,
                command=action_command,
            ).pack(side="left", padx=(0, 8))

        badge = ctk.CTkLabel(
            right_top,
            text="",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
        )
        badge.pack(side="left")

        value_lbl = ctk.CTkLabel(
            card, text="--", font=theme.font(22, bold=True), text_color=theme.TEXT_PRIMARY, anchor="w"
        )
        value_lbl.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 2))

        sub_lbl = ctk.CTkLabel(
            card, text="", font=theme.font(11), text_color=theme.TEXT_SECONDARY, anchor="w"
        )
        sub_lbl.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 8))

        bar = ctk.CTkProgressBar(
            card,
            height=5,
            corner_radius=3,
            fg_color=theme.BG_SURFACE,
            progress_color=theme.ACCENT_INDICATOR,
        )
        bar.set(0)
        bar.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 12))

        return value_lbl, sub_lbl, bar, badge

    def _create_uptime_card(
        self,
        parent: ctk.CTkFrame,
        row: int,
        col: int,
        padx: tuple[int, int],
        pady: tuple[int, int],
    ) -> None:
        card = ctk.CTkFrame(
            parent,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        card.grid(row=row, column=col, sticky="nsew", padx=padx, pady=pady)
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            card, text="연속 가동 시간", font=theme.font(12, bold=True), text_color=theme.TEXT_SECONDARY, anchor="w"
        ).grid(row=0, column=0, sticky="ew", padx=14, pady=(11, 2))

        self.uptime_value = ctk.CTkLabel(
            card, text="--", font=theme.font(22, bold=True), text_color=theme.TEXT_PRIMARY, anchor="w"
        )
        self.uptime_value.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 2))

        self.uptime_sub = ctk.CTkLabel(
            card,
            text=f"{platform.system()} {platform.release()} · {platform.node() or 'PC'}",
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        self.uptime_sub.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))

    def _open_ram_cleaner(self) -> None:
        # 모달 팝업이 열려 있는 동안 대시보드 백그라운드 갱신을 일시 중지해 스크롤 간섭 차단
        self.set_active(False)

        def _on_dialog_closed() -> None:
            if not self._destroyed:
                self.set_active(True)

        RamCleanerDialog(
            self,
            monitor=self.monitor,
            on_cleaned=self.refresh_now,
            on_close_callback=_on_dialog_closed,
        )

    def set_active(self, active: bool) -> None:
        """대시보드 탭 활성화 여부를 설정합니다. 비활성 시 무거운 위젯 리드로우를 중단합니다."""
        was_active = self._is_active
        self._is_active = active
        if active and not was_active and not self._destroyed:
            # 탭 전환 프레임이 완전히 그려진 직후(120ms) 부드럽게 갱신해 전환 렉 방지
            if self._refresh_job is not None:
                try:
                    self.after_cancel(self._refresh_job)
                except Exception:
                    pass
            self._refresh_job = self.after(120, self._auto_tick)

    def start(self) -> None:
        """대시보드 초기 데이터 로드 및 주기적 갱신을 시작합니다."""
        self.refresh_now()
        self._schedule_next()

    def stop(self) -> None:
        """예약된 타이머를 정리합니다."""
        self._destroyed = True
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:
                pass
            self._refresh_job = None

    def _on_toggle_auto_refresh(self) -> None:
        if self._auto_refresh.get():
            self.refresh_now()
            self._schedule_next()
        elif self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:
                pass
            self._refresh_job = None

    def _schedule_next(self) -> None:
        if self._destroyed:
            return
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:
                pass
            self._refresh_job = None
        if self._auto_refresh.get():
            delay = self.REFRESH_INTERVAL_MS if self._is_active else self.BACKGROUND_INTERVAL_MS
            self._refresh_job = self.after(delay, self._auto_tick)

    def _auto_tick(self) -> None:
        self._refresh_job = None
        if self._destroyed:
            return
        if self._is_active:
            self.refresh_now()
        else:
            self._refresh_light_background()
        self._schedule_next()

    def _refresh_light_background(self) -> None:
        """다른 탭에 있을 때는 process_iter와 대시보드 캔버스 리드로우 없이 CPU·RAM 수치만 초경량 갱신."""
        if self._is_fetching or self._destroyed or self.on_light_stats is None:
            return
        self._is_fetching = True

        def worker() -> None:
            try:
                import psutil

                cpu = psutil.cpu_percent(interval=None)
                ram = psutil.virtual_memory().percent
            except Exception:
                cpu, ram = None, None
            finally:
                if not self._destroyed:
                    try:
                        self.after(0, lambda c=cpu, r=ram: self._apply_light_stats(c, r))
                    except Exception:
                        self._is_fetching = False

        threading.Thread(target=worker, daemon=True).start()

    def _apply_light_stats(self, cpu: float | None, ram: float | None) -> None:
        self._is_fetching = False
        if not self._destroyed and cpu is not None and ram is not None and self.on_light_stats:
            self.on_light_stats(cpu, ram)

    def refresh_now(self) -> None:
        """백그라운드 스레드에서 시스템 스냅샷을 수집하고 UI를 갱신합니다."""
        if self._is_fetching or self._destroyed:
            return
        self._is_fetching = True

        def worker() -> None:
            try:
                snapshot = self.monitor.get_snapshot(top_n=5)
            except Exception:
                snapshot = None
            finally:
                if not self._destroyed:
                    try:
                        self.after(0, lambda s=snapshot: self._apply_snapshot(s))
                    except Exception:
                        self._is_fetching = False

        threading.Thread(target=worker, daemon=True).start()

    def _apply_snapshot(self, snapshot: SystemSnapshot | None) -> None:
        self._is_fetching = False
        if self._destroyed or snapshot is None:
            return

        # CPU (색상이 바뀔 때만 progress_color 재설정해 불필요한 캔버스 리드로우 방지)
        cpu_color = theme.usage_color(snapshot.cpu_percent)
        self.cpu_value.configure(text=f"{snapshot.cpu_percent:.1f}%")
        cpu_sub = f"물리 {snapshot.cpu_cores_physical}코어 · 논리 {snapshot.cpu_cores_logical}스레드"
        if cpu_sub != self._last_cpu_sub:
            self._last_cpu_sub = cpu_sub
            self.cpu_sub.configure(text=cpu_sub)
        self.cpu_bar.set(min(1.0, max(0.0, snapshot.cpu_percent / 100.0)))
        if cpu_color != self._last_cpu_color:
            self._last_cpu_color = cpu_color
            self.cpu_bar.configure(progress_color=cpu_color)
            self.cpu_badge.configure(text=self._level_text(snapshot.cpu_percent), text_color=cpu_color)

        # RAM
        ram_color = theme.usage_color(snapshot.ram_percent)
        self.ram_value.configure(text=f"{snapshot.ram_percent:.1f}%")
        self.ram_sub.configure(
            text=(
                f"사용 {format_bytes(snapshot.ram_used_bytes)} / "
                f"총 {format_bytes(snapshot.ram_total_bytes)} "
                f"(여유 {format_bytes(snapshot.ram_available_bytes)})"
            )
        )
        self.ram_bar.set(min(1.0, max(0.0, snapshot.ram_percent / 100.0)))
        if ram_color != self._last_ram_color:
            self._last_ram_color = ram_color
            self.ram_bar.configure(progress_color=ram_color)
            self.ram_badge.configure(text=self._level_text(snapshot.ram_percent), text_color=ram_color)

        # Disk
        disk_color = theme.usage_color(snapshot.disk_percent)
        disk_sub = (
            f"사용 {format_bytes(snapshot.disk_used_bytes)} / "
            f"총 {format_bytes(snapshot.disk_total_bytes)} ({snapshot.disk_percent:.1f}%)"
        )
        if disk_sub != self._last_disk_sub:
            self._last_disk_sub = disk_sub
            self.disk_value.configure(text=f"여유 {format_bytes(snapshot.disk_free_bytes)}")
            self.disk_sub.configure(text=disk_sub)
            self.disk_bar.set(min(1.0, max(0.0, snapshot.disk_percent / 100.0)))
            self.disk_badge.configure(text=f"{snapshot.disk_percent:.0f}% 사용", text_color=disk_color)
        if disk_color != self._last_disk_color:
            self._last_disk_color = disk_color
            self.disk_bar.configure(progress_color=disk_color)

        # Uptime
        self.uptime_value.configure(text=format_uptime(snapshot.uptime_seconds))

        # Top 5 processes (변경된 행만 갱신)
        for idx, row_widgets in enumerate(self._proc_rows):
            _rank_lbl, name_lbl, pid_lbl, mem_lbl, pct_lbl = row_widgets
            if idx < len(snapshot.top_processes):
                proc = snapshot.top_processes[idx]
                new_state = (proc.name, str(proc.pid), format_bytes(proc.rss_bytes), f"{proc.memory_percent:.1f}%")
                if new_state != self._last_procs_state[idx]:
                    self._last_procs_state[idx] = new_state
                    name_lbl.configure(text=new_state[0])
                    pid_lbl.configure(text=new_state[1])
                    mem_lbl.configure(text=new_state[2])
                    pct_lbl.configure(
                        text=new_state[3],
                        fg=theme.ACCENT_AMBER if proc.memory_percent >= 10.0 else theme.TEXT_SECONDARY,
                    )
            else:
                empty_state = ("-", "-", "-", "-")
                if self._last_procs_state[idx] != empty_state:
                    self._last_procs_state[idx] = empty_state
                    name_lbl.configure(text="-")
                    pid_lbl.configure(text="-")
                    mem_lbl.configure(text="-")
                    pct_lbl.configure(text="-")

        now_str = datetime.now().strftime("%H:%M:%S")
        self.last_updated_label.configure(text=now_str)

        if self.on_snapshot:
            self.on_snapshot(snapshot)

    @staticmethod
    def _level_text(percent: float) -> str:
        if percent >= 85.0:
            return "높음"
        if percent >= 65.0:
            return "보통"
        return "여유"
