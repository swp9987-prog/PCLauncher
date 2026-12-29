"""범용 앱 · 게임 카테고리 라이브러리 뷰 (모드 전환 하위 분류, 위젯 풀 재사용으로 무깜빡임 전환)."""

from __future__ import annotations

import os
import threading
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, Dict, List

import customtkinter as ctk

from pclauncher.app_catalog import (
    AppCatalogManager,
    DEFAULT_CATEGORIES,
    LibraryEntry,
    category_color,
    classify_app_category,
)
from pclauncher.mode_manager import LaunchItem, ModeConfig, ModeManager
from pclauncher.storage_optimizer import reveal_in_explorer
from pclauncher.ui import theme
from pclauncher.utils import format_bytes


class AddCustomAppDialog(ctk.CTkToplevel):
    """라이브러리에 포터블 .exe / 바로가기 / URL을 직접 추가하는 모달 대화상자."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        categories: List[str],
        default_category: str,
        on_submit: Callable[[str, str, str, str], None],
    ) -> None:
        super().__init__(master)
        self.on_submit = on_submit
        self._categories = list(categories)

        self.title("라이브러리에 앱 직접 추가")
        self.geometry("540x360")
        self.resizable(False, False)
        self.configure(fg_color=theme.BG_WINDOW)
        self.transient(master.winfo_toplevel())
        self.grab_set()

        self._build_ui(default_category)
        self.after(20, self._center_on_parent)
        self.after(10, lambda: theme.apply_win11_titlebar(self, theme.BG_WINDOW))

    def _center_on_parent(self) -> None:
        try:
            self.update_idletasks()
            parent = self.master.winfo_toplevel()
            px = parent.winfo_x() + (parent.winfo_width() - self.winfo_width()) // 2
            py = parent.winfo_y() + (parent.winfo_height() - self.winfo_height()) // 2
            self.geometry(f"+{max(0, px)}+{max(0, py)}")
        except Exception:
            pass

    def _build_ui(self, default_category: str) -> None:
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self,
            text="라이브러리에 앱 직접 추가",
            font=theme.font(17, bold=True),
            text_color=theme.TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w", padx=20, pady=(16, 4))

        ctk.CTkLabel(
            self,
            text="포터블 프로그램(.exe), 바로가기(.lnk), 또는 웹 주소를 등록하면 재스캔 후에도 유지됩니다.",
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
        ).grid(row=1, column=0, sticky="w", padx=20, pady=(0, 12))

        form = ctk.CTkFrame(
            self, fg_color=theme.BG_CARD, corner_radius=12, border_width=1, border_color=theme.BORDER_SUBTLE
        )
        form.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 14))
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="파일 / URL *", font=theme.font(12, bold=True), text_color=theme.TEXT_SECONDARY).grid(
            row=0, column=0, sticky="w", padx=(14, 10), pady=(14, 6)
        )
        self.target_entry = ctk.CTkEntry(
            form,
            placeholder_text="실행 파일(.exe / .lnk) 경로 또는 https://...",
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_SUBTLE,
        )
        self.target_entry.grid(row=0, column=1, sticky="ew", pady=(14, 6))

        ctk.CTkButton(
            form,
            text="파일 찾기",
            width=82,
            height=30,
            font=theme.font(11, bold=True),
            fg_color=theme.BG_HOVER,
            hover_color=theme.ACCENT_BLUE,
            command=self._browse_file,
        ).grid(row=0, column=2, padx=(6, 14), pady=(14, 6))

        ctk.CTkLabel(form, text="표시 이름 *", font=theme.font(12), text_color=theme.TEXT_SECONDARY).grid(
            row=1, column=0, sticky="w", padx=(14, 10), pady=6
        )
        self.name_entry = ctk.CTkEntry(
            form,
            placeholder_text="예: 포터블 편집기, 내 도구",
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_SUBTLE,
        )
        self.name_entry.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(0, 14), pady=6)

        ctk.CTkLabel(form, text="카테고리", font=theme.font(12), text_color=theme.TEXT_SECONDARY).grid(
            row=2, column=0, sticky="w", padx=(14, 10), pady=6
        )
        self.cat_menu = ctk.CTkOptionMenu(
            form,
            values=self._categories,
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            button_color=theme.ACCENT_BLUE,
            button_hover_color=theme.ACCENT_BLUE_HOVER,
        )
        initial_cat = default_category if default_category in self._categories else self._categories[-1]
        self.cat_menu.set(initial_cat)
        self.cat_menu.grid(row=2, column=1, columnspan=2, sticky="ew", padx=(0, 14), pady=6)

        ctk.CTkLabel(form, text="실행 인자", font=theme.font(12), text_color=theme.TEXT_SECONDARY).grid(
            row=3, column=0, sticky="w", padx=(14, 10), pady=(6, 14)
        )
        self.args_entry = ctk.CTkEntry(
            form,
            placeholder_text="선택 사항 (필요한 경우에만 입력)",
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_SUBTLE,
        )
        self.args_entry.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(0, 14), pady=(6, 14))

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="ew", padx=20, pady=(0, 16))

        ctk.CTkButton(
            footer,
            text="추가",
            width=96,
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color="#FFFFFF",
            command=self._handle_submit,
        ).pack(side="right")

        ctk.CTkButton(
            footer,
            text="취소",
            width=80,
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self.destroy,
        ).pack(side="right", padx=(0, 6))

    def _browse_file(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self,
            title="라이브러리에 추가할 프로그램 선택",
            filetypes=[("실행 파일", "*.exe;*.lnk;*.bat;*.cmd"), ("모든 파일", "*.*")],
        )
        if not selected:
            return
        self.target_entry.delete(0, "end")
        self.target_entry.insert(0, selected)
        stem = Path(selected).stem
        if not self.name_entry.get().strip() and stem:
            self.name_entry.insert(0, stem)
        guessed = classify_app_category(stem, selected)
        if guessed in self._categories and guessed != "기타":
            self.cat_menu.set(guessed)

    def _handle_submit(self) -> None:
        target = self.target_entry.get().strip()
        if not target:
            messagebox.showwarning("입력 확인", "실행 파일 경로 또는 URL을 입력해 주세요.", parent=self)
            return
        name = self.name_entry.get().strip() or Path(target).stem or target
        category = self.cat_menu.get()
        args = self.args_entry.get().strip()
        self.on_submit(name, target, category, args)
        self.destroy()


_GAME_GROUP_ORDER = (
    "Steam",
    "Riot Games",
    "Battle.net",
    "Epic Games",
    "Nexon",
    "Microsoft Store",
    "런처 · 기타",
)


def _game_group_name(entry: LibraryEntry) -> str:
    """게임 카테고리 항목의 플랫폼 그룹 이름을 반환합니다."""
    if entry.platform:
        return entry.platform
    if entry.is_store:
        return "Microsoft Store"
    return "런처 · 기타"


@dataclass
class _GroupHeaderSlot:
    """재사용 가능한 플랫폼 그룹 헤더 슬롯 (접기/펼치기 지원)."""

    frame: tk.Frame
    toggle_lbl: tk.Label
    title_lbl: tk.Label
    meta_lbl: tk.Label
    group_name: str = ""
    visible: bool = False
    grid_row: int = -1


@dataclass
class _RowSlot:
    """재사용 가능한 라이브러리 행 위젯 묶음 (카테고리 전환 시 HWND 생성·파괴 제거)."""

    frame: tk.Frame
    badge_lbl: tk.Label
    name_lbl: tk.Label
    sub_lbl: tk.Label
    launch_btn: tk.Button
    mode_btn: tk.Button
    cat_btn: tk.Button
    folder_btn: tk.Button
    entry: LibraryEntry | None = None
    visible: bool = False
    grid_row: int = -1


class LibraryView(ctk.CTkFrame):
    """설치된 모든 앱과 게임을 카테고리별로 묶어 확인·실행·모드 등록·재분류하는 통합 라이브러리."""

    PAGE_SIZE = 35

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        mode_manager: ModeManager,
        catalog_manager: AppCatalogManager,
        on_modes_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color=theme.BG_WINDOW, corner_radius=0)
        self.mode_manager = mode_manager
        self.catalog_manager = catalog_manager
        self.on_modes_changed = on_modes_changed

        self._destroyed = False
        self._scanning = False
        self._entries: List[LibraryEntry] = []
        self._selected_category = "전체"
        self._selected_platform = "전체"
        self._visible_limit = self.PAGE_SIZE
        self._search_job: str | None = None

        self._cat_btn_refs: Dict[str, tk.Button] = {}
        self._cat_del_btn: tk.Button | None = None
        self._cat_bar_signature: tuple[str, ...] = ()

        # 무깜빡임 전환을 위한 고정 위젯 풀
        self._row_pool: List[_RowSlot] = []
        self._header_pool: List[_GroupHeaderSlot] = []
        self._collapsed_groups: set[str] = set()
        self._slot_by_key: Dict[str, _RowSlot] = {}
        self._empty_lbl: tk.Label | None = None
        self._more_btn: tk.Button | None = None
        self._target_mode_id: str = ""

        self._build_ui()
        self.sync_mode_options()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # 1) 상단 컨트롤 바 (모노톤 네이티브 툴바 스타일)
        ctrl = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        ctrl.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctrl.grid_columnconfigure(0, weight=1)

        top_row = ctk.CTkFrame(ctrl, fg_color="transparent")
        top_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(9, 4))
        top_row.grid_columnconfigure(0, weight=1)

        self.search_var = ctk.StringVar(value="")
        self.search_var.trace_add("write", self._schedule_search)

        ctk.CTkEntry(
            top_row,
            textvariable=self.search_var,
            placeholder_text="앱 · 게임 검색",
            font=theme.font(12),
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            fg_color=theme.BG_SURFACE,
            border_color=theme.BORDER_CONTROL,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkLabel(
            top_row, text="등록 대상", font=theme.font(11), text_color=theme.TEXT_MUTED
        ).grid(row=0, column=1, padx=(0, 6))

        self.target_mode_menu = ctk.CTkOptionMenu(
            top_row,
            values=["게임 모드"],
            width=126,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11, bold=True),
            fg_color=theme.BG_SURFACE,
            button_color=theme.BG_HOVER,
            button_hover_color="#3D3D3D",
            text_color=theme.TEXT_PRIMARY,
            command=self._on_target_mode_changed,
        )
        self.target_mode_menu.grid(row=0, column=2, padx=(0, 8))

        ctk.CTkButton(
            top_row,
            text="+ 앱 추가",
            width=80,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11, bold=True),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._open_add_app_dialog,
        ).grid(row=0, column=3, padx=(0, 6))

        ctk.CTkButton(
            top_row,
            text="+ 카테고리",
            width=86,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._prompt_add_category,
        ).grid(row=0, column=4, padx=(0, 6))

        self.rescan_btn = ctk.CTkButton(
            top_row,
            text="다시 스캔",
            width=76,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=lambda: self.scan_library(force_refresh=True),
        )
        self.rescan_btn.grid(row=0, column=5)

        self.status_lbl = ctk.CTkLabel(
            ctrl,
            text="불러오는 중...",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        self.status_lbl.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

        # 2) 카테고리 필터 바 (제자리 갱신)
        self.cat_bar = tk.Frame(self, bg=theme.BG_WINDOW, bd=0, highlightthickness=0)
        self.cat_bar.grid(row=1, column=0, sticky="ew", pady=(0, 4))

        # 3) 게임 플랫폼 하위 필터 바 ('게임' 카테고리 선택 시에만 표시)
        self.platform_bar = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
            height=38,
        )
        self.platform_bar.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            self.platform_bar,
            text="플랫폼",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
        ).grid(row=0, column=0, padx=(12, 8), pady=5, sticky="w")

        self.platform_seg = ctk.CTkSegmentedButton(
            self.platform_bar,
            values=["전체", "Steam", "Riot Games", "Battle.net", "Epic Games", "Nexon"],
            height=26,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            selected_color=theme.BG_HOVER,
            selected_hover_color="#3D3D3D",
            unselected_color=theme.BG_SURFACE,
            text_color=theme.TEXT_PRIMARY,
            command=self._on_platform_changed,
        )
        self.platform_seg.set("전체")
        self.platform_seg.grid(row=0, column=1, padx=(0, 12), pady=5, sticky="w")

        self.game_size_lbl = ctk.CTkLabel(
            self.platform_bar, text="", font=theme.font(11), text_color=theme.TEXT_MUTED
        )
        self.game_size_lbl.grid(row=0, column=2, padx=(0, 12), pady=5, sticky="e")

        # 4) 경량 고속 스크롤 리스트 + 단일 고정 바디
        self.list_scroll = ctk.CTkScrollableFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
            scrollbar_button_color=theme.BG_SURFACE,
            scrollbar_button_hover_color=theme.BG_HOVER,
        )
        self.list_scroll.grid(row=3, column=0, sticky="nsew")
        self.list_scroll.grid_columnconfigure(0, weight=1)
        theme.tune_scrollable_frame(self.list_scroll, increment=3)

        self._list_body = tk.Frame(self.list_scroll, bg=theme.BG_CARD, bd=0, highlightthickness=0)
        self._list_body.grid(row=0, column=0, sticky="nsew")
        self._list_body.grid_columnconfigure(0, weight=1)

        self._empty_lbl = tk.Label(
            self._list_body,
            text="이 카테고리에 표시할 앱·게임이 없습니다.",
            font=theme.tk_font(10),
            bg=theme.BG_CARD,
            fg=theme.TEXT_MUTED,
        )
        self._more_btn = theme.make_flat_button(
            self._list_body,
            text="더 보기",
            bg=theme.BG_SURFACE,
            hover_bg=theme.BG_HOVER,
            fg=theme.TEXT_SECONDARY,
            font_size=9,
            bold=False,
            padx=16,
            pady=5,
            command=self._load_more,
        )

    def stop(self) -> None:
        self._destroyed = True
        if self._search_job is not None:
            try:
                self.after_cancel(self._search_job)
            except Exception:
                pass

    def sync_mode_options(self) -> None:
        """ModeManager의 모드 목록을 '빠른 등록 대상' 드롭다운에 동기화합니다."""
        modes = self.mode_manager.modes
        if not modes:
            self._target_mode_id = ""
            self.target_mode_menu.configure(values=["모드 없음"])
            self.target_mode_menu.set("모드 없음")
            return

        names = [m.name for m in modes]
        self.target_mode_menu.configure(values=names)

        current = self.mode_manager.get_mode(self._target_mode_id)
        if current is None:
            current = self.mode_manager.get_mode("game_mode") or modes[0]
            self._target_mode_id = current.id
        self.target_mode_menu.set(current.name)

    def _get_target_mode(self) -> ModeConfig | None:
        mode = self.mode_manager.get_mode(self._target_mode_id)
        if mode is None and self.mode_manager.modes:
            mode = self.mode_manager.modes[0]
            self._target_mode_id = mode.id
        return mode

    def _on_target_mode_changed(self, selected_name: str) -> None:
        match = next((m for m in self.mode_manager.modes if m.name == selected_name), None)
        if match:
            self._target_mode_id = match.id
            self._refresh_mode_buttons_inplace()

    def scan_library(self, force_refresh: bool = False) -> None:
        if self._scanning or self._destroyed:
            return
        self._scanning = True
        self.rescan_btn.configure(state="disabled")
        self.status_lbl.configure(text="설치된 앱과 게임 플랫폼을 스캔해 카테고리별로 묶는 중...")

        def worker() -> None:
            entries = self.catalog_manager.build_entries(force_refresh=force_refresh)
            if not self._destroyed:
                try:
                    self.after(0, lambda es=entries: self._on_scan_done(es))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_scan_done(self, entries: List[LibraryEntry]) -> None:
        self._scanning = False
        self._entries = entries
        self.rescan_btn.configure(state="normal")
        self._visible_limit = self.PAGE_SIZE

        game_cnt = sum(1 for e in entries if e.category == "게임")
        store_cnt = sum(1 for e in entries if e.is_store)
        cat_cnt = len({e.category for e in entries})
        self.status_lbl.configure(
            text=(
                f"총 {len(entries)}개 항목 ({cat_cnt}개 카테고리 · 게임 {game_cnt}개 · Store 앱 {store_cnt}개) — "
                f"없는 앱은 '+ 앱 추가'로 직접 등록할 수 있습니다"
            )
        )
        self._render_category_bar()
        self._update_platform_bar_visibility()
        self._render_entries(reset_scroll=True)

    # ── 상단 카테고리 바 (제자리 갱신) ───────────────────────────────────

    def _render_category_bar(self, force_rebuild: bool = False) -> None:
        counts: Dict[str, int] = {}
        for e in self._entries:
            counts[e.category] = counts.get(e.category, 0) + 1

        all_cats = ["전체"] + self.catalog_manager.get_all_categories()
        if self._selected_category not in all_cats:
            self._selected_category = "전체"

        signature = tuple(all_cats)
        need_rebuild = force_rebuild or signature != self._cat_bar_signature or not self._cat_btn_refs

        per_row = 6
        if need_rebuild:
            for child in self.cat_bar.winfo_children():
                child.destroy()
            self._cat_btn_refs.clear()
            self._cat_del_btn = None
            self._cat_bar_signature = signature

            row_frames: List[tk.Frame] = []
            for idx, cat in enumerate(all_cats):
                r_idx = idx // per_row
                while len(row_frames) <= r_idx:
                    rf = tk.Frame(self.cat_bar, bg=theme.BG_WINDOW, bd=0, highlightthickness=0)
                    rf.pack(anchor="w", fill="x", pady=(0, 6))
                    row_frames.append(rf)

                btn = theme.make_flat_button(
                    row_frames[r_idx],
                    text="",
                    bg=theme.BG_CARD,
                    hover_bg=theme.BG_HOVER,
                    fg=theme.TEXT_SECONDARY,
                    font_size=9,
                    bold=False,
                    padx=10,
                    pady=4,
                    command=lambda c=cat: self._select_category(c),
                )
                btn.pack(side="left", padx=(0, 6))
                self._cat_btn_refs[cat] = btn

            last_row = row_frames[-1] if row_frames else self.cat_bar
            self._cat_del_btn = theme.make_flat_button(
                last_row,
                text="",
                bg=theme.BG_SURFACE,
                hover_bg=theme.ACCENT_RED,
                fg=theme.TEXT_SECONDARY,
                font_size=8,
                bold=False,
                padx=8,
                pady=4,
                command=lambda: self._delete_custom_category(self._selected_category),
            )

        for cat in all_cats:
            btn = self._cat_btn_refs.get(cat)
            if not btn:
                continue
            cnt = len(self._entries) if cat == "전체" else counts.get(cat, 0)
            is_sel = cat == self._selected_category
            bg = theme.BG_TINT_ACTIVE if is_sel else theme.BG_CARD
            hover = "#243447" if is_sel else theme.BG_HOVER
            fg = theme.ACCENT_INDICATOR if is_sel else theme.TEXT_SECONDARY
            border = theme.ACCENT if is_sel else theme.BORDER_SUBTLE
            btn.configure(font=theme.tk_font(9, bold=is_sel))
            theme.update_flat_button(btn, f"{cat} ({cnt})", bg, hover, fg=fg, border=border)

        if self._cat_del_btn is not None:
            if self._selected_category in self.catalog_manager.custom_categories:
                self._cat_del_btn.configure(text=f"'{self._selected_category}' 삭제")
                self._cat_del_btn.pack(side="left", padx=(4, 0))
            else:
                self._cat_del_btn.pack_forget()

    def _select_category(self, category: str) -> None:
        self._selected_category = category
        self._visible_limit = self.PAGE_SIZE
        if category != "게임":
            self._selected_platform = "전체"
            self.platform_seg.set("전체")
        # LibraryView 전체 단위로 잠금 -> 레이아웃(platform_bar 포함) & 목록 갱신 -> 일괄 지우기/재그리기
        with theme.freeze_redraw(self):
            self._render_category_bar()
            self._update_platform_bar_visibility()
            self._render_entries(reset_scroll=True, use_freeze=False)

    def _update_platform_bar_visibility(self) -> None:
        if self._selected_category == "게임":
            known_size = sum(e.size_bytes for e in self._entries if e.category == "게임")
            self.game_size_lbl.configure(
                text=f"확인된 게임 용량 {format_bytes(known_size)}" if known_size > 0 else ""
            )
            self.platform_bar.grid(row=2, column=0, sticky="ew", pady=(0, 8))
            self.platform_bar.tkraise()
        else:
            self.platform_bar.grid_forget()

    def _on_platform_changed(self, platform: str) -> None:
        self._selected_platform = platform
        self._visible_limit = self.PAGE_SIZE
        self._render_entries(reset_scroll=True)

    def _schedule_search(self, *_args: object) -> None:
        if self._search_job is not None:
            try:
                self.after_cancel(self._search_job)
            except Exception:
                pass
        self._visible_limit = self.PAGE_SIZE
        self._search_job = self.after(150, lambda: self._render_entries(reset_scroll=True))

    # ── 고정 위젯 풀 생성 및 무깜빡임 바인딩 ─────────────────────────────

    def _ensure_header_pool_size(self, needed: int) -> None:
        """플랫폼 그룹 헤더 슬롯을 필요 수만큼만 생성해 풀에 보관합니다."""
        while len(self._header_pool) < needed:
            hdr = tk.Frame(self._list_body, bg=theme.BG_WINDOW, bd=0, highlightthickness=0, cursor="hand2")
            hdr.grid_columnconfigure(1, weight=1)

            toggle_lbl = tk.Label(
                hdr,
                text="▾",
                font=theme.tk_font(9, bold=True),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_SECONDARY,
                cursor="hand2",
            )
            toggle_lbl.grid(row=0, column=0, padx=(10, 4), pady=5, sticky="w")

            title_lbl = tk.Label(
                hdr,
                text="",
                font=theme.tk_font(9, bold=True),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_PRIMARY,
                anchor="w",
                cursor="hand2",
            )
            title_lbl.grid(row=0, column=1, pady=5, sticky="w")

            meta_lbl = tk.Label(
                hdr,
                text="",
                font=theme.tk_font(8),
                bg=theme.BG_WINDOW,
                fg=theme.TEXT_MUTED,
                anchor="e",
                cursor="hand2",
            )
            meta_lbl.grid(row=0, column=2, padx=(8, 12), pady=5, sticky="e")

            tk.Frame(hdr, height=1, bg=theme.BORDER_SUBTLE, bd=0, highlightthickness=0).grid(
                row=1, column=0, columnspan=3, sticky="ew"
            )

            h_slot = _GroupHeaderSlot(
                frame=hdr,
                toggle_lbl=toggle_lbl,
                title_lbl=title_lbl,
                meta_lbl=meta_lbl,
            )

            def _on_click(_e: tk.Event, s: _GroupHeaderSlot = h_slot) -> None:
                if s.group_name:
                    self._toggle_group_collapse(s.group_name)

            for w in (hdr, toggle_lbl, title_lbl, meta_lbl):
                w.bind("<Button-1>", _on_click, add="+")

            self._header_pool.append(h_slot)

    def _toggle_group_collapse(self, group_name: str) -> None:
        if group_name in self._collapsed_groups:
            self._collapsed_groups.remove(group_name)
        else:
            self._collapsed_groups.add(group_name)
        self._render_entries(reset_scroll=False)

    def _ensure_pool_size(self, needed: int) -> None:
        """필요한 개수만큼 행 위젯 슬롯을 한 번만 생성해 풀에 보관합니다."""
        while len(self._row_pool) < needed:
            idx = len(self._row_pool)
            row_bg = theme.BG_CARD if idx % 2 == 0 else theme.BG_ROW_ALT
            row = tk.Frame(self._list_body, bg=row_bg, bd=0, highlightthickness=0)
            row.grid_columnconfigure(1, weight=1)

            badge_lbl = tk.Label(
                row,
                text="",
                font=theme.tk_font(8),
                bg=theme.BG_SURFACE,
                fg=theme.TEXT_SECONDARY,
                width=12,
                pady=2,
            )
            badge_lbl.grid(row=0, column=0, rowspan=2, padx=(10, 10), pady=6, sticky="w")

            name_lbl = tk.Label(
                row,
                text="",
                font=theme.tk_font(9, bold=True),
                bg=row_bg,
                fg=theme.TEXT_PRIMARY,
                anchor="w",
            )
            name_lbl.grid(row=0, column=1, sticky="ew", pady=(5, 0))

            sub_lbl = tk.Label(
                row,
                text="",
                font=theme.tk_font(8),
                bg=row_bg,
                fg=theme.TEXT_MUTED,
                anchor="w",
            )
            sub_lbl.grid(row=1, column=1, sticky="ew", pady=(0, 5))

            slot = _RowSlot(
                frame=row,
                badge_lbl=badge_lbl,
                name_lbl=name_lbl,
                sub_lbl=sub_lbl,
                launch_btn=theme.make_flat_button(
                    row,
                    text="실행",
                    bg=theme.BG_SURFACE,
                    hover_bg=theme.ACCENT,
                    fg=theme.TEXT_PRIMARY,
                    border=theme.BORDER_CONTROL,
                    font_size=8,
                    bold=False,
                    padx=10,
                    pady=3,
                    command=lambda: None,
                ),
                mode_btn=theme.make_flat_button(
                    row,
                    text="+ 모드",
                    bg=theme.BG_SURFACE,
                    hover_bg=theme.BG_HOVER,
                    fg=theme.TEXT_SECONDARY,
                    border=theme.BORDER_CONTROL,
                    font_size=8,
                    bold=False,
                    padx=9,
                    pady=3,
                    width=12,
                    command=lambda: None,
                ),
                cat_btn=theme.make_flat_button(
                    row,
                    text="분류 ▾",
                    bg=theme.BG_SURFACE,
                    hover_bg=theme.BG_HOVER,
                    fg=theme.TEXT_SECONDARY,
                    border=theme.BORDER_CONTROL,
                    font_size=8,
                    bold=False,
                    padx=8,
                    pady=3,
                    command=lambda: None,
                ),
                folder_btn=theme.make_flat_button(
                    row,
                    text="폴더",
                    bg=theme.BG_SURFACE,
                    hover_bg=theme.BG_HOVER,
                    fg=theme.TEXT_SECONDARY,
                    border=theme.BORDER_CONTROL,
                    font_size=8,
                    bold=False,
                    padx=7,
                    pady=3,
                    command=lambda: None,
                ),
            )
            slot.launch_btn.configure(command=lambda s=slot: s.entry and self._launch_entry(s.entry))
            slot.mode_btn.configure(command=lambda s=slot: s.entry and self._toggle_in_target_mode(s.entry))
            slot.cat_btn.configure(
                command=lambda s=slot: s.entry and self._open_category_menu(s.entry, s.cat_btn)
            )
            slot.folder_btn.configure(
                command=lambda s=slot: s.entry and self._open_install_dir(s.entry.install_dir)
            )

            slot.launch_btn.grid(row=0, column=2, rowspan=2, padx=(6, 5), pady=5)
            slot.mode_btn.grid(row=0, column=3, rowspan=2, padx=(0, 5), pady=5)
            slot.cat_btn.grid(row=0, column=4, rowspan=2, padx=(0, 5), pady=5)
            slot.folder_btn.grid(row=0, column=5, rowspan=2, padx=(0, 10), pady=5)

            self._row_pool.append(slot)

    def _bind_slot(self, slot: _RowSlot, idx: int, entry: LibraryEntry, mode_label: str) -> None:
        slot.entry = entry
        badge_text = entry.platform if (entry.is_game and entry.platform) else entry.category
        size_part = f"{format_bytes(entry.size_bytes)} · " if entry.size_bytes > 0 else ""
        sub_info = f"{entry.category} · {size_part}{entry.sub_tag}"

        slot.badge_lbl.configure(text=badge_text, bg=theme.BG_SURFACE, fg=theme.TEXT_SECONDARY)
        slot.name_lbl.configure(text=entry.name)
        slot.sub_lbl.configure(text=sub_info)

        in_mode = self._is_in_target_mode(entry)
        if in_mode:
            theme.update_flat_button(
                slot.mode_btn, f"✓ {mode_label}", theme.BG_TINT_ACTIVE, theme.ACCENT_RED, fg=theme.ACCENT_INDICATOR, border=theme.ACCENT
            )
        else:
            theme.update_flat_button(
                slot.mode_btn, f"+ {mode_label}", theme.BG_SURFACE, theme.BG_HOVER, fg=theme.TEXT_SECONDARY, border=theme.BORDER_CONTROL
            )

        has_dir = bool(entry.install_dir and Path(entry.install_dir).exists())
        if has_dir:
            slot.folder_btn.grid(row=0, column=5, rowspan=2, padx=(0, 10), pady=5)
        else:
            slot.folder_btn.grid_forget()

        if not slot.visible or slot.grid_row != idx:
            slot.frame.grid(row=idx, column=0, sticky="ew", padx=4, pady=1)
            slot.visible = True
            slot.grid_row = idx

    def _is_in_target_mode(self, entry: LibraryEntry) -> bool:
        mode = self._get_target_mode()
        if mode is None:
            return False
        t_low = entry.launch_target.lower()
        a_low = entry.launch_args.lower()
        return any(i.target.lower() == t_low and i.args.lower() == a_low for i in mode.launch_items)

    def _refresh_mode_buttons_inplace(self) -> None:
        mode = self._get_target_mode()
        mode_name = mode.name if mode else "모드"
        for slot in self._row_pool:
            if not slot.visible or slot.entry is None:
                continue
            added = self._is_in_target_mode(slot.entry)
            if added:
                theme.update_flat_button(
                    slot.mode_btn, f"✓ {mode_name}", theme.BG_TINT_ACTIVE, theme.ACCENT_RED, fg=theme.ACCENT_INDICATOR, border=theme.ACCENT
                )
            else:
                theme.update_flat_button(
                    slot.mode_btn, f"+ {mode_name}", theme.BG_SURFACE, theme.BG_HOVER, fg=theme.TEXT_SECONDARY, border=theme.BORDER_CONTROL
                )

    def _get_filtered_entries(self) -> List[LibraryEntry]:
        query = self.search_var.get().strip().lower()
        filtered: List[LibraryEntry] = []
        for e in self._entries:
            if self._selected_category != "전체" and e.category != self._selected_category:
                continue
            if self._selected_category == "게임" and self._selected_platform != "전체":
                if e.platform != self._selected_platform:
                    continue
            if (
                query
                and query not in e.name.lower()
                and query not in e.sub_tag.lower()
                and query not in e.category.lower()
            ):
                continue
            filtered.append(e)
        return filtered

    def _render_entries(self, reset_scroll: bool = True, use_freeze: bool = True) -> None:
        self._search_job = None
        if self._destroyed:
            return

        filtered = self._get_filtered_entries()
        target_mode = self._get_target_mode()
        mode_label = target_mode.name if target_mode else "모드"
        use_game_groups = self._selected_category == "게임"

        def hide_all_headers(start_idx: int = 0) -> None:
            for idx in range(start_idx, len(self._header_pool)):
                h = self._header_pool[idx]
                h.group_name = ""
                if h.visible:
                    h.frame.grid_forget()
                    h.visible = False
                    h.grid_row = -1

        def hide_unused_rows(start_idx: int = 0) -> None:
            for idx in range(start_idx, len(self._row_pool)):
                slot = self._row_pool[idx]
                slot.entry = None
                if slot.visible:
                    slot.frame.grid_forget()
                    slot.visible = False
                    slot.grid_row = -1

        def apply_body() -> None:
            self._slot_by_key.clear()

            if not filtered:
                hide_all_headers(0)
                hide_unused_rows(0)
                if self._more_btn is not None:
                    self._more_btn.grid_forget()
                if self._empty_lbl is not None:
                    self._empty_lbl.grid(row=0, column=0, pady=36)
            elif use_game_groups:
                if self._empty_lbl is not None:
                    self._empty_lbl.grid_forget()
                if self._more_btn is not None:
                    self._more_btn.grid_forget()

                # 플랫폼별 그룹 구성
                grouped: Dict[str, List[LibraryEntry]] = {}
                for entry in filtered:
                    gname = _game_group_name(entry)
                    grouped.setdefault(gname, []).append(entry)

                order_map = {name: i for i, name in enumerate(_GAME_GROUP_ORDER)}
                ordered_groups = sorted(
                    grouped.items(),
                    key=lambda kv: (order_map.get(kv[0], 99), kv[0].lower()),
                )

                total_visible_rows = sum(
                    len(items) for gname, items in ordered_groups if gname not in self._collapsed_groups
                )
                self._ensure_header_pool_size(len(ordered_groups))
                self._ensure_pool_size(total_visible_rows)

                grid_row = 0
                row_slot_idx = 0
                for h_idx, (gname, items) in enumerate(ordered_groups):
                    items_sorted = sorted(items, key=lambda e: e.name.lower())
                    is_collapsed = gname in self._collapsed_groups
                    group_size = sum(e.size_bytes for e in items_sorted)
                    size_txt = f" · {format_bytes(group_size)}" if group_size > 0 else ""

                    h_slot = self._header_pool[h_idx]
                    h_slot.group_name = gname
                    h_slot.toggle_lbl.configure(text="▸" if is_collapsed else "▾")
                    h_slot.title_lbl.configure(text=gname)
                    h_slot.meta_lbl.configure(text=f"{len(items_sorted)}개{size_txt}")
                    top_pad = 4 if h_idx == 0 else 10
                    if not h_slot.visible or h_slot.grid_row != grid_row:
                        h_slot.frame.grid(row=grid_row, column=0, sticky="ew", padx=4, pady=(top_pad, 3))
                        h_slot.visible = True
                        h_slot.grid_row = grid_row
                    grid_row += 1

                    if not is_collapsed:
                        for entry in items_sorted:
                            slot = self._row_pool[row_slot_idx]
                            self._bind_slot(slot, grid_row, entry, mode_label)
                            self._slot_by_key[entry.key] = slot
                            row_slot_idx += 1
                            grid_row += 1

                hide_all_headers(len(ordered_groups))
                hide_unused_rows(row_slot_idx)
            else:
                hide_all_headers(0)
                shown = filtered[: self._visible_limit]
                self._ensure_pool_size(len(shown))

                if self._empty_lbl is not None:
                    self._empty_lbl.grid_forget()

                for idx, entry in enumerate(shown):
                    slot = self._row_pool[idx]
                    self._bind_slot(slot, idx, entry, mode_label)
                    self._slot_by_key[entry.key] = slot

                hide_unused_rows(len(shown))

                if self._more_btn is not None:
                    if len(filtered) > self._visible_limit:
                        rem = len(filtered) - self._visible_limit
                        self._more_btn.configure(
                            text=f"더 보기 (+{min(rem, self.PAGE_SIZE)}개 / 남은 {rem}개)"
                        )
                        self._more_btn.grid(row=len(shown), column=0, pady=10)
                    else:
                        self._more_btn.grid_forget()

            if reset_scroll:
                theme.reset_scroll_position(self.list_scroll)
            else:
                try:
                    self.list_scroll.update_idletasks()
                    canvas = self.list_scroll._parent_canvas
                    bbox = canvas.bbox("all")
                    if bbox is not None:
                        canvas.configure(scrollregion=bbox)
                except Exception:
                    pass

        if use_freeze:
            freeze_target = getattr(self.list_scroll, "_parent_frame", self.list_scroll)
            with theme.freeze_redraw(freeze_target):
                apply_body()
        else:
            apply_body()

    def _load_more(self) -> None:
        self._visible_limit += self.PAGE_SIZE
        self._render_entries(reset_scroll=False)

    # ── 액션 ─────────────────────────────────────────────────────────────

    def _launch_entry(self, entry: LibraryEntry) -> None:
        item = LaunchItem(
            name=entry.name,
            target=entry.launch_target,
            kind=entry.launch_kind,
            args=entry.launch_args,
        )
        res = self.mode_manager.launch_item(item)
        if res.status == "error":
            messagebox.showerror("실행 실패", res.message, parent=self)
        else:
            self.status_lbl.configure(text=f"[실행] {res.message}")

    def _toggle_in_target_mode(self, entry: LibraryEntry) -> None:
        mode = self._get_target_mode()
        if mode is None:
            messagebox.showinfo("모드 없음", "먼저 '원클릭 모드' 탭에서 모드를 하나 추가해 주세요.", parent=self)
            return

        t_low = entry.launch_target.lower()
        a_low = entry.launch_args.lower()
        slot = self._slot_by_key.get(entry.key)

        for idx, item in enumerate(mode.launch_items):
            if item.target.lower() == t_low and item.args.lower() == a_low:
                mode.launch_items.pop(idx)
                self.mode_manager.save()
                if slot:
                    theme.update_flat_button(
                        slot.mode_btn, f"+ {mode.name}", theme.BG_SURFACE, theme.BG_HOVER, fg=theme.TEXT_SECONDARY, border=theme.BORDER_CONTROL
                    )
                self.status_lbl.configure(text=f"'{entry.name}'을(를) [{mode.name}]에서 제거했습니다.")
                if self.on_modes_changed:
                    self.on_modes_changed()
                return

        mode.launch_items.append(
            LaunchItem(
                name=entry.name,
                target=entry.launch_target,
                kind=entry.launch_kind,
                args=entry.launch_args,
            )
        )
        self.mode_manager.save()
        if slot:
            theme.update_flat_button(
                slot.mode_btn, f"✓ {mode.name}", theme.BG_TINT_ACTIVE, theme.ACCENT_RED, fg=theme.ACCENT_INDICATOR, border=theme.ACCENT
            )
        self.status_lbl.configure(
            text=f"'{entry.name}'을(를) [{mode.name}] 실행 항목에 추가했습니다 (modes.json 저장)."
        )
        if self.on_modes_changed:
            self.on_modes_changed()

    def _open_category_menu(self, entry: LibraryEntry, anchor_btn: tk.Button) -> None:
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=theme.BG_SURFACE,
            fg=theme.TEXT_PRIMARY,
            activebackground=theme.ACCENT_BLUE,
            activeforeground="#FFFFFF",
            font=theme.tk_font(9),
            bd=0,
        )
        for cat in self.catalog_manager.get_all_categories():
            prefix = "✓ " if cat == entry.category else "   "
            menu.add_command(
                label=f"{prefix}{cat}",
                command=lambda e=entry, c=cat: self._change_entry_category(e, c),
            )
        menu.add_separator()
        menu.add_command(
            label="+ 새 카테고리 만들어서 이동...",
            command=lambda e=entry: self._prompt_add_category(assign_entry=e),
        )
        if entry.is_custom:
            menu.add_separator()
            menu.add_command(
                label="수동 등록 항목 삭제",
                command=lambda e=entry: self._delete_custom_app(e),
            )
        try:
            x = anchor_btn.winfo_rootx()
            y = anchor_btn.winfo_rooty() + anchor_btn.winfo_height()
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _change_entry_category(self, entry: LibraryEntry, new_category: str) -> None:
        if entry.category == new_category:
            return
        self.catalog_manager.set_entry_category(entry.key, new_category)

        new_entry = LibraryEntry(
            key=entry.key,
            name=entry.name,
            category=new_category,
            sub_tag=entry.sub_tag,
            launch_kind=entry.launch_kind,
            launch_target=entry.launch_target,
            launch_args=entry.launch_args,
            install_dir=entry.install_dir,
            size_bytes=entry.size_bytes,
            is_game=(entry.is_game or new_category == "게임"),
            platform=entry.platform,
            is_store=entry.is_store,
            is_custom=entry.is_custom,
        )
        self._entries = [new_entry if e.key == entry.key else e for e in self._entries]
        self.status_lbl.configure(
            text=f"'{entry.name}' → [{new_category}] 카테고리로 이동했습니다 (categories.json 저장)."
        )
        self._render_category_bar()

        # 위젯 풀에서 제자리 갱신 (전체 탭이면 해당 슬롯 1개만 텍스트 변경, 특정 탭이면 재바인딩)
        slot = self._slot_by_key.get(entry.key)
        if slot is not None and self._selected_category == "전체":
            target_mode = self._get_target_mode()
            mode_label = target_mode.name if target_mode else "모드"
            idx = self._row_pool.index(slot)
            self._bind_slot(slot, idx, new_entry, mode_label)
            return

        self._render_entries(reset_scroll=False)

    def _prompt_add_category(self, assign_entry: LibraryEntry | None = None) -> None:
        dialog = ctk.CTkInputDialog(
            text="새 카테고리 이름을 입력하세요 (예: 업무 필수, 영상 편집, 스트리밍):",
            title="새 카테고리 추가",
        )
        new_name = dialog.get_input()
        if not new_name:
            return
        ok, msg = self.catalog_manager.add_custom_category(new_name)
        if not ok:
            messagebox.showwarning("카테고리 추가", msg, parent=self)
            return
        if assign_entry is not None:
            self._change_entry_category(assign_entry, new_name.strip())
        else:
            self.status_lbl.configure(text=f"{msg} (categories.json 저장)")
            self._render_category_bar()

    def _delete_custom_category(self, category_name: str) -> None:
        if category_name in DEFAULT_CATEGORIES:
            return
        if not messagebox.askyesno(
            "카테고리 삭제",
            f"사용자 카테고리 '{category_name}'을(를) 삭제할까요?\n소속된 앱들은 기본 자동 분류로 돌아갑니다.",
            parent=self,
        ):
            return
        self.catalog_manager.delete_custom_category(category_name)
        self._selected_category = "전체"
        self.scan_library(force_refresh=False)

    def _open_add_app_dialog(self) -> None:
        categories = self.catalog_manager.get_all_categories()
        default_cat = self._selected_category if self._selected_category in categories else "기타"

        def on_submit(name: str, target: str, category: str, args: str) -> None:
            ok, msg, entry = self.catalog_manager.add_custom_app(
                name=name, target=target, category=category, args=args
            )
            if not ok or entry is None:
                messagebox.showwarning("앱 추가", msg, parent=self)
                return
            self._entries.insert(0, entry)
            self.status_lbl.configure(text=f"{msg} (categories.json 저장)")
            with theme.freeze_redraw(self):
                self._render_category_bar()
                self._render_entries(reset_scroll=True, use_freeze=False)

        AddCustomAppDialog(self, categories=categories, default_category=default_cat, on_submit=on_submit)

    def _delete_custom_app(self, entry: LibraryEntry) -> None:
        if not messagebox.askyesno(
            "수동 항목 삭제",
            f"직접 추가한 '{entry.name}' 항목을 라이브러리에서 삭제할까요?",
            parent=self,
        ):
            return
        if self.catalog_manager.delete_custom_app(entry.key):
            self._entries = [e for e in self._entries if e.key != entry.key]
            self.status_lbl.configure(text=f"'{entry.name}' 수동 등록 항목을 삭제했습니다.")
            with theme.freeze_redraw(self):
                self._render_category_bar()
                self._render_entries(reset_scroll=False, use_freeze=False)

    def _open_install_dir(self, folder_path: str) -> None:
        p = Path(folder_path)
        if not p.exists():
            return
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(p))  # type: ignore[attr-defined]
                return
        except Exception:
            pass
        reveal_in_explorer(p)
