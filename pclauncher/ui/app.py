"""PCLauncher 메인 애플리케이션 윈도우 (Windows 11 Fluent / PowerToys 스타일)."""

from __future__ import annotations

import threading
import tkinter as tk

import customtkinter as ctk

from pclauncher import __version__
from pclauncher.app_catalog import AppCatalogManager
from pclauncher.app_detector import get_installed_apps_catalog
from pclauncher.cache_cleaner import CacheCleaner
from pclauncher.game_scanner import scan_all_game_platforms
from pclauncher.mode_manager import ModeManager
from pclauncher.storage_optimizer import StorageOptimizer
from pclauncher.system_monitor import SystemMonitor, SystemSnapshot
from pclauncher.ui import theme
from pclauncher.ui.cache_view import CacheView
from pclauncher.ui.dashboard_view import DashboardView
from pclauncher.ui.modes_view import ModesView
from pclauncher.ui.storage_view import StorageView


class PCLauncherApp(ctk.CTk):
    """Windows 11 네이티브 흑연 다크 사이드바 메인 윈도우."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("PCLauncher")
        self.geometry("1080x700")
        self.minsize(920, 600)
        self.configure(fg_color=theme.BG_WINDOW)

        # 백엔드 서비스 초기화
        self.system_monitor = SystemMonitor()
        self.mode_manager = ModeManager()
        self.catalog_manager = AppCatalogManager()
        self.cache_cleaner = CacheCleaner()
        self.storage_optimizer = StorageOptimizer()

        # 사이드바 항목: tab_id -> (row_frame, indicator_bar, label_btn)
        self._nav_items: dict[str, tuple[ctk.CTkFrame, ctk.CTkFrame, ctk.CTkButton]] = {}
        self._views: dict[str, ctk.CTkFrame] = {}
        self._current_tab = ""
        self._cache_scanned_once = False
        self._storage_scanned_once = False
        self._closing = False
        self._prewarm_jobs: list[str] = []

        self.modes_view: ModesView | None = None
        self.cache_view: CacheView | None = None
        self.storage_view: StorageView | None = None

        self._build_layout()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Windows 11 네이티브 다크 타이틀바 적용
        self.after(10, lambda: theme.apply_win11_titlebar(self, theme.BG_SIDEBAR))

        # 초기 화면: 대시보드만 즉시 생성
        self.select_tab("dashboard")
        self._prewarm_jobs.append(self.after(20, self.dashboard_view.start))
        self._prewarm_jobs.append(self.after(200, lambda: self._prewarm_view("modes")))
        self._prewarm_jobs.append(self.after(450, lambda: self._prewarm_view("cache")))
        self._prewarm_jobs.append(self.after(700, lambda: self._prewarm_view("storage")))
        threading.Thread(target=self._preload_catalogs, daemon=True).start()

    @staticmethod
    def _preload_catalogs() -> None:
        scan_all_game_platforms()
        get_installed_apps_catalog()

    def _build_layout(self) -> None:
        self.grid_columnconfigure(2, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # 좌측 사이드바 (196px, 중립 흑연 + 우측 1px 헤어라인)
        sidebar = ctk.CTkFrame(
            self,
            width=196,
            fg_color=theme.BG_SIDEBAR,
            corner_radius=0,
            border_width=0,
        )
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(5, weight=1)

        # 1px 세로 구분선
        tk.Frame(self, width=1, bg=theme.BORDER_SUBTLE, bd=0, highlightthickness=0).grid(
            row=0, column=1, sticky="ns"
        )

        # 앱 타이틀 (간결하게)
        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=16, pady=(18, 16))
        ctk.CTkLabel(
            brand,
            text="PCLauncher",
            font=theme.font(16, bold=True),
            text_color=theme.TEXT_PRIMARY,
        ).pack(anchor="w")

        # Windows 11 설정 스타일 내비게이션 (좌측 3px 세로 인디케이터 + 은은한 표면 하이라이트)
        nav_specs = [
            ("dashboard", "대시보드"),
            ("modes", "모드 · 라이브러리"),
            ("cache", "캐시 정리"),
            ("storage", "용량 확보"),
        ]
        for idx, (tab_id, label) in enumerate(nav_specs, start=1):
            row = ctk.CTkFrame(sidebar, fg_color="transparent", corner_radius=5, height=36)
            row.grid(row=idx, column=0, sticky="ew", padx=10, pady=2)
            row.grid_propagate(False)
            row.grid_columnconfigure(1, weight=1)
            row.grid_rowconfigure(0, weight=1)

            indicator = ctk.CTkFrame(row, width=3, height=16, corner_radius=2, fg_color="transparent")
            indicator.grid(row=0, column=0, padx=(4, 0), sticky="w")

            btn = ctk.CTkButton(
                row,
                text=label,
                anchor="w",
                height=34,
                corner_radius=4,
                font=theme.font(12, bold=False),
                fg_color="transparent",
                hover_color=theme.BG_SELECTED,
                text_color=theme.TEXT_SECONDARY,
                command=lambda t=tab_id: self.select_tab(t),
            )
            btn.grid(row=0, column=1, sticky="nsew", padx=(4, 4))
            self._nav_items[tab_id] = (row, indicator, btn)

        # 하단 1px 구분선 + 미니 상태 정보 (둥근 카드 대신 깔끔한 텍스트)
        footer_box = ctk.CTkFrame(sidebar, fg_color="transparent")
        footer_box.grid(row=6, column=0, sticky="ew", padx=14, pady=(0, 14))
        footer_box.grid_columnconfigure(0, weight=1)

        tk.Frame(footer_box, height=1, bg=theme.BORDER_SUBTLE, bd=0, highlightthickness=0).grid(
            row=0, column=0, sticky="ew", pady=(0, 10)
        )

        self.mini_cpu_ram = ctk.CTkLabel(
            footer_box,
            text="CPU --%  ·  RAM --%",
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        self.mini_cpu_ram.grid(row=1, column=0, sticky="ew")

        self.mini_mode_lbl = ctk.CTkLabel(
            footer_box,
            text="적용 모드: 없음",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        self.mini_mode_lbl.grid(row=2, column=0, sticky="ew", pady=(2, 4))

        ctk.CTkLabel(
            footer_box,
            text=f"v{__version__}",
            font=theme.font(10),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        ).grid(row=3, column=0, sticky="ew")

        # 메인 컨텐츠 영역 (여백 절제)
        self.content_area = ctk.CTkFrame(self, fg_color=theme.BG_WINDOW, corner_radius=0)
        self.content_area.grid(row=0, column=2, sticky="nsew", padx=20, pady=16)
        self.content_area.grid_columnconfigure(0, weight=1)
        self.content_area.grid_rowconfigure(0, weight=1)

        self.dashboard_view = DashboardView(
            self.content_area,
            monitor=self.system_monitor,
            on_snapshot=self._on_dashboard_snapshot,
            on_open_storage=lambda: self.select_tab("storage"),
            on_light_stats=self._on_light_stats,
        )
        self.dashboard_view.grid(row=0, column=0, sticky="nsew")
        self._views = {"dashboard": self.dashboard_view}

    def _ensure_view(self, tab_id: str) -> ctk.CTkFrame | None:
        if tab_id in self._views:
            return self._views[tab_id]
        if self._closing:
            return None

        view: ctk.CTkFrame | None = None
        if tab_id == "modes":
            self.modes_view = ModesView(
                self.content_area,
                mode_manager=self.mode_manager,
                catalog_manager=self.catalog_manager,
                on_mode_activated=self._on_mode_activated,
            )
            view = self.modes_view
        elif tab_id == "cache":
            self.cache_view = CacheView(
                self.content_area,
                cleaner=self.cache_cleaner,
            )
            view = self.cache_view
        elif tab_id == "storage":
            self.storage_view = StorageView(
                self.content_area,
                optimizer=self.storage_optimizer,
            )
            view = self.storage_view

        if view is not None:
            view.grid(row=0, column=0, sticky="nsew")
            self._views[tab_id] = view
            if self._current_tab in self._views:
                self._views[self._current_tab].tkraise()
        return view

    def _prewarm_view(self, tab_id: str) -> None:
        if not self._closing and tab_id not in self._views:
            self._ensure_view(tab_id)

    def select_tab(self, tab_id: str) -> None:
        """tkraise()로 레이아웃 재계산 없이 활성 탭을 즉시 전환합니다."""
        if tab_id == self._current_tab or tab_id not in ("dashboard", "modes", "cache", "storage"):
            return

        target_view = self._ensure_view(tab_id)
        if target_view is None:
            return

        prev_tab = self._current_tab
        target_view.tkraise()

        if prev_tab in self._nav_items:
            p_row, p_ind, p_btn = self._nav_items[prev_tab]
            p_row.configure(fg_color="transparent")
            p_ind.configure(fg_color="transparent")
            p_btn.configure(text_color=theme.TEXT_SECONDARY, font=theme.font(12, bold=False))

        c_row, c_ind, c_btn = self._nav_items[tab_id]
        c_row.configure(fg_color=theme.BG_SELECTED)
        c_ind.configure(fg_color=theme.ACCENT_INDICATOR)
        c_btn.configure(text_color=theme.TEXT_PRIMARY, font=theme.font(12, bold=True))

        self._current_tab = tab_id
        self.dashboard_view.set_active(tab_id == "dashboard")

        if tab_id == "cache" and not self._cache_scanned_once and self.cache_view is not None:
            self._cache_scanned_once = True
            self.after(100, self.cache_view.scan_now)

        if tab_id == "storage" and self.storage_view is not None:
            self.after(100, self.storage_view.refresh_drives)
            if not self._storage_scanned_once:
                self._storage_scanned_once = True
                self.after(120, self.storage_view.scan_quick_items)

    def _on_dashboard_snapshot(self, snapshot: SystemSnapshot) -> None:
        self._on_light_stats(snapshot.cpu_percent, snapshot.ram_percent)

    def _on_light_stats(self, cpu_percent: float, ram_percent: float) -> None:
        self.mini_cpu_ram.configure(
            text=f"CPU {cpu_percent:.0f}%  ·  RAM {ram_percent:.0f}%"
        )

    def _on_mode_activated(self, mode_name: str) -> None:
        self.mini_mode_lbl.configure(text=f"적용 모드: {mode_name}", text_color=theme.TEXT_SECONDARY)

    def _on_close(self) -> None:
        self._closing = True
        for job in self._prewarm_jobs:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self._prewarm_jobs.clear()
        self.dashboard_view.stop()
        if self.modes_view is not None:
            self.modes_view.stop()
        if self.cache_view is not None:
            self.cache_view.stop()
        if self.storage_view is not None:
            self.storage_view.stop()
        self.destroy()
