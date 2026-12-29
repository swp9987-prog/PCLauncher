"""드라이브 용량 확보 뷰 (빠른 공간 확보 + 대용량 파일 탐색)."""

from __future__ import annotations

import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Dict, List

import customtkinter as ctk

from pclauncher.storage_optimizer import (
    DriveUsageInfo,
    LargeFileEntry,
    StorageCleanupResult,
    StorageCleanupScan,
    StorageOptimizer,
    get_default_scan_presets,
    get_fixed_drives,
    move_to_recycle_bin,
    open_windows_disk_cleanup,
    open_windows_storage_settings,
    reveal_in_explorer,
)
from pclauncher.ui import theme
from pclauncher.utils import format_bytes


SIZE_THRESHOLDS = {
    "50 MB 이상": 50 * 1024 * 1024,
    "100 MB 이상": 100 * 1024 * 1024,
    "300 MB 이상": 300 * 1024 * 1024,
    "500 MB 이상": 500 * 1024 * 1024,
    "1 GB 이상": 1024 * 1024 * 1024,
}


class StorageView(ctk.CTkFrame):
    """드라이브 용량 현황, 추가 공간 정리(휴지통·브라우저 캐시 등), 대용량 파일 탐색 화면."""

    def __init__(self, master: ctk.CTkBaseClass, optimizer: StorageOptimizer) -> None:
        super().__init__(master, fg_color=theme.BG_WINDOW, corner_radius=0)
        self.optimizer = optimizer
        self._destroyed = False

        # 빠른 공간 확보 상태
        self._cleanup_busy = False
        self._check_vars: Dict[str, ctk.BooleanVar] = {}
        self._scan_map: Dict[str, StorageCleanupScan] = {}
        self._size_labels: Dict[str, ctk.CTkLabel] = {}
        self._count_labels: Dict[str, ctk.CTkLabel] = {}
        self._status_labels: Dict[str, ctk.CTkLabel] = {}

        # 드라이브 카드 제자리 갱신용 캐시
        self._drive_signature: tuple[str, ...] = ()
        self._drive_widgets: Dict[str, tuple[ctk.CTkProgressBar, ctk.CTkLabel, str]] = {}

        # 대용량 파일 스캔 상태
        self._large_scanning = False
        self._large_cancel_event = threading.Event()
        self._large_results: List[LargeFileEntry] = []
        self._presets = get_default_scan_presets()
        self._custom_scan_dir: Path | None = None

        self._build_ui()
        self.refresh_drives()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # 1) 상단 헤더 (간결하게)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="용량 확보",
            font=theme.font(18, bold=True),
            text_color=theme.TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        tools_col = ctk.CTkFrame(header, fg_color="transparent")
        tools_col.grid(row=0, column=1, sticky="e")

        ctk.CTkButton(
            tools_col,
            text="Windows 디스크 정리",
            width=134,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._launch_cleanmgr,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            tools_col,
            text="저장소 설정",
            width=86,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._launch_storage_settings,
        ).pack(side="left")

        # 2) 드라이브 현황 카드
        self.drives_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        self.drives_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.drives_card.grid_columnconfigure(0, weight=1)

        # 3) 서브 탭 전환기
        self.sub_switcher = ctk.CTkSegmentedButton(
            self,
            values=["빠른 공간 확보 (휴지통 · 브라우저)", "대용량 파일 찾기 (안전 삭제)"],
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
        self.sub_switcher.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.sub_switcher.set("빠른 공간 확보 (휴지통 · 브라우저)")

        # 4) 서브 탭 컨텐츠 영역
        self.sub_container = ctk.CTkFrame(self, fg_color="transparent")
        self.sub_container.grid(row=3, column=0, sticky="nsew")
        self.sub_container.grid_columnconfigure(0, weight=1)
        self.sub_container.grid_rowconfigure(0, weight=1)

        self.quick_tab = self._build_quick_cleanup_tab(self.sub_container)
        self.large_tab = self._build_large_files_tab(self.sub_container)

        self.quick_tab.grid(row=0, column=0, sticky="nsew")
        self.large_tab.grid(row=0, column=0, sticky="nsew")
        self.quick_tab.tkraise()

    def _build_quick_cleanup_tab(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(parent, fg_color=theme.BG_WINDOW, corner_radius=0)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=3)
        frame.grid_rowconfigure(2, weight=1)

        # 요약 및 액션 바
        action_bar = ctk.CTkFrame(
            frame,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        action_bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        action_bar.grid_columnconfigure(0, weight=1)

        info_col = ctk.CTkFrame(action_bar, fg_color="transparent")
        info_col.grid(row=0, column=0, sticky="w", padx=16, pady=12)

        self.quick_total_lbl = ctk.CTkLabel(
            info_col, text="스캔 대기 중...", font=theme.font(15, bold=True), text_color=theme.TEXT_PRIMARY
        )
        self.quick_total_lbl.pack(anchor="w")

        self.quick_selected_lbl = ctk.CTkLabel(
            info_col,
            text="로그인 정보·북마크는 보존되며, 사용 중인 파일은 안전하게 건너뜁니다.",
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
        )
        self.quick_selected_lbl.pack(anchor="w", pady=(2, 0))

        btns = ctk.CTkFrame(action_bar, fg_color="transparent")
        btns.grid(row=0, column=1, sticky="e", padx=16, pady=12)

        self.quick_toggle_btn = ctk.CTkButton(
            btns,
            text="전체 선택",
            width=82,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._toggle_all_quick,
        )
        self.quick_toggle_btn.pack(side="left", padx=(0, 6))

        self.quick_scan_btn = ctk.CTkButton(
            btns,
            text="다시 스캔",
            width=78,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self.scan_quick_items,
        )
        self.quick_scan_btn.pack(side="left", padx=(0, 6))

        self.quick_clean_btn = ctk.CTkButton(
            btns,
            text="선택 항목 정리",
            width=118,
            height=30,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11, bold=True),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color="#FFFFFF",
            command=self._clean_quick_selected,
        )
        self.quick_clean_btn.pack(side="left")

        # 항목 리스트 (스크롤)
        items_scroll = ctk.CTkScrollableFrame(
            frame,
            fg_color="transparent",
            scrollbar_button_color=theme.BG_SURFACE,
            scrollbar_button_hover_color=theme.BG_HOVER,
        )
        items_scroll.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        items_scroll.grid_columnconfigure(0, weight=1)
        theme.tune_scrollable_frame(items_scroll, increment=3)

        for idx, item in enumerate(self.optimizer.items):
            row = ctk.CTkFrame(
                items_scroll,
                fg_color=theme.BG_CARD,
                corner_radius=theme.RADIUS_CARD,
                border_width=1,
                border_color=theme.BORDER_SUBTLE,
            )
            row.grid(row=idx, column=0, sticky="ew", pady=(0, 6))
            row.grid_columnconfigure(1, weight=1)

            var = ctk.BooleanVar(value=True)
            self._check_vars[item.id] = var

            ctk.CTkCheckBox(
                row,
                text="",
                variable=var,
                width=22,
                checkbox_width=18,
                checkbox_height=18,
                corner_radius=3,
                fg_color=theme.ACCENT,
                hover_color=theme.ACCENT_HOVER,
                border_color=theme.BORDER_CONTROL,
                command=self._update_quick_selected_summary,
            ).grid(row=0, column=0, padx=(14, 10), pady=10)

            text_col = ctk.CTkFrame(row, fg_color="transparent")
            text_col.grid(row=0, column=1, sticky="ew", pady=10)

            ctk.CTkLabel(
                text_col, text=item.name, font=theme.font(14, bold=True), text_color=theme.TEXT_PRIMARY, anchor="w"
            ).pack(anchor="w")
            ctk.CTkLabel(
                text_col, text=item.description, font=theme.font(11), text_color=theme.TEXT_SECONDARY, anchor="w"
            ).pack(anchor="w", pady=(1, 0))

            right_col = ctk.CTkFrame(row, fg_color="transparent")
            right_col.grid(row=0, column=2, sticky="e", padx=16, pady=10)

            size_lbl = ctk.CTkLabel(
                right_col, text="--", font=theme.font(15, bold=True), text_color=theme.TEXT_PRIMARY, anchor="e"
            )
            size_lbl.pack(anchor="e")

            count_lbl = ctk.CTkLabel(
                right_col, text="스캔 대기", font=theme.font(11), text_color=theme.TEXT_SECONDARY, anchor="e"
            )
            count_lbl.pack(anchor="e")

            status_lbl = ctk.CTkLabel(
                right_col, text="", font=theme.font(10, bold=True), text_color=theme.ACCENT_CYAN, anchor="e"
            )
            status_lbl.pack(anchor="e")

            self._size_labels[item.id] = size_lbl
            self._count_labels[item.id] = count_lbl
            self._status_labels[item.id] = status_lbl

        # 정리 리포트 로그
        self.quick_log = ctk.CTkTextbox(
            frame,
            height=86,
            font=theme.font(11),
            fg_color=theme.BG_SIDEBAR,
            text_color=theme.TEXT_SECONDARY,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
            corner_radius=theme.RADIUS_CTRL,
            wrap="word",
        )
        self.quick_log.grid(row=2, column=0, sticky="nsew")
        self.quick_log.configure(state="disabled")

        return frame

    def _build_large_files_tab(self, parent: ctk.CTkFrame) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(parent, fg_color=theme.BG_WINDOW, corner_radius=0)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        # 필터 & 컨트롤 바
        ctrl = ctk.CTkFrame(
            frame,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        ctrl.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctrl.grid_columnconfigure(1, weight=1)

        preset_labels = [label for label, _ in self._presets] + ["직접 폴더 선택..."]
        self.scope_menu = ctk.CTkOptionMenu(
            ctrl,
            values=preset_labels,
            width=260,
            height=34,
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            button_color=theme.ACCENT_BLUE,
            button_hover_color=theme.ACCENT_BLUE_HOVER,
            command=self._on_scope_changed,
        )
        self.scope_menu.set(preset_labels[0])
        self.scope_menu.grid(row=0, column=0, padx=(14, 8), pady=(12, 6), sticky="w")

        self.threshold_menu = ctk.CTkOptionMenu(
            ctrl,
            values=list(SIZE_THRESHOLDS.keys()),
            width=126,
            height=34,
            font=theme.font(12),
            fg_color=theme.BG_SURFACE,
            button_color=theme.BG_HOVER,
            button_hover_color=theme.ACCENT_BLUE,
        )
        self.threshold_menu.set("100 MB 이상")
        self.threshold_menu.grid(row=0, column=1, padx=(0, 8), pady=(12, 6), sticky="w")

        self.large_scan_btn = ctk.CTkButton(
            ctrl,
            text="대용량 파일 스캔",
            width=136,
            height=34,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT_BLUE,
            hover_color=theme.ACCENT_BLUE_HOVER,
            command=self._toggle_large_scan,
        )
        self.large_scan_btn.grid(row=0, column=2, padx=(0, 14), pady=(12, 6), sticky="e")

        self.large_status_lbl = ctk.CTkLabel(
            ctrl,
            text="탐색 범위와 기준 용량을 선택한 뒤 '대용량 파일 스캔'을 누르세요. 삭제 시 휴지통으로 안전 이동됩니다.",
            font=theme.font(11),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        self.large_status_lbl.grid(row=1, column=0, columnspan=3, sticky="ew", padx=14, pady=(0, 10))

        # 결과 리스트
        self.large_list_scroll = ctk.CTkScrollableFrame(
            frame,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
            scrollbar_button_color=theme.BG_SURFACE,
            scrollbar_button_hover_color=theme.BG_HOVER,
        )
        self.large_list_scroll.grid(row=1, column=0, sticky="nsew")
        self.large_list_scroll.grid_columnconfigure(0, weight=1)
        theme.tune_scrollable_frame(self.large_list_scroll, increment=3)

        ctk.CTkLabel(
            self.large_list_scroll,
            text="아직 스캔을 실행하지 않았습니다. 위에서 '대용량 파일 스캔' 버튼을 눌러 용량이 큰 파일을 찾아보세요.",
            font=theme.font(13),
            text_color=theme.TEXT_MUTED,
        ).grid(row=0, column=0, pady=42)

        return frame

    def stop(self) -> None:
        self._destroyed = True
        self._large_cancel_event.set()

    def _on_subtab_changed(self, value: str) -> None:
        if value.startswith("빠른"):
            self.quick_tab.tkraise()
        else:
            self.large_tab.tkraise()

    def refresh_drives(self) -> None:
        """로컬 드라이브 용량 현황 카드를 갱신합니다 (동일 드라이브 구성 시 제자리 갱신)."""
        drives: List[DriveUsageInfo] = get_fixed_drives()
        sig = tuple(d.mountpoint for d in drives)

        if sig and sig == self._drive_signature and self._drive_widgets:
            for d in drives:
                ref = self._drive_widgets.get(d.mountpoint)
                if not ref:
                    continue
                bar, info_lbl, last_color = ref
                bar_color = theme.usage_color(d.percent)
                bar.set(min(1.0, max(0.0, d.percent / 100.0)))
                if bar_color != last_color:
                    bar.configure(progress_color=bar_color)
                    self._drive_widgets[d.mountpoint] = (bar, info_lbl, bar_color)
                info_lbl.configure(
                    text=(
                        f"여유 {format_bytes(d.free_bytes)} / 총 {format_bytes(d.total_bytes)} "
                        f"({d.percent:.1f}% 사용)"
                    )
                )
            return

        self._drive_signature = sig
        self._drive_widgets.clear()
        for child in self.drives_card.winfo_children():
            child.destroy()

        top_hdr = ctk.CTkFrame(self.drives_card, fg_color="transparent")
        top_hdr.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 4))
        top_hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top_hdr, text="로컬 드라이브 현황", font=theme.font(13, bold=True), text_color=theme.TEXT_SECONDARY
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            top_hdr,
            text="용량 새로고침",
            width=92,
            height=24,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            command=self.refresh_drives,
        ).grid(row=0, column=1, sticky="e")

        if not drives:
            ctk.CTkLabel(
                self.drives_card, text="표시할 로컬 드라이브를 찾지 못했습니다.", font=theme.font(12), text_color=theme.TEXT_MUTED
            ).grid(row=1, column=0, sticky="w", padx=16, pady=(4, 12))
            return

        for idx, d in enumerate(drives, start=1):
            d_row = ctk.CTkFrame(self.drives_card, fg_color="transparent")
            d_row.grid(row=idx, column=0, sticky="ew", padx=16, pady=(2, 10 if idx == len(drives) else 4))
            d_row.grid_columnconfigure(1, weight=1)

            bar_color = theme.usage_color(d.percent)
            ctk.CTkLabel(
                d_row,
                text=f"{d.mountpoint} ({d.fstype})" if d.fstype else d.mountpoint,
                font=theme.font(13, bold=True),
                text_color=theme.TEXT_PRIMARY,
                width=110,
                anchor="w",
            ).grid(row=0, column=0, sticky="w")

            bar = ctk.CTkProgressBar(
                d_row, height=10, corner_radius=5, fg_color=theme.BG_SURFACE, progress_color=bar_color
            )
            bar.set(min(1.0, max(0.0, d.percent / 100.0)))
            bar.grid(row=0, column=1, sticky="ew", padx=(8, 12))

            info_lbl = ctk.CTkLabel(
                d_row,
                text=(
                    f"여유 {format_bytes(d.free_bytes)} / 총 {format_bytes(d.total_bytes)} "
                    f"({d.percent:.1f}% 사용)"
                ),
                font=theme.font(12, bold=True),
                text_color=theme.TEXT_PRIMARY,
                anchor="e",
            )
            info_lbl.grid(row=0, column=2, sticky="e")
            self._drive_widgets[d.mountpoint] = (bar, info_lbl, bar_color)

    # ── 빠른 공간 확보 로직 ─────────────────────────────────────────────

    def scan_quick_items(self) -> None:
        if self._cleanup_busy or self._destroyed:
            return
        self._set_quick_busy(True, "추가 정리 가능 용량을 스캔하고 있습니다...")
        for item in self.optimizer.items:
            self._count_labels[item.id].configure(text="스캔 중...")
            self._status_labels[item.id].configure(text="")

        def on_progress(res: StorageCleanupScan) -> None:
            if not self._destroyed:
                try:
                    self.after(0, lambda r=res: self._update_quick_row(r))
                except Exception:
                    pass

        def worker() -> None:
            results = self.optimizer.scan_all_items(on_progress=on_progress)
            if not self._destroyed:
                try:
                    self.after(0, lambda rs=results: self._on_quick_scan_done(rs))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _update_quick_row(self, res: StorageCleanupScan) -> None:
        self._scan_map[res.item.id] = res
        if not res.exists:
            self._size_labels[res.item.id].configure(text="0 B", text_color=theme.TEXT_MUTED)
            self._count_labels[res.item.id].configure(text="경로 없음")
            self._status_labels[res.item.id].configure(text="미존재", text_color=theme.TEXT_MUTED)
            self._check_vars[res.item.id].set(False)
        else:
            self._size_labels[res.item.id].configure(
                text=format_bytes(res.size_bytes),
                text_color=theme.ACCENT_AMBER if res.size_bytes >= 300 * 1024 * 1024 else theme.TEXT_PRIMARY,
            )
            unit = "개 항목" if res.item.kind == "recycle_bin" else "개 파일"
            self._count_labels[res.item.id].configure(text=f"{res.file_count:,}{unit}")
            self._status_labels[res.item.id].configure(
                text="확보 가능" if res.size_bytes > 0 else "비어 있음",
                text_color=theme.ACCENT_CYAN if res.size_bytes > 0 else theme.TEXT_MUTED,
            )
        self._update_quick_selected_summary()

    def _on_quick_scan_done(self, results: List[StorageCleanupScan]) -> None:
        total_bytes = sum(r.size_bytes for r in results)
        total_files = sum(r.file_count for r in results)
        self.quick_total_lbl.configure(
            text=f"추가 확보 가능 용량: {format_bytes(total_bytes)} ({total_files:,}개 항목)"
        )
        self._set_quick_busy(False)
        self._update_quick_selected_summary()
        self._append_quick_log(f"[스캔 완료] 총 {format_bytes(total_bytes)} ({total_files:,}개 항목) 확인")

    def _update_quick_selected_summary(self) -> None:
        selected_bytes = 0
        selected_cnt = 0
        for item_id, var in self._check_vars.items():
            if var.get() and item_id in self._scan_map:
                selected_bytes += self._scan_map[item_id].size_bytes
                selected_cnt += 1
        self.quick_selected_lbl.configure(
            text=f"선택된 {selected_cnt}개 항목 예상 확보 대상: {format_bytes(selected_bytes)} (로그인·북마크 안전 유지)"
        )

    def _toggle_all_quick(self) -> None:
        existing = [
            i.id for i in self.optimizer.items if self._scan_map.get(i.id) is None or self._scan_map[i.id].exists
        ]
        all_on = all(self._check_vars[iid].get() for iid in existing) if existing else False
        for iid in existing:
            self._check_vars[iid].set(not all_on)
        self._update_quick_selected_summary()

    def _clean_quick_selected(self) -> None:
        if self._cleanup_busy or self._destroyed:
            return
        selected_ids = [iid for iid, var in self._check_vars.items() if var.get()]
        if not selected_ids:
            messagebox.showinfo("선택 필요", "정리할 항목을 하나 이상 선택해 주세요.", parent=self)
            return

        selected_names = [i.name for i in self.optimizer.items if i.id in selected_ids]
        extra_warn = "\n※ 휴지통 비우기를 선택하면 휴지통 내 파일이 영구 삭제됩니다." if "recycle_bin" in selected_ids else ""
        if not messagebox.askyesno(
            "드라이브 공간 확보 확인",
            "다음 항목을 안전하게 정리할까요?\n\n"
            + "\n".join(f"• {n}" for n in selected_names)
            + extra_warn,
            parent=self,
        ):
            return

        self._set_quick_busy(True, "정리 중...")
        self._append_quick_log("드라이브 공간 확보 시작")

        def on_progress(res: StorageCleanupResult) -> None:
            if not self._destroyed:
                try:
                    self.after(0, lambda r=res: self._on_quick_item_cleaned(r))
                except Exception:
                    pass

        def worker() -> None:
            results = self.optimizer.clean_selected(selected_ids, on_progress=on_progress)
            if not self._destroyed:
                try:
                    self.after(0, lambda rs=results: self._on_quick_clean_done(rs))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_quick_item_cleaned(self, res: StorageCleanupResult) -> None:
        self._status_labels[res.item.id].configure(
            text=f"{format_bytes(res.freed_bytes)} 확보",
            text_color=theme.ACCENT_GREEN,
        )
        msg = (
            f"[정리] {res.item.name}: {format_bytes(res.freed_bytes)} 확보 "
            f"(삭제 {res.deleted_files:,}개, 건너뜀 {res.skipped_files:,}개)"
        )
        if res.note:
            msg += f" — {res.note}"
        self._append_quick_log(msg)

    def _on_quick_clean_done(self, results: List[StorageCleanupResult]) -> None:
        total_freed = sum(r.freed_bytes for r in results)
        self._append_quick_log(f"정리 완료: 총 {format_bytes(total_freed)} 확보")
        self._set_quick_busy(False)
        self.refresh_drives()
        self.scan_quick_items()

    def _set_quick_busy(self, busy: bool, banner: str | None = None) -> None:
        self._cleanup_busy = busy
        state = "disabled" if busy else "normal"
        self.quick_scan_btn.configure(state=state)
        self.quick_clean_btn.configure(state=state)
        self.quick_toggle_btn.configure(state=state)
        if banner:
            self.quick_total_lbl.configure(text=banner)

    def _append_quick_log(self, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.quick_log.configure(state="normal")
        self.quick_log.insert("end", f"[{ts}] {text}\n")
        self.quick_log.see("end")
        self.quick_log.configure(state="disabled")

    # ── 대용량 파일 탐색 & 안전 삭제 로직 ────────────────────────────────

    def _on_scope_changed(self, selected: str) -> None:
        if selected == "직접 폴더 선택...":
            folder = filedialog.askdirectory(parent=self, title="대용량 파일을 탐색할 폴더 선택")
            if folder:
                self._custom_scan_dir = Path(folder)
                self.large_status_lbl.configure(text=f"선택된 탐색 폴더: {self._custom_scan_dir}")
            else:
                self._custom_scan_dir = None
                if self._presets:
                    self.scope_menu.set(self._presets[0][0])

    def _resolve_scan_roots(self) -> tuple[List[Path], bool]:
        selected = self.scope_menu.get()
        if selected == "직접 폴더 선택...":
            if self._custom_scan_dir and self._custom_scan_dir.exists():
                return [self._custom_scan_dir], False
            folder = filedialog.askdirectory(parent=self, title="대용량 파일을 탐색할 폴더 선택")
            if folder:
                self._custom_scan_dir = Path(folder)
                return [self._custom_scan_dir], False
            return [], False

        for label, paths in self._presets:
            if label == selected:
                return paths, True
        return [Path.home() / "Downloads"], True

    def _toggle_large_scan(self) -> None:
        if self._large_scanning:
            self._large_cancel_event.set()
            self.large_status_lbl.configure(text="스캔을 중단하고 있습니다...")
            return

        roots, skip_protected = self._resolve_scan_roots()
        if not roots:
            return

        min_bytes = SIZE_THRESHOLDS.get(self.threshold_menu.get(), 100 * 1024 * 1024)
        self._large_scanning = True
        self._large_cancel_event.clear()
        self.large_scan_btn.configure(
            text="스캔 중지",
            fg_color=theme.ACCENT_RED,
            hover_color=theme.ACCENT_RED_HOVER,
        )
        self.scope_menu.configure(state="disabled")
        self.threshold_menu.configure(state="disabled")
        self.large_status_lbl.configure(text="파일 시스템을 스캔하고 있습니다...")

        def on_progress(scanned: int, found: int) -> None:
            if not self._destroyed:
                try:
                    self.after(
                        0,
                        lambda s=scanned, f=found: self.large_status_lbl.configure(
                            text=f"스캔 중... {s:,}개 파일 검사 · 기준 이상 {f:,}개 발견"
                        ),
                    )
                except Exception:
                    pass

        def worker() -> None:
            results = self.optimizer.find_large_files(
                roots=roots,
                min_size_bytes=min_bytes,
                limit=30,
                skip_protected_dirs=skip_protected,
                cancel_event=self._large_cancel_event,
                on_progress=on_progress,
            )
            if not self._destroyed:
                try:
                    self.after(0, lambda rs=results: self._on_large_scan_done(rs))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_large_scan_done(self, results: List[LargeFileEntry]) -> None:
        self._large_scanning = False
        self._large_results = results
        self.large_scan_btn.configure(
            text="대용량 파일 스캔",
            fg_color=theme.ACCENT_BLUE,
            hover_color=theme.ACCENT_BLUE_HOVER,
        )
        self.scope_menu.configure(state="normal")
        self.threshold_menu.configure(state="normal")

        total_size = sum(f.size_bytes for f in results)
        prefix = "스캔 중단됨 · " if self._large_cancel_event.is_set() else "스캔 완료 · "
        self.large_status_lbl.configure(
            text=f"{prefix}상위 {len(results)}개 대용량 파일 표시 (합계 {format_bytes(total_size)})"
        )
        self._render_large_results()

    def _render_large_results(self) -> None:
        for child in self.large_list_scroll.winfo_children():
            child.destroy()

        if not self._large_results:
            tk.Label(
                self.large_list_scroll,
                text="선택한 범위에서 기준 용량 이상인 파일을 찾지 못했습니다.",
                font=theme.tk_font(10),
                bg=theme.BG_CARD,
                fg=theme.TEXT_MUTED,
            ).grid(row=0, column=0, pady=36)
            return

        for idx, entry in enumerate(self._large_results):
            row_bg = theme.BG_CARD if idx % 2 == 0 else theme.BG_ROW_ALT
            row = tk.Frame(self.large_list_scroll, bg=row_bg, bd=0, highlightthickness=0)
            row.grid(row=idx, column=0, sticky="ew", padx=4, pady=1)
            row.grid_columnconfigure(1, weight=1)

            size_color = theme.ACCENT_RED if entry.size_bytes >= 1024**3 else theme.TEXT_PRIMARY
            tk.Label(
                row,
                text=format_bytes(entry.size_bytes),
                font=theme.tk_font(9, bold=True),
                bg=row_bg,
                fg=size_color,
                width=11,
                anchor="w",
            ).grid(row=0, column=0, rowspan=2, padx=(10, 6), pady=6, sticky="w")

            mod_str = datetime.fromtimestamp(entry.modified_ts).strftime("%Y-%m-%d")
            tk.Label(
                row,
                text=entry.name,
                font=theme.tk_font(9, bold=True),
                bg=row_bg,
                fg=theme.TEXT_PRIMARY,
                anchor="w",
            ).grid(row=0, column=1, sticky="ew", pady=(5, 0))

            tk.Label(
                row,
                text=f"{entry.parent_dir} · {mod_str}",
                font=theme.tk_font(8),
                bg=row_bg,
                fg=theme.TEXT_MUTED,
                anchor="w",
            ).grid(row=1, column=1, sticky="ew", pady=(0, 5))

            theme.make_flat_button(
                row,
                text="폴더",
                bg=theme.BG_SURFACE,
                hover_bg=theme.BG_HOVER,
                fg=theme.TEXT_SECONDARY,
                border=theme.BORDER_CONTROL,
                font_size=8,
                bold=False,
                padx=8,
                pady=3,
                command=lambda p=entry.path: self._reveal_file(p),
            ).grid(row=0, column=2, rowspan=2, padx=(8, 6), pady=5)

            theme.make_flat_button(
                row,
                text="휴지통 이동",
                bg=theme.BG_SURFACE,
                hover_bg=theme.ACCENT_RED,
                fg=theme.TEXT_PRIMARY,
                border=theme.BORDER_CONTROL,
                font_size=8,
                bold=False,
                padx=8,
                pady=3,
                command=lambda e=entry: self._trash_large_file(e),
            ).grid(row=0, column=3, rowspan=2, padx=(0, 10), pady=5)

    def _reveal_file(self, path: Path) -> None:
        if not reveal_in_explorer(path):
            messagebox.showwarning("열기 실패", f"파일 위치를 열 수 없습니다:\n{path}", parent=self)

    def _trash_large_file(self, entry: LargeFileEntry) -> None:
        if not messagebox.askyesno(
            "휴지통으로 안전 이동",
            f"아래 파일을 휴지통으로 이동할까요?\n\n"
            f"파일: {entry.name}\n"
            f"크기: {format_bytes(entry.size_bytes)}\n"
            f"위치: {entry.parent_dir}\n\n"
            f"※ 영구 삭제가 아닌 휴지통 이동이므로 필요 시 복구할 수 있습니다.",
            parent=self,
        ):
            return

        ok, msg = move_to_recycle_bin(entry.path)
        if not ok:
            messagebox.showerror("이동 실패", msg, parent=self)
            return

        self._large_results = [f for f in self._large_results if f.path != entry.path]
        self._render_large_results()
        total_size = sum(f.size_bytes for f in self._large_results)
        self.large_status_lbl.configure(
            text=f"'{entry.name}' ({format_bytes(entry.size_bytes)}) 휴지통 이동 완료 · 남은 목록 {len(self._large_results)}개 ({format_bytes(total_size)})"
        )
        self.refresh_drives()

    # ── Windows 내장 도구 바로가기 ──────────────────────────────────────

    def _launch_cleanmgr(self) -> None:
        if not open_windows_disk_cleanup("C"):
            messagebox.showwarning("실행 실패", "Windows 디스크 정리 도구를 실행할 수 없습니다.", parent=self)

    def _launch_storage_settings(self) -> None:
        if not open_windows_storage_settings():
            messagebox.showwarning("실행 실패", "Windows 저장소 설정을 열 수 없습니다.", parent=self)
