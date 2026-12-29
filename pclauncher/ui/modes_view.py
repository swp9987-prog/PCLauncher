"""원클릭 모드 전환 및 앱·게임 라이브러리 컨테이너 뷰 (Windows 11 Fluent 스타일)."""

from __future__ import annotations

import threading
from datetime import datetime
from tkinter import messagebox
from typing import Callable

import customtkinter as ctk

from pclauncher.app_catalog import AppCatalogManager
from pclauncher.mode_manager import ActionLogEntry, ModeConfig, ModeManager, ModeSwitchResult
from pclauncher.ui import theme
from pclauncher.ui.library_view import LibraryView
from pclauncher.ui.mode_editor import ModeEditorDialog


class ModesView(ctk.CTkFrame):
    """게임/작업/커스텀 모드 전환과 카테고리별 앱·게임 라이브러리 화면."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        mode_manager: ModeManager,
        catalog_manager: AppCatalogManager,
        on_mode_activated: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color=theme.BG_WINDOW, corner_radius=0)
        self.mode_manager = mode_manager
        self.catalog_manager = catalog_manager
        self.on_mode_activated = on_mode_activated
        self._is_running = False
        self._active_mode_id: str | None = None
        self._card_refs: dict[str, tuple[ctk.CTkFrame, ctk.CTkLabel]] = {}
        self._library_scanned_once = False

        self._build_ui()
        self.render_modes()

    def stop(self) -> None:
        self.library_view.stop()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # 헤더 (간결하게)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="모드 · 라이브러리",
            font=theme.font(18, bold=True),
            text_color=theme.TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        self.mode_action_btns = ctk.CTkFrame(header, fg_color="transparent")
        self.mode_action_btns.grid(row=0, column=1, sticky="e")

        ctk.CTkButton(
            self.mode_action_btns,
            text="프리셋 재탐지",
            width=98,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._reset_presets,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            self.mode_action_btns,
            text="+ 새 모드",
            width=84,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11, bold=True),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._open_add_dialog,
        ).pack(side="left")

        # 하위 탭 스위처 (절제된 흑연 세그먼트)
        self.sub_switcher = ctk.CTkSegmentedButton(
            self,
            values=["원클릭 모드 (게임 · 작업 · 커스텀)", "앱 · 게임 라이브러리 (카테고리별 보기)"],
            font=theme.font(12, bold=True),
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            fg_color=theme.BG_CARD,
            selected_color=theme.BG_HOVER,
            selected_hover_color="#3D3D3D",
            unselected_color=theme.BG_CARD,
            unselected_hover_color=theme.BG_SURFACE,
            text_color=theme.TEXT_PRIMARY,
            command=self._on_subtab_changed,
        )
        self.sub_switcher.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.sub_switcher.set("원클릭 모드 (게임 · 작업 · 커스텀)")

        # 하위 탭 컨테이너
        self.sub_container = ctk.CTkFrame(self, fg_color=theme.BG_WINDOW, corner_radius=0)
        self.sub_container.grid(row=2, column=0, sticky="nsew")
        self.sub_container.grid_columnconfigure(0, weight=1)
        self.sub_container.grid_rowconfigure(0, weight=1)

        # ── 하위 탭 1: 원클릭 모드 ──
        self.modes_pane = ctk.CTkFrame(self.sub_container, fg_color=theme.BG_WINDOW, corner_radius=0)
        self.modes_pane.grid(row=0, column=0, sticky="nsew")
        self.modes_pane.grid_columnconfigure(0, weight=1)
        self.modes_pane.grid_rowconfigure(0, weight=3)
        self.modes_pane.grid_rowconfigure(1, weight=2)

        self.cards_scroll = ctk.CTkScrollableFrame(
            self.modes_pane,
            fg_color="transparent",
            scrollbar_button_color=theme.BG_SURFACE,
            scrollbar_button_hover_color=theme.BG_HOVER,
        )
        self.cards_scroll.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        self.cards_scroll.grid_columnconfigure((0, 1), weight=1, uniform="modecard")
        theme.tune_scrollable_frame(self.cards_scroll, increment=3)

        # 실행 로그
        log_card = ctk.CTkFrame(
            self.modes_pane,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        log_card.grid(row=1, column=0, sticky="nsew")
        log_card.grid_columnconfigure(0, weight=1)
        log_card.grid_rowconfigure(1, weight=1)

        log_header = ctk.CTkFrame(log_card, fg_color="transparent")
        log_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 6))
        log_header.grid_columnconfigure(0, weight=1)

        left_hdr = ctk.CTkFrame(log_header, fg_color="transparent")
        left_hdr.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            left_hdr, text="실행 로그", font=theme.font(12, bold=True), text_color=theme.TEXT_PRIMARY
        ).pack(side="left")

        self.status_badge = ctk.CTkLabel(
            left_hdr,
            text="대기",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
        )
        self.status_badge.pack(side="left", padx=(8, 0))

        ctk.CTkButton(
            log_header,
            text="지우기",
            width=56,
            height=24,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_SECONDARY,
            command=self._clear_log,
        ).grid(row=0, column=1, sticky="e")

        self.log_box = ctk.CTkTextbox(
            log_card,
            font=theme.font(11),
            fg_color=theme.BG_SIDEBAR,
            text_color=theme.TEXT_SECONDARY,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
            corner_radius=theme.RADIUS_CTRL,
            wrap="word",
        )
        self.log_box.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 12))
        self.log_box.configure(state="disabled")

        # ── 하위 탭 2: 앱 · 게임 라이브러리 ──
        self.library_view = LibraryView(
            self.sub_container,
            mode_manager=self.mode_manager,
            catalog_manager=self.catalog_manager,
            on_modes_changed=self.render_modes,
        )
        self.library_view.grid(row=0, column=0, sticky="nsew")
        self.modes_pane.tkraise()

    def _on_subtab_changed(self, value: str) -> None:
        if value.startswith("원클릭"):
            self.modes_pane.tkraise()
        else:
            self.library_view.sync_mode_options()
            self.library_view.tkraise()
            if not self._library_scanned_once:
                self._library_scanned_once = True
                self.library_view.scan_library()

    def render_modes(self) -> None:
        """현재 ModeManager의 모드 목록을 카드로 렌더링합니다."""
        self._card_refs.clear()
        for child in self.cards_scroll.winfo_children():
            child.destroy()

        if not self.mode_manager.modes:
            empty = ctk.CTkFrame(
                self.cards_scroll,
                fg_color=theme.BG_CARD,
                corner_radius=theme.RADIUS_CARD,
                border_width=1,
                border_color=theme.BORDER_SUBTLE,
            )
            empty.grid(row=0, column=0, columnspan=2, sticky="ew", pady=4)
            ctk.CTkLabel(
                empty,
                text="등록된 모드가 없습니다. '+ 새 모드' 버튼으로 추가하세요.",
                font=theme.font(12),
                text_color=theme.TEXT_SECONDARY,
            ).pack(pady=24)
            return

        for idx, mode in enumerate(self.mode_manager.modes):
            self._create_mode_card(mode, row=idx // 2, col=idx % 2)

    def _create_mode_card(self, mode: ModeConfig, row: int, col: int) -> None:
        is_active = mode.id == self._active_mode_id
        card = ctk.CTkFrame(
            self.cards_scroll,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.ACCENT_INDICATOR if is_active else theme.BORDER_SUBTLE,
        )
        padx = (0, 6) if col == 0 else (6, 0)
        card.grid(row=row, column=col, sticky="nsew", padx=padx, pady=(0, 10))
        card.grid_columnconfigure(0, weight=1)

        # 타이틀 행 (두꺼운 무지개 바 대신 단정한 작은 점 + 제목)
        title_row = ctk.CTkFrame(card, fg_color="transparent")
        title_row.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        title_row.grid_columnconfigure(1, weight=1)

        dot = ctk.CTkFrame(title_row, width=8, height=8, corner_radius=4, fg_color=mode.accent_color)
        dot.grid(row=0, column=0, padx=(0, 8))

        ctk.CTkLabel(
            title_row,
            text=mode.name,
            font=theme.font(14, bold=True),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).grid(row=0, column=1, sticky="w")

        active_badge = ctk.CTkLabel(
            title_row,
            text="적용됨" if is_active else "",
            font=theme.font(10, bold=True),
            text_color=theme.ACCENT_INDICATOR,
        )
        active_badge.grid(row=0, column=2, sticky="e")
        self._card_refs[mode.id] = (card, active_badge)

        if mode.description:
            ctk.CTkLabel(
                card,
                text=mode.description,
                font=theme.font(11),
                text_color=theme.TEXT_SECONDARY,
                anchor="w",
                justify="left",
                wraplength=360,
            ).grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        # 실행 / 종료 요약 (중첩 박스 최소화, 깔끔한 표면)
        summary = ctk.CTkFrame(card, fg_color=theme.BG_SIDEBAR, corner_radius=theme.RADIUS_CTRL)
        summary.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 10))
        summary.grid_columnconfigure(0, weight=1)

        launch_names = ", ".join(item.name for item in mode.launch_items) if mode.launch_items else "없음"
        term_names = ", ".join(mode.terminate_processes) if mode.terminate_processes else "없음"

        ctk.CTkLabel(
            summary,
            text=f"실행 ({len(mode.launch_items)})  {launch_names}",
            font=theme.font(11),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=340,
        ).grid(row=0, column=0, sticky="ew", padx=10, pady=(7, 2))

        ctk.CTkLabel(
            summary,
            text=f"종료 ({len(mode.terminate_processes)})  {term_names}",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
            justify="left",
            wraplength=340,
        ).grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 7))

        # 액션 버튼 (단일 Fluent Blue 1차 버튼 + 차분한 모노톤 보조 버튼)
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 12))
        actions.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            actions,
            text="전환",
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color="#FFFFFF",
            command=lambda m=mode: self._trigger_mode(m),
        ).grid(row=0, column=0, sticky="ew", padx=(0, 6))

        ctk.CTkButton(
            actions,
            text="편집",
            width=56,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=lambda m=mode: self._open_edit_dialog(m),
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            actions,
            text="삭제",
            width=56,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.ACCENT_RED,
            text_color=theme.TEXT_SECONDARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=lambda m=mode: self._delete_mode(m),
        ).grid(row=0, column=2)

    def _trigger_mode(self, mode: ModeConfig) -> None:
        if self._is_running:
            messagebox.showinfo("진행 중", "현재 다른 모드 전환을 처리하고 있습니다.", parent=self)
            return

        self._is_running = True
        self.status_badge.configure(text=f"{mode.name} 전환 중...", text_color=theme.ACCENT_AMBER)
        self._append_log(f"[{mode.name}] 전환 시작")

        def on_entry(entry: ActionLogEntry) -> None:
            try:
                self.after(0, lambda e=entry: self._log_action_entry(e))
            except Exception:
                pass

        def worker() -> None:
            result = self.mode_manager.apply_mode(mode.id, on_entry=on_entry)
            try:
                self.after(0, lambda r=result: self._on_mode_finished(r))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _log_action_entry(self, entry: ActionLogEntry) -> None:
        prefix_map = {"ok": "완료", "skipped": "건너뜀", "error": "오류"}
        kind_map = {"terminate": "종료", "launch": "실행"}
        self._append_log(f"  {prefix_map.get(entry.status, '정보')} · {kind_map.get(entry.action, entry.action)} · {entry.message}")

    def _on_mode_finished(self, result: ModeSwitchResult) -> None:
        self._is_running = False
        self._active_mode_id = result.mode_id
        summary = f"완료 {result.ok_count} · 건너뜀 {result.skipped_count} · 오류 {result.error_count}"
        self._append_log(f"[{result.mode_name}] 전환 종료 ({summary})")
        badge_color = theme.ACCENT_INDICATOR if result.error_count == 0 else theme.ACCENT_AMBER
        self.status_badge.configure(text=f"{result.mode_name} 완료", text_color=badge_color)

        for mid, (card, badge) in self._card_refs.items():
            active = mid == self._active_mode_id
            card.configure(border_color=theme.ACCENT_INDICATOR if active else theme.BORDER_SUBTLE)
            badge.configure(text="적용됨" if active else "")

        if self.on_mode_activated:
            self.on_mode_activated(result.mode_name)

    def _open_add_dialog(self) -> None:
        def on_save(new_mode: ModeConfig) -> None:
            self.mode_manager.add_mode(new_mode)
            self.render_modes()
            self.library_view.sync_mode_options()
            self._append_log(f"모드 '{new_mode.name}' 추가됨")

        ModeEditorDialog(self, on_save=on_save, mode=None)

    def _open_edit_dialog(self, mode: ModeConfig) -> None:
        def on_save(updated: ModeConfig) -> None:
            self.mode_manager.update_mode(updated)
            self.render_modes()
            self.library_view.sync_mode_options()
            self._append_log(f"모드 '{updated.name}' 수정됨")

        ModeEditorDialog(self, on_save=on_save, mode=mode)

    def _delete_mode(self, mode: ModeConfig) -> None:
        if not messagebox.askyesno(
            "모드 삭제",
            f"'{mode.name}' 모드를 삭제하시겠습니까?",
            parent=self,
        ):
            return
        self.mode_manager.delete_mode(mode.id)
        if self._active_mode_id == mode.id:
            self._active_mode_id = None
        self.render_modes()
        self.library_view.sync_mode_options()
        self._append_log(f"모드 '{mode.name}' 삭제됨")

    def _reset_presets(self) -> None:
        if not messagebox.askyesno(
            "프리셋 재탐지",
            "설치된 프로그램을 다시 탐지해 기본 게임/작업 모드로 초기화할까요?\n기존 커스텀 모드는 덮어씌워집니다.",
            parent=self,
        ):
            return
        self.mode_manager.reset_to_defaults()
        self._active_mode_id = None
        self.render_modes()
        self.library_view.sync_mode_options()
        self._append_log("기본 프리셋 재탐지 완료")

    def _append_log(self, text: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"{timestamp}  {text}\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
