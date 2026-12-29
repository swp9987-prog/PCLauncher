"""모드 추가 및 편집 모달 다이얼로그 (설치 앱·게임 검색, 원클릭 제자리 토글, 경량 고속 스크롤)."""

from __future__ import annotations

import threading
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, Dict, List

import customtkinter as ctk

from pclauncher.app_detector import (
    DetectedApp,
    discover_running_user_apps,
    get_installed_apps_catalog,
)
from pclauncher.game_scanner import DetectedGame, scan_all_game_platforms
from pclauncher.mode_manager import LaunchItem, ModeConfig
from pclauncher.ui import theme
from pclauncher.utils import format_bytes


KIND_BADGES = {
    "app": "앱",
    "url": "웹/게임",
    "folder": "폴더",
}

QUICK_URL_PRESETS = [
    ("YouTube", "https://www.youtube.com"),
    ("GitHub", "https://github.com"),
    ("Naver", "https://www.naver.com"),
    ("ChatGPT", "https://chatgpt.com"),
    ("Notion", "https://www.notion.so"),
]


class ModeEditorDialog(ctk.CTkToplevel):
    """설치 경로를 몰라도 앱·게임 목록 검색과 원클릭으로 빠르게 편집하는 모드 설정 창."""

    PAGE_SIZE = 30

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        on_save: Callable[[ModeConfig], None],
        mode: ModeConfig | None = None,
    ) -> None:
        super().__init__(master)
        self.on_save = on_save
        self.editing_mode = mode
        self._destroyed = False

        self.title("모드 편집" if mode else "새 모드 추가")
        self.geometry("850x740")
        self.minsize(740, 620)
        self.configure(fg_color=theme.BG_WINDOW)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._close)

        self._launch_items: List[LaunchItem] = (
            [LaunchItem(i.name, i.target, i.kind, i.args) for i in mode.launch_items] if mode else []
        )
        self._terminate_procs: List[str] = list(mode.terminate_processes) if mode else []
        self._selected_color = mode.accent_color if mode else theme.MODE_ACCENT_PRESETS[0][1]
        self._color_buttons: dict[str, ctk.CTkButton] = {}

        # 설치 앱 / 게임 / 실행 중 앱 데이터
        self._installed_apps: List[DetectedApp] = []
        self._installed_games: List[DetectedGame] = []
        self._running_apps: List[DetectedApp] = []
        self._catalog_loading = True

        self._app_filter_mode = "installed"  # "installed" | "games" | "running"
        self._term_filter_mode = "running"  # "running" | "installed"
        self._app_visible_limit = self.PAGE_SIZE
        self._term_visible_limit = self.PAGE_SIZE

        # 디바운스 타이머 & 제자리 버튼 갱신용 레퍼런스 맵
        self._app_search_job: str | None = None
        self._term_search_job: str | None = None
        self._catalog_row_refs: Dict[tuple[str, str, str], tuple[tk.Frame, tk.Button, str]] = {}
        self._term_row_refs: Dict[str, tuple[tk.Frame, tk.Button, str]] = {}

        self._build_ui()
        self._refresh_selected_launch_list()
        self._refresh_selected_term_list()
        self._update_counters()

        self.after(20, self._center_on_parent)
        self.after(10, lambda: theme.apply_win11_titlebar(self, theme.BG_WINDOW))
        self._load_app_lists_async(force_refresh=False)

    def _close(self) -> None:
        self._destroyed = True
        for job in (self._app_search_job, self._term_search_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        self.destroy()

    def _center_on_parent(self) -> None:
        try:
            self.update_idletasks()
            parent = self.master.winfo_toplevel()
            px = parent.winfo_x() + (parent.winfo_width() - self.winfo_width()) // 2
            py = parent.winfo_y() + (parent.winfo_height() - self.winfo_height()) // 2
            self.geometry(f"+{max(0, px)}+{max(0, py)}")
        except Exception:
            pass

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # 1) 상단 기본 정보 카드
        basic = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        basic.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 10))
        basic.grid_columnconfigure(1, weight=1)
        basic.grid_columnconfigure(3, weight=2)

        ctk.CTkLabel(basic, text="모드 이름 *", font=theme.font(12, bold=True), text_color=theme.TEXT_SECONDARY).grid(
            row=0, column=0, sticky="w", padx=(14, 8), pady=(12, 6)
        )
        self.name_entry = ctk.CTkEntry(
            basic,
            placeholder_text="예: 게임 모드, 집중 모드",
            font=theme.font(13),
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_SUBTLE,
        )
        self.name_entry.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=(12, 6))
        if self.editing_mode:
            self.name_entry.insert(0, self.editing_mode.name)

        ctk.CTkLabel(basic, text="설명", font=theme.font(12), text_color=theme.TEXT_SECONDARY).grid(
            row=0, column=2, sticky="w", padx=(0, 8), pady=(12, 6)
        )
        self.desc_entry = ctk.CTkEntry(
            basic,
            placeholder_text="간단한 모드 설명 (선택)",
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_SUBTLE,
        )
        self.desc_entry.grid(row=0, column=3, sticky="ew", padx=(0, 14), pady=(12, 6))
        if self.editing_mode:
            self.desc_entry.insert(0, self.editing_mode.description)

        ctk.CTkLabel(basic, text="포인트 색상", font=theme.font(12), text_color=theme.TEXT_SECONDARY).grid(
            row=1, column=0, sticky="w", padx=(14, 8), pady=(4, 12)
        )
        color_bar = ctk.CTkFrame(basic, fg_color="transparent")
        color_bar.grid(row=1, column=1, columnspan=3, sticky="w", padx=(0, 14), pady=(4, 12))
        for label, hex_val in theme.MODE_ACCENT_PRESETS:
            btn = ctk.CTkButton(
                color_bar,
                text=label,
                width=64,
                height=26,
                font=theme.font(11, bold=True),
                fg_color=hex_val,
                hover_color=theme.darken_hex(hex_val),
                border_width=2,
                border_color="#FFFFFF" if hex_val.lower() == self._selected_color.lower() else hex_val,
                command=lambda c=hex_val: self._select_color(c),
            )
            btn.pack(side="left", padx=(0, 6))
            self._color_buttons[hex_val] = btn

        # 2) 메인 섹션 스위처
        self.main_switcher = ctk.CTkSegmentedButton(
            self,
            values=["실행할 앱 · 게임 · URL 설정", "종료할 앱 설정"],
            font=theme.font(12, bold=True),
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            fg_color=theme.BG_CARD,
            selected_color=theme.BG_HOVER,
            selected_hover_color="#3D3D3D",
            unselected_color=theme.BG_CARD,
            unselected_hover_color=theme.BG_SURFACE,
            text_color=theme.TEXT_PRIMARY,
            command=self._on_main_tab_changed,
        )
        self.main_switcher.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 10))
        self.main_switcher.set("실행할 앱 · 게임 · URL 설정")

        # 3) 섹션 컨텐츠 영역
        self.body_container = ctk.CTkFrame(self, fg_color="transparent")
        self.body_container.grid(row=2, column=0, sticky="nsew", padx=20, pady=(0, 8))
        self.body_container.grid_columnconfigure(0, weight=1)
        self.body_container.grid_rowconfigure(0, weight=1)

        self.launch_section = self._build_launch_section(self.body_container)
        self.term_section = self._build_terminate_section(self.body_container)
        self.launch_section.grid(row=0, column=0, sticky="nsew")

        # 4) 하단 요약 + 저장/취소
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="ew", padx=20, pady=(4, 16))
        footer.grid_columnconfigure(0, weight=1)

        self.summary_lbl = ctk.CTkLabel(
            footer, text="", font=theme.font(12, bold=True), text_color=theme.TEXT_SECONDARY, anchor="w"
        )
        self.summary_lbl.grid(row=0, column=0, sticky="w")

        btn_box = ctk.CTkFrame(footer, fg_color="transparent")
        btn_box.grid(row=0, column=1, sticky="e")

        ctk.CTkButton(
            btn_box,
            text="취소",
            width=84,
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._close,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            btn_box,
            text="저장",
            width=100,
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color="#FFFFFF",
            command=self._handle_save,
        ).pack(side="left")

    # ── 섹션 1: 실행할 앱 · 게임 · URL ───────────────────────────────────

    def _build_launch_section(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        selected_card = ctk.CTkFrame(
            frame,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        selected_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        selected_card.grid_columnconfigure(0, weight=1)

        sel_hdr = ctk.CTkFrame(selected_card, fg_color="transparent")
        sel_hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        sel_hdr.grid_columnconfigure(0, weight=1)

        self.launch_count_lbl = ctk.CTkLabel(
            sel_hdr, text="이 모드에서 실행할 항목 (0)", font=theme.font(13, bold=True), text_color=theme.TEXT_PRIMARY
        )
        self.launch_count_lbl.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            sel_hdr, text="오른쪽 '제거' 버튼으로 바로 뺄 수 있습니다", font=theme.font(11), text_color=theme.TEXT_MUTED
        ).grid(row=0, column=1, sticky="e")

        self.selected_launch_scroll = ctk.CTkScrollableFrame(
            selected_card,
            height=112,
            fg_color=theme.BG_WINDOW,
            corner_radius=8,
            scrollbar_button_color=theme.BG_SURFACE,
        )
        self.selected_launch_scroll.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.selected_launch_scroll.grid_columnconfigure(0, weight=1)
        theme.tune_scrollable_frame(self.selected_launch_scroll, increment=3)

        # 하단 추가 영역
        picker_card = ctk.CTkFrame(
            frame,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        picker_card.grid(row=1, column=0, sticky="nsew")
        picker_card.grid_columnconfigure(0, weight=1)
        picker_card.grid_rowconfigure(1, weight=1)

        self.add_source_switcher = ctk.CTkSegmentedButton(
            picker_card,
            values=["설치된 앱 · 게임에서 선택", "웹 URL · 폴더 추가", "직접 파일(.exe) 지정"],
            font=theme.font(11, bold=True),
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            fg_color=theme.BG_SURFACE,
            selected_color=theme.BG_HOVER,
            selected_hover_color="#3D3D3D",
            unselected_color=theme.BG_SURFACE,
            unselected_hover_color="#2E2E2E",
            command=self._on_add_source_changed,
        )
        self.add_source_switcher.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 8))
        self.add_source_switcher.set("설치된 앱 · 게임에서 선택")

        self.add_source_container = ctk.CTkFrame(picker_card, fg_color="transparent")
        self.add_source_container.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 12))
        self.add_source_container.grid_columnconfigure(0, weight=1)
        self.add_source_container.grid_rowconfigure(0, weight=1)

        self.app_picker_pane = self._build_installed_app_picker(self.add_source_container)
        self.url_folder_pane = self._build_url_folder_pane(self.add_source_container)
        self.manual_exe_pane = self._build_manual_exe_pane(self.add_source_container)

        self.app_picker_pane.grid(row=0, column=0, sticky="nsew")
        return frame

    def _build_installed_app_picker(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        pane = ctk.CTkFrame(parent, fg_color="transparent")
        pane.grid_columnconfigure(0, weight=1)
        pane.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(pane, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        bar.grid_columnconfigure(0, weight=1)

        self.app_search_var = ctk.StringVar(value="")
        self.app_search_var.trace_add("write", self._schedule_app_search)

        self.app_search_entry = ctk.CTkEntry(
            bar,
            textvariable=self.app_search_var,
            placeholder_text="앱 또는 게임 이름 검색 (예: Discord, Steam, 철권, 롤...)",
            font=theme.font(12),
            height=34,
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_SUBTLE,
        )
        self.app_search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.app_filter_seg = ctk.CTkSegmentedButton(
            bar,
            values=["설치된 앱", "설치된 게임", "현재 실행 중"],
            width=250,
            height=34,
            font=theme.font(11, bold=True),
            fg_color=theme.BG_SURFACE,
            selected_color=theme.BG_HOVER,
            selected_hover_color=theme.ACCENT_BLUE,
            unselected_color=theme.BG_SURFACE,
            command=self._on_app_filter_changed,
        )
        self.app_filter_seg.set("설치된 앱")
        self.app_filter_seg.grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="새로고침",
            width=68,
            height=34,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            command=lambda: self._load_app_lists_async(force_refresh=True),
        ).grid(row=0, column=2)

        self.app_catalog_scroll = ctk.CTkScrollableFrame(
            pane,
            fg_color=theme.BG_WINDOW,
            corner_radius=8,
            scrollbar_button_color=theme.BG_SURFACE,
        )
        self.app_catalog_scroll.grid(row=1, column=0, sticky="nsew")
        self.app_catalog_scroll.grid_columnconfigure(0, weight=1)
        theme.tune_scrollable_frame(self.app_catalog_scroll, increment=3)

        tk.Label(
            self.app_catalog_scroll,
            text="PC에 설치된 앱·게임 목록을 불러오는 중...",
            font=theme.tk_font(10),
            bg=theme.BG_WINDOW,
            fg=theme.TEXT_SECONDARY,
        ).grid(row=0, column=0, pady=24)

        return pane

    def _build_url_folder_pane(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        pane = ctk.CTkFrame(parent, fg_color="transparent")
        pane.grid_columnconfigure(0, weight=1)

        url_box = ctk.CTkFrame(pane, fg_color=theme.BG_SURFACE, corner_radius=10)
        url_box.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        url_box.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            url_box, text="자주 쓰는 웹 URL 바로 추가", font=theme.font(12, bold=True), text_color=theme.TEXT_PRIMARY
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(10, 6))

        presets_bar = ctk.CTkFrame(url_box, fg_color="transparent")
        presets_bar.grid(row=1, column=0, columnspan=3, sticky="w", padx=12, pady=(0, 8))
        for label, url in QUICK_URL_PRESETS:
            ctk.CTkButton(
                presets_bar,
                text=f"+ {label}",
                width=82,
                height=28,
                font=theme.font(11, bold=True),
                fg_color=theme.BG_CARD,
                hover_color=theme.ACCENT_BLUE,
                command=lambda n=label, u=url: self._quick_add_item(LaunchItem(name=n, target=u, kind="url")),
            ).pack(side="left", padx=(0, 6))

        self.url_name_entry = ctk.CTkEntry(
            url_box, placeholder_text="사이트 이름 (선택)", width=150, font=theme.font(12), fg_color=theme.BG_CARD
        )
        self.url_name_entry.grid(row=2, column=0, padx=(12, 6), pady=(0, 12), sticky="w")

        self.url_target_entry = ctk.CTkEntry(
            url_box, placeholder_text="https://example.com", font=theme.font(12), fg_color=theme.BG_CARD
        )
        self.url_target_entry.grid(row=2, column=1, padx=(0, 6), pady=(0, 12), sticky="ew")

        ctk.CTkButton(
            url_box,
            text="+ URL 추가",
            width=96,
            height=30,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT_BLUE,
            hover_color=theme.ACCENT_BLUE_HOVER,
            command=self._add_custom_url,
        ).grid(row=2, column=2, padx=(0, 12), pady=(0, 12))

        folder_box = ctk.CTkFrame(pane, fg_color=theme.BG_SURFACE, corner_radius=10)
        folder_box.grid(row=1, column=0, sticky="ew")
        folder_box.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            folder_box, text="자주 여는 폴더 추가", font=theme.font(12, bold=True), text_color=theme.TEXT_PRIMARY
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 4))

        ctk.CTkLabel(
            folder_box,
            text="작업 폴더나 다운로드 폴더를 모드 전환 시 자동으로 열 수 있습니다.",
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
        ).grid(row=1, column=0, sticky="w", padx=12, pady=(0, 10))

        ctk.CTkButton(
            folder_box,
            text="폴더 선택해서 추가...",
            width=156,
            height=34,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT_BLUE,
            hover_color=theme.ACCENT_BLUE_HOVER,
            command=self._pick_and_add_folder,
        ).grid(row=0, column=1, rowspan=2, padx=12, pady=10, sticky="e")

        return pane

    def _build_manual_exe_pane(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        pane = ctk.CTkFrame(parent, fg_color="transparent")
        pane.grid_columnconfigure(0, weight=1)

        box = ctk.CTkFrame(pane, fg_color=theme.BG_SURFACE, corner_radius=10)
        box.grid(row=0, column=0, sticky="ew")
        box.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            box,
            text="목록에 없는 포터블·특수 실행 파일(.exe) 직접 지정",
            font=theme.font(12, bold=True),
            text_color=theme.TEXT_PRIMARY,
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 8))

        self.manual_name_entry = ctk.CTkEntry(
            box, placeholder_text="표시 이름 (비워두면 파일 이름 자동 사용)", font=theme.font(12), fg_color=theme.BG_CARD
        )
        self.manual_name_entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 6))

        self.manual_path_entry = ctk.CTkEntry(
            box, placeholder_text="실행 파일(.exe) 경로", font=theme.font(12), fg_color=theme.BG_CARD
        )
        self.manual_path_entry.grid(row=2, column=0, sticky="ew", padx=(12, 6), pady=6)

        ctk.CTkButton(
            box,
            text="파일 찾기",
            width=96,
            height=30,
            font=theme.font(12),
            fg_color=theme.BG_HOVER,
            hover_color=theme.ACCENT_BLUE,
            command=self._browse_manual_exe,
        ).grid(row=2, column=1, padx=(0, 12), pady=6)

        self.manual_args_entry = ctk.CTkEntry(
            box, placeholder_text="실행 인자 (선택)", font=theme.font(12), fg_color=theme.BG_CARD
        )
        self.manual_args_entry.grid(row=3, column=0, sticky="ew", padx=(12, 6), pady=(6, 12))

        ctk.CTkButton(
            box,
            text="+ 항목 추가",
            width=96,
            height=30,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT_BLUE,
            hover_color=theme.ACCENT_BLUE_HOVER,
            command=self._add_manual_exe,
        ).grid(row=3, column=1, padx=(0, 12), pady=(6, 12))

        return pane

    # ── 섹션 2: 종료할 앱 설정 ───────────────────────────────────────────

    def _build_terminate_section(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        selected_card = ctk.CTkFrame(
            frame,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        selected_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        selected_card.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkFrame(selected_card, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        hdr.grid_columnconfigure(0, weight=1)

        self.term_count_lbl = ctk.CTkLabel(
            hdr, text="모드 전환 시 종료할 앱 (0)", font=theme.font(13, bold=True), text_color=theme.TEXT_PRIMARY
        )
        self.term_count_lbl.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            hdr, text="실행 중이 아니면 에러 없이 자동으로 건너뜁니다", font=theme.font(11), text_color=theme.TEXT_MUTED
        ).grid(row=0, column=1, sticky="e")

        self.selected_term_scroll = ctk.CTkScrollableFrame(
            selected_card,
            height=108,
            fg_color=theme.BG_WINDOW,
            corner_radius=8,
            scrollbar_button_color=theme.BG_SURFACE,
        )
        self.selected_term_scroll.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.selected_term_scroll.grid_columnconfigure(0, weight=1)
        theme.tune_scrollable_frame(self.selected_term_scroll, increment=3)

        picker = ctk.CTkFrame(
            frame,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        picker.grid(row=1, column=0, sticky="nsew")
        picker.grid_columnconfigure(0, weight=1)
        picker.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(picker, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 8))
        bar.grid_columnconfigure(0, weight=1)

        self.term_search_var = ctk.StringVar(value="")
        self.term_search_var.trace_add("write", self._schedule_term_search)

        ctk.CTkEntry(
            bar,
            textvariable=self.term_search_var,
            placeholder_text="종료할 앱 검색 (예: Steam, Discord, Code, Chrome...)",
            font=theme.font(12),
            height=34,
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_SUBTLE,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.term_filter_seg = ctk.CTkSegmentedButton(
            bar,
            values=["실행 중인 앱", "설치된 앱"],
            width=170,
            height=34,
            font=theme.font(11, bold=True),
            fg_color=theme.BG_SURFACE,
            selected_color=theme.BG_HOVER,
            selected_hover_color=theme.ACCENT_BLUE,
            unselected_color=theme.BG_SURFACE,
            command=self._on_term_filter_changed,
        )
        self.term_filter_seg.set("실행 중인 앱")
        self.term_filter_seg.grid(row=0, column=1)

        self.term_candidates_scroll = ctk.CTkScrollableFrame(
            picker,
            fg_color=theme.BG_WINDOW,
            corner_radius=8,
            scrollbar_button_color=theme.BG_SURFACE,
        )
        self.term_candidates_scroll.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 8))
        self.term_candidates_scroll.grid_columnconfigure(0, weight=1)
        theme.tune_scrollable_frame(self.term_candidates_scroll, increment=3)

        manual_bar = ctk.CTkFrame(picker, fg_color="transparent")
        manual_bar.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))
        manual_bar.grid_columnconfigure(0, weight=1)

        self.manual_proc_entry = ctk.CTkEntry(
            manual_bar,
            placeholder_text="목록에 없다면 프로세스 이름 직접 입력 (예: notepad.exe)",
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_SUBTLE,
        )
        self.manual_proc_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkButton(
            manual_bar,
            text="+ 직접 추가",
            width=96,
            height=30,
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.ACCENT_BLUE,
            command=self._add_manual_proc,
        ).grid(row=0, column=1)

        return frame

    # ── 데이터 로딩 및 디바운스 검색 ──────────────────────────────────────

    def _load_app_lists_async(self, force_refresh: bool = False) -> None:
        self._catalog_loading = True

        def worker() -> None:
            installed = get_installed_apps_catalog(force_refresh=force_refresh)
            games = scan_all_game_platforms(force_refresh=force_refresh)
            running = discover_running_user_apps(only_windowed=False)
            if not self._destroyed:
                try:
                    self.after(0, lambda i=installed, g=games, r=running: self._on_catalog_loaded(i, g, r))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_catalog_loaded(
        self,
        installed: List[DetectedApp],
        games: List[DetectedGame],
        running: List[DetectedApp],
    ) -> None:
        if self._destroyed:
            return
        self._installed_apps = installed
        self._installed_games = games
        self._running_apps = running
        self._catalog_loading = False
        self._render_app_catalog()
        self._render_term_candidates()

    def _schedule_app_search(self, *_args: object) -> None:
        if self._app_search_job is not None:
            try:
                self.after_cancel(self._app_search_job)
            except Exception:
                pass
        self._app_visible_limit = self.PAGE_SIZE
        self._app_search_job = self.after(160, self._render_app_catalog)

    def _schedule_term_search(self, *_args: object) -> None:
        if self._term_search_job is not None:
            try:
                self.after_cancel(self._term_search_job)
            except Exception:
                pass
        self._term_visible_limit = self.PAGE_SIZE
        self._term_search_job = self.after(160, self._render_term_candidates)

    # ── 실행 항목 토글 & 경량 렌더링 (제자리 갱신) ────────────────────────

    @staticmethod
    def _item_key(kind: str, target: str, args: str) -> tuple[str, str, str]:
        return (kind.lower(), target.lower(), args.lower())

    def _is_launch_key_added(self, key: tuple[str, str, str]) -> bool:
        return any(self._item_key(i.kind, i.target, i.args) == key for i in self._launch_items)

    def _sync_catalog_row_visual(self, key: tuple[str, str, str]) -> None:
        """전체 목록을 파괴하지 않고 해당 행의 버튼·배경만 즉시 제자리 갱신."""
        ref = self._catalog_row_refs.get(key)
        if not ref:
            return
        row, btn, base_bg = ref
        added = self._is_launch_key_added(key)
        new_bg = theme.BG_TINT_ACTIVE if added else base_bg
        try:
            row.configure(bg=new_bg)
            for child in row.winfo_children():
                if isinstance(child, tk.Label) and getattr(child, "_is_badge", False) is False:
                    child.configure(bg=new_bg)
            if added:
                theme.update_flat_button(btn, "✓ 추가됨", theme.BG_TINT_ACTIVE, theme.ACCENT_RED, fg=theme.ACCENT_INDICATOR, border=theme.ACCENT)
            else:
                theme.update_flat_button(btn, "+ 추가", theme.BG_SURFACE, theme.BG_HOVER, fg=theme.TEXT_PRIMARY, border=theme.BORDER_CONTROL)
        except Exception:
            pass

    def _toggle_launch_entry(self, name: str, kind: str, target: str, args: str) -> None:
        key = self._item_key(kind, target, args)
        for idx, item in enumerate(self._launch_items):
            if self._item_key(item.kind, item.target, item.args) == key:
                self._launch_items.pop(idx)
                self._refresh_selected_launch_list()
                self._sync_catalog_row_visual(key)
                self._update_counters()
                return

        self._launch_items.append(LaunchItem(name=name, target=target, kind=kind, args=args))
        self._refresh_selected_launch_list()
        self._sync_catalog_row_visual(key)
        self._update_counters()

    def _render_app_catalog(self, reset_scroll: bool = True) -> None:
        self._app_search_job = None
        if self._destroyed:
            return
        self._catalog_row_refs.clear()
        for child in self.app_catalog_scroll.winfo_children():
            child.destroy()

        if self._catalog_loading:
            tk.Label(
                self.app_catalog_scroll,
                text="PC에 설치된 앱·게임 목록을 불러오는 중...",
                font=theme.tk_font(10),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_SECONDARY,
            ).grid(row=0, column=0, pady=24)
            return

        query = self.app_search_var.get().strip().lower()

        # 공통 표시 튜플: (name, kind, target, args, badge_text, badge_color)
        entries: List[tuple[str, str, str, str, str, str]] = []
        if self._app_filter_mode == "games":
            for g in self._installed_games:
                if query and query not in g.name.lower() and query not in g.platform.lower():
                    continue
                size_txt = f" · {format_bytes(g.size_bytes)}" if g.size_bytes > 0 else ""
                p_color = theme.PLATFORM_COLORS.get(g.platform, theme.ACCENT_PURPLE)
                entries.append(
                    (g.name, g.launch_kind, g.launch_target, g.launch_args, f"{g.platform}{size_txt}", p_color)
                )
        else:
            source = self._installed_apps if self._app_filter_mode == "installed" else self._running_apps
            for app in source:
                if (
                    query
                    and query not in app.name.lower()
                    and query not in app.process_name.lower()
                    and query not in app.target.lower()
                ):
                    continue
                is_store = app.category == "store" or app.target.lower().startswith("shell:appsfolder\\")
                kind = "url" if is_store else "app"
                if app.category == "running_window":
                    badge, color = "실행 중", theme.ACCENT_GREEN
                elif is_store:
                    badge, color = "Store 앱", theme.ACCENT_CYAN
                else:
                    badge, color = app.process_name, theme.TEXT_MUTED
                entries.append((app.name, kind, app.target, app.args, badge, color))

        if not entries:
            tk.Label(
                self.app_catalog_scroll,
                text="검색 결과가 없습니다. 다른 이름으로 검색하거나 '직접 파일(.exe) 지정'을 이용해 보세요.",
                font=theme.tk_font(9),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_MUTED,
            ).grid(row=0, column=0, pady=22)
            return

        shown = entries[: self._app_visible_limit]
        for idx, (name, kind, target, args, badge_text, badge_color) in enumerate(shown):
            key = self._item_key(kind, target, args)
            added = self._is_launch_key_added(key)
            base_bg = theme.BG_CARD if idx % 2 == 0 else theme.BG_ROW_ALT
            row_bg = theme.BG_TINT_ACTIVE if added else base_bg

            row = tk.Frame(self.app_catalog_scroll, bg=row_bg, bd=0, highlightthickness=0)
            row.grid(row=idx, column=0, sticky="ew", padx=3, pady=1)
            row.grid_columnconfigure(1, weight=1)

            name_lbl = tk.Label(
                row,
                text=name,
                font=theme.tk_font(9, bold=True),
                bg=row_bg,
                fg=theme.TEXT_PRIMARY,
                anchor="w",
            )
            name_lbl._is_badge = False  # type: ignore[attr-defined]
            name_lbl.grid(row=0, column=0, padx=(10, 6), pady=6, sticky="w")

            sub_lbl = tk.Label(
                row,
                text=badge_text,
                font=theme.tk_font(8),
                bg=theme.BG_SURFACE if self._app_filter_mode == "games" else row_bg,
                fg=theme.TEXT_SECONDARY if self._app_filter_mode == "games" else badge_color,
                padx=6 if self._app_filter_mode == "games" else 2,
                pady=1,
                anchor="w",
            )
            sub_lbl._is_badge = self._app_filter_mode == "games"  # type: ignore[attr-defined]
            sub_lbl.grid(row=0, column=1, sticky="w", pady=6)

            btn = theme.make_flat_button(
                row,
                text="✓ 추가됨" if added else "+ 추가",
                bg=theme.BG_TINT_ACTIVE if added else theme.BG_SURFACE,
                hover_bg=theme.ACCENT_RED if added else theme.BG_HOVER,
                fg=theme.ACCENT_INDICATOR if added else theme.TEXT_PRIMARY,
                border=theme.ACCENT if added else theme.BORDER_CONTROL,
                font_size=9,
                bold=added,
                padx=10,
                pady=3,
                width=9,
                command=lambda n=name, k=kind, t=target, a=args: self._toggle_launch_entry(n, k, t, a),
            )
            btn.grid(row=0, column=2, padx=(6, 8), pady=4, sticky="e")
            self._catalog_row_refs[key] = (row, btn, base_bg)

        if len(entries) > self._app_visible_limit:
            rem = len(entries) - self._app_visible_limit
            more_btn = theme.make_flat_button(
                self.app_catalog_scroll,
                text=f"더 보기 (+{min(rem, self.PAGE_SIZE)}개 / 남은 {rem}개)",
                bg=theme.BG_SURFACE,
                hover_bg=theme.BG_HOVER,
                fg=theme.TEXT_SECONDARY,
                font_size=9,
                bold=False,
                padx=16,
                pady=5,
                command=self._load_more_apps,
            )
            more_btn.grid(row=len(shown), column=0, pady=8)

        if reset_scroll:
            theme.reset_scroll_position(self.app_catalog_scroll)

    def _load_more_apps(self) -> None:
        self._app_visible_limit += self.PAGE_SIZE
        self._render_app_catalog(reset_scroll=False)

    def _refresh_selected_launch_list(self) -> None:
        for child in self.selected_launch_scroll.winfo_children():
            child.destroy()

        if not self._launch_items:
            tk.Label(
                self.selected_launch_scroll,
                text="아직 추가된 실행 항목이 없습니다. 아래 목록에서 원하는 앱·게임의 '+ 추가' 버튼을 눌러보세요.",
                font=theme.tk_font(9),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_MUTED,
            ).grid(row=0, column=0, sticky="w", padx=8, pady=12)
            return

        for idx, item in enumerate(self._launch_items):
            row = tk.Frame(self.selected_launch_scroll, bg=theme.BG_SURFACE, bd=0, highlightthickness=0)
            row.grid(row=idx, column=0, sticky="ew", padx=3, pady=2)
            row.grid_columnconfigure(1, weight=1)

            tk.Label(
                row,
                text=KIND_BADGES.get(item.kind, item.kind),
                font=theme.tk_font(8, bold=True),
                bg=theme.BG_CARD,
                fg=theme.ACCENT_CYAN,
                padx=6,
                pady=2,
            ).grid(row=0, column=0, padx=(8, 8), pady=5)

            subtitle = item.target if item.kind in ("url", "folder") else Path(item.target).name
            tk.Label(
                row,
                text=f"{item.name}  ({subtitle})",
                font=theme.tk_font(9, bold=True),
                bg=theme.BG_SURFACE,
                fg=theme.TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=1, sticky="ew", pady=5)

            theme.make_flat_button(
                row,
                text="제거",
                bg=theme.BG_CARD,
                hover_bg=theme.ACCENT_RED,
                font_size=8,
                bold=False,
                padx=8,
                pady=2,
                command=lambda i=idx: self._remove_launch_item(i),
            ).grid(row=0, column=2, padx=(6, 8), pady=4)

    def _remove_launch_item(self, idx: int) -> None:
        if 0 <= idx < len(self._launch_items):
            removed = self._launch_items.pop(idx)
            key = self._item_key(removed.kind, removed.target, removed.args)
            self._refresh_selected_launch_list()
            self._sync_catalog_row_visual(key)
            self._update_counters()

    # ── 종료 프로세스 렌더링 & 제자리 토글 ────────────────────────────────

    def _is_proc_selected(self, proc_name: str) -> bool:
        low = proc_name.lower()
        return any(p.lower() == low for p in self._terminate_procs)

    def _sync_term_row_visual(self, proc_name: str) -> None:
        ref = self._term_row_refs.get(proc_name.lower())
        if not ref:
            return
        row, btn, base_bg = ref
        selected = self._is_proc_selected(proc_name)
        new_bg = theme.BG_TINT_DANGER if selected else base_bg
        try:
            row.configure(bg=new_bg)
            for child in row.winfo_children():
                if isinstance(child, tk.Label):
                    child.configure(bg=new_bg)
            if selected:
                theme.update_flat_button(btn, "✓ 종료 대상", theme.BG_TINT_DANGER, theme.ACCENT_RED, fg="#F28B82", border=theme.ACCENT_RED)
            else:
                theme.update_flat_button(btn, "+ 종료 추가", theme.BG_SURFACE, theme.BG_HOVER, fg=theme.TEXT_PRIMARY, border=theme.BORDER_CONTROL)
        except Exception:
            pass

    def _toggle_term_proc(self, proc_name: str) -> None:
        clean = proc_name.strip()
        if not clean:
            return
        if not clean.lower().endswith(".exe"):
            clean = f"{clean}.exe"
        low = clean.lower()
        for idx, existing in enumerate(self._terminate_procs):
            if existing.lower() == low:
                self._terminate_procs.pop(idx)
                self._refresh_selected_term_list()
                self._sync_term_row_visual(clean)
                self._update_counters()
                return
        self._terminate_procs.append(clean)
        self._refresh_selected_term_list()
        self._sync_term_row_visual(clean)
        self._update_counters()

    def _render_term_candidates(self, reset_scroll: bool = True) -> None:
        self._term_search_job = None
        if self._destroyed:
            return
        self._term_row_refs.clear()
        for child in self.term_candidates_scroll.winfo_children():
            child.destroy()

        if self._catalog_loading:
            tk.Label(
                self.term_candidates_scroll,
                text="앱 목록을 불러오는 중...",
                font=theme.tk_font(10),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_SECONDARY,
            ).grid(row=0, column=0, pady=20)
            return

        source = self._running_apps if self._term_filter_mode == "running" else self._installed_apps
        query = self.term_search_var.get().strip().lower()

        seen_proc: set[str] = set()
        candidates: List[DetectedApp] = []
        for app in source:
            pname = app.process_name.strip()
            if not pname or pname.lower() in seen_proc:
                continue
            if query and query not in app.name.lower() and query not in pname.lower():
                continue
            seen_proc.add(pname.lower())
            candidates.append(app)

        if not candidates:
            tk.Label(
                self.term_candidates_scroll,
                text="일치하는 앱이 없습니다. 아래 입력란에 프로세스 이름을 직접 입력할 수도 있습니다.",
                font=theme.tk_font(9),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_MUTED,
            ).grid(row=0, column=0, pady=20)
            return

        shown = candidates[: self._term_visible_limit]
        for idx, app in enumerate(shown):
            selected = self._is_proc_selected(app.process_name)
            base_bg = theme.BG_CARD if idx % 2 == 0 else theme.BG_ROW_ALT
            row_bg = theme.BG_TINT_DANGER if selected else base_bg

            row = tk.Frame(self.term_candidates_scroll, bg=row_bg, bd=0, highlightthickness=0)
            row.grid(row=idx, column=0, sticky="ew", padx=3, pady=1)
            row.grid_columnconfigure(1, weight=1)

            tk.Label(
                row,
                text=app.name,
                font=theme.tk_font(9, bold=True),
                bg=row_bg,
                fg=theme.TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=0, padx=(10, 6), pady=6, sticky="w")

            status_suffix = " · 창 열림" if app.category == "running_window" else ""
            tk.Label(
                row,
                text=f"({app.process_name}{status_suffix})",
                font=theme.tk_font(8),
                bg=row_bg,
                fg=theme.TEXT_SECONDARY if app.category == "running_window" else theme.TEXT_MUTED,
                anchor="w",
            ).grid(row=0, column=1, sticky="w", pady=6)

            btn = theme.make_flat_button(
                row,
                text="✓ 종료 대상" if selected else "+ 종료 추가",
                bg=theme.BG_TINT_DANGER if selected else theme.BG_SURFACE,
                hover_bg=theme.ACCENT_RED if selected else theme.BG_HOVER,
                fg="#F28B82" if selected else theme.TEXT_PRIMARY,
                border=theme.ACCENT_RED if selected else theme.BORDER_CONTROL,
                font_size=9,
                bold=selected,
                padx=10,
                pady=3,
                width=10,
                command=lambda p=app.process_name: self._toggle_term_proc(p),
            )
            btn.grid(row=0, column=2, padx=(6, 8), pady=4, sticky="e")
            self._term_row_refs[app.process_name.lower()] = (row, btn, base_bg)

        if len(candidates) > self._term_visible_limit:
            rem = len(candidates) - self._term_visible_limit
            theme.make_flat_button(
                self.term_candidates_scroll,
                text=f"더 보기 (+{min(rem, self.PAGE_SIZE)}개 / 남은 {rem}개)",
                bg=theme.BG_SURFACE,
                hover_bg=theme.BG_HOVER,
                fg=theme.TEXT_SECONDARY,
                font_size=9,
                bold=False,
                padx=16,
                pady=5,
                command=self._load_more_terms,
            ).grid(row=len(shown), column=0, pady=8)

        if reset_scroll:
            theme.reset_scroll_position(self.term_candidates_scroll)

    def _load_more_terms(self) -> None:
        self._term_visible_limit += self.PAGE_SIZE
        self._render_term_candidates(reset_scroll=False)

    def _refresh_selected_term_list(self) -> None:
        for child in self.selected_term_scroll.winfo_children():
            child.destroy()

        if not self._terminate_procs:
            tk.Label(
                self.selected_term_scroll,
                text="종료할 앱이 지정되지 않았습니다 (선택 사항).",
                font=theme.tk_font(9),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_MUTED,
            ).grid(row=0, column=0, sticky="w", padx=8, pady=12)
            return

        for idx, proc in enumerate(self._terminate_procs):
            row = tk.Frame(self.selected_term_scroll, bg=theme.BG_SURFACE, bd=0, highlightthickness=0)
            row.grid(row=idx, column=0, sticky="ew", padx=3, pady=2)
            row.grid_columnconfigure(0, weight=1)

            tk.Label(
                row,
                text=proc,
                font=theme.tk_font(9, bold=True),
                bg=theme.BG_SURFACE,
                fg=theme.TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=0, sticky="ew", padx=10, pady=5)

            theme.make_flat_button(
                row,
                text="제거",
                bg=theme.BG_CARD,
                hover_bg=theme.ACCENT_RED,
                font_size=8,
                bold=False,
                padx=8,
                pady=2,
                command=lambda p=proc: self._toggle_term_proc(p),
            ).grid(row=0, column=1, padx=(6, 8), pady=4)

    # ── 이벤트 핸들러 ────────────────────────────────────────────────────

    def _select_color(self, hex_color: str) -> None:
        self._selected_color = hex_color
        for code, btn in self._color_buttons.items():
            btn.configure(border_color="#FFFFFF" if code == hex_color else code)

    def _on_main_tab_changed(self, value: str) -> None:
        if value.startswith("실행"):
            self.term_section.grid_forget()
            self.launch_section.grid(row=0, column=0, sticky="nsew")
        else:
            self.launch_section.grid_forget()
            self.term_section.grid(row=0, column=0, sticky="nsew")

    def _on_add_source_changed(self, value: str) -> None:
        self.app_picker_pane.grid_forget()
        self.url_folder_pane.grid_forget()
        self.manual_exe_pane.grid_forget()
        if value.startswith("설치된"):
            self.app_picker_pane.grid(row=0, column=0, sticky="nsew")
        elif value.startswith("웹"):
            self.url_folder_pane.grid(row=0, column=0, sticky="nsew")
        else:
            self.manual_exe_pane.grid(row=0, column=0, sticky="nsew")

    def _on_app_filter_changed(self, value: str) -> None:
        if value == "설치된 게임":
            self._app_filter_mode = "games"
        elif value == "현재 실행 중":
            self._app_filter_mode = "running"
        else:
            self._app_filter_mode = "installed"
        self._app_visible_limit = self.PAGE_SIZE
        self._render_app_catalog()

    def _on_term_filter_changed(self, value: str) -> None:
        self._term_filter_mode = "running" if value == "실행 중인 앱" else "installed"
        self._term_visible_limit = self.PAGE_SIZE
        self._render_term_candidates()

    def _quick_add_item(self, item: LaunchItem) -> None:
        if any(i.target.lower() == item.target.lower() and i.kind == item.kind for i in self._launch_items):
            return
        self._launch_items.append(item)
        self._refresh_selected_launch_list()
        self._update_counters()

    def _add_custom_url(self) -> None:
        url = self.url_target_entry.get().strip()
        if not url:
            messagebox.showwarning("입력 확인", "열 웹 주소를 입력해 주세요.", parent=self)
            return
        if not url.lower().startswith(("http://", "https://", "steam://")):
            url = f"https://{url}"
        name = self.url_name_entry.get().strip() or url.replace("https://", "").replace("http://", "").split("/")[0]
        self._quick_add_item(LaunchItem(name=name, target=url, kind="url"))
        self.url_name_entry.delete(0, "end")
        self.url_target_entry.delete(0, "end")

    def _pick_and_add_folder(self) -> None:
        folder = filedialog.askdirectory(parent=self, title="모드 전환 시 열 폴더 선택")
        if not folder:
            return
        p = Path(folder)
        self._quick_add_item(LaunchItem(name=p.name or str(p), target=str(p), kind="folder"))

    def _browse_manual_exe(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self,
            title="실행할 프로그램 선택",
            filetypes=[("실행 파일", "*.exe;*.bat;*.cmd;*.lnk"), ("모든 파일", "*.*")],
        )
        if selected:
            self.manual_path_entry.delete(0, "end")
            self.manual_path_entry.insert(0, selected)
            if not self.manual_name_entry.get().strip():
                self.manual_name_entry.insert(0, Path(selected).stem)

    def _add_manual_exe(self) -> None:
        path_str = self.manual_path_entry.get().strip()
        if not path_str:
            messagebox.showwarning("입력 확인", "실행 파일 경로를 선택하거나 입력해 주세요.", parent=self)
            return
        name = self.manual_name_entry.get().strip() or Path(path_str).stem
        args = self.manual_args_entry.get().strip()
        self._launch_items.append(LaunchItem(name=name, target=path_str, kind="app", args=args))
        self.manual_name_entry.delete(0, "end")
        self.manual_path_entry.delete(0, "end")
        self.manual_args_entry.delete(0, "end")
        self._refresh_selected_launch_list()
        self._update_counters()

    def _add_manual_proc(self) -> None:
        proc = self.manual_proc_entry.get().strip()
        if not proc:
            return
        if not proc.lower().endswith(".exe"):
            proc = f"{proc}.exe"
        if not self._is_proc_selected(proc):
            self._terminate_procs.append(proc)
        self.manual_proc_entry.delete(0, "end")
        self._refresh_selected_term_list()
        self._sync_term_row_visual(proc)
        self._update_counters()

    def _update_counters(self) -> None:
        self.launch_count_lbl.configure(text=f"이 모드에서 실행할 항목 ({len(self._launch_items)})")
        self.term_count_lbl.configure(text=f"모드 전환 시 종료할 앱 ({len(self._terminate_procs)})")
        self.summary_lbl.configure(
            text=f"현재 구성: 실행 항목 {len(self._launch_items)}개 · 종료 앱 {len(self._terminate_procs)}개"
        )

    def _handle_save(self) -> None:
        name = self.name_entry.get().strip()
        if not name:
            messagebox.showwarning("입력 확인", "모드 이름을 입력해 주세요.", parent=self)
            return

        mode_id = self.editing_mode.id if self.editing_mode else f"mode_{uuid.uuid4().hex[:8]}"
        updated = ModeConfig(
            id=mode_id,
            name=name,
            description=self.desc_entry.get().strip(),
            accent_color=self._selected_color,
            launch_items=list(self._launch_items),
            terminate_processes=list(self._terminate_procs),
        )
        self.on_save(updated)
        self._close()
