"""원클릭 안전 캐시 정리 뷰."""

from __future__ import annotations

import threading
from datetime import datetime
from tkinter import messagebox
from typing import Dict, List

import customtkinter as ctk

from pclauncher.cache_cleaner import CacheCleanResult, CacheCleaner, CacheScanResult
from pclauncher.ui import theme
from pclauncher.utils import format_bytes


class CacheView(ctk.CTkFrame):
    """4개 주요 캐시 경로 용량 스캔 및 체크 항목 안전 정리 화면."""

    def __init__(self, master: ctk.CTkBaseClass, cleaner: CacheCleaner) -> None:
        super().__init__(master, fg_color=theme.BG_WINDOW, corner_radius=0)
        self.cleaner = cleaner
        self._is_busy = False
        self._destroyed = False

        self._check_vars: Dict[str, ctk.BooleanVar] = {}
        self._scan_results: Dict[str, CacheScanResult] = {}
        self._size_labels: Dict[str, ctk.CTkLabel] = {}
        self._count_labels: Dict[str, ctk.CTkLabel] = {}
        self._status_labels: Dict[str, ctk.CTkLabel] = {}

        self._build_ui()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # 헤더 (군더더기 부제 제거)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="캐시 정리",
            font=theme.font(18, bold=True),
            text_color=theme.TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")

        btn_col = ctk.CTkFrame(header, fg_color="transparent")
        btn_col.grid(row=0, column=1, sticky="e")

        self.toggle_all_btn = ctk.CTkButton(
            btn_col,
            text="전체 선택",
            width=82,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._toggle_all,
        )
        self.toggle_all_btn.pack(side="left", padx=(0, 6))

        self.scan_btn = ctk.CTkButton(
            btn_col,
            text="다시 스캔",
            width=78,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self.scan_now,
        )
        self.scan_btn.pack(side="left")

        # 요약 & 단일 1차 실행 바
        summary_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        summary_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        summary_card.grid_columnconfigure(0, weight=1)

        info_box = ctk.CTkFrame(summary_card, fg_color="transparent")
        info_box.grid(row=0, column=0, sticky="w", padx=14, pady=10)

        self.total_size_label = ctk.CTkLabel(
            info_box,
            text="스캔 대기 중",
            font=theme.font(15, bold=True),
            text_color=theme.TEXT_PRIMARY,
        )
        self.total_size_label.pack(anchor="w")

        self.selected_size_label = ctk.CTkLabel(
            info_box,
            text="사용 중인 파일은 자동으로 건너뜁니다.",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
        )
        self.selected_size_label.pack(anchor="w", pady=(2, 0))

        self.clean_btn = ctk.CTkButton(
            summary_card,
            text="선택 항목 정리",
            width=126,
            height=34,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color="#FFFFFF",
            command=self._clean_selected,
        )
        self.clean_btn.grid(row=0, column=1, sticky="e", padx=14, pady=10)

        # 캐시 대상 항목 리스트
        targets_frame = ctk.CTkFrame(self, fg_color="transparent")
        targets_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        targets_frame.grid_columnconfigure(0, weight=1)

        for idx, target in enumerate(self.cleaner.targets):
            row_card = ctk.CTkFrame(
                targets_frame,
                fg_color=theme.BG_CARD,
                corner_radius=theme.RADIUS_CARD,
                border_width=1,
                border_color=theme.BORDER_SUBTLE,
            )
            row_card.grid(row=idx, column=0, sticky="ew", pady=(0, 6))
            row_card.grid_columnconfigure(1, weight=1)

            var = ctk.BooleanVar(value=True)
            self._check_vars[target.id] = var

            chk = ctk.CTkCheckBox(
                row_card,
                text="",
                variable=var,
                width=22,
                checkbox_width=18,
                checkbox_height=18,
                corner_radius=3,
                fg_color=theme.ACCENT,
                hover_color=theme.ACCENT_HOVER,
                border_color=theme.BORDER_CONTROL,
                command=self._update_selected_summary,
            )
            chk.grid(row=0, column=0, padx=(14, 10), pady=10)

            text_col = ctk.CTkFrame(row_card, fg_color="transparent")
            text_col.grid(row=0, column=1, sticky="ew", pady=8)

            ctk.CTkLabel(
                text_col,
                text=target.name,
                font=theme.font(12, bold=True),
                text_color=theme.TEXT_PRIMARY,
                anchor="w",
            ).pack(anchor="w")
            ctk.CTkLabel(
                text_col,
                text=str(target.resolved_path),
                font=theme.font(10),
                text_color=theme.TEXT_MUTED,
                anchor="w",
            ).pack(anchor="w")

            right_col = ctk.CTkFrame(row_card, fg_color="transparent")
            right_col.grid(row=0, column=2, sticky="e", padx=14, pady=8)

            size_lbl = ctk.CTkLabel(
                right_col,
                text="--",
                font=theme.font(14, bold=True),
                text_color=theme.TEXT_PRIMARY,
                anchor="e",
            )
            size_lbl.pack(anchor="e")

            count_lbl = ctk.CTkLabel(
                right_col,
                text="",
                font=theme.font(10),
                text_color=theme.TEXT_SECONDARY,
                anchor="e",
            )
            count_lbl.pack(anchor="e")

            status_lbl = ctk.CTkLabel(
                right_col,
                text="",
                font=theme.font(10),
                text_color=theme.TEXT_MUTED,
                anchor="e",
            )
            status_lbl.pack(anchor="e")

            self._size_labels[target.id] = size_lbl
            self._count_labels[target.id] = count_lbl
            self._status_labels[target.id] = status_lbl

        # 정리 로그
        report_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        report_card.grid(row=3, column=0, sticky="nsew")
        report_card.grid_columnconfigure(0, weight=1)
        report_card.grid_rowconfigure(1, weight=1)

        rep_hdr = ctk.CTkFrame(report_card, fg_color="transparent")
        rep_hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 6))
        rep_hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            rep_hdr, text="정리 로그", font=theme.font(12, bold=True), text_color=theme.TEXT_PRIMARY
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            rep_hdr,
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

        self.report_box = ctk.CTkTextbox(
            report_card,
            font=theme.font(11),
            fg_color=theme.BG_SIDEBAR,
            text_color=theme.TEXT_SECONDARY,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
            corner_radius=theme.RADIUS_CTRL,
            wrap="word",
        )
        self.report_box.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 12))
        self.report_box.configure(state="disabled")

    def stop(self) -> None:
        self._destroyed = True

    def scan_now(self) -> None:
        """백그라운드 스레드에서 4개 캐시 경로의 용량을 스캔합니다."""
        if self._is_busy or self._destroyed:
            return
        self._set_busy(True, "캐시 용량을 스캔하고 있습니다...")

        for target in self.cleaner.targets:
            self._count_labels[target.id].configure(text="스캔 중...")
            self._status_labels[target.id].configure(text="")

        def on_progress(res: CacheScanResult) -> None:
            if not self._destroyed:
                try:
                    self.after(0, lambda r=res: self._update_scan_row(r))
                except Exception:
                    pass

        def worker() -> None:
            results = self.cleaner.scan_all(on_progress=on_progress)
            if not self._destroyed:
                try:
                    self.after(0, lambda rs=results: self._on_scan_complete(rs))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _update_scan_row(self, res: CacheScanResult) -> None:
        self._scan_results[res.target.id] = res
        if not res.exists:
            self._size_labels[res.target.id].configure(text="0 B", text_color=theme.TEXT_MUTED)
            self._count_labels[res.target.id].configure(text="경로 없음")
            self._status_labels[res.target.id].configure(text="미존재", text_color=theme.TEXT_MUTED)
            self._check_vars[res.target.id].set(False)
        else:
            self._size_labels[res.target.id].configure(
                text=format_bytes(res.size_bytes),
                text_color=theme.ACCENT_AMBER if res.size_bytes >= 500 * 1024 * 1024 else theme.TEXT_PRIMARY,
            )
            self._count_labels[res.target.id].configure(text=f"{res.file_count:,}개 파일")
            self._status_labels[res.target.id].configure(
                text="정리 가능" if res.file_count > 0 else "비어 있음",
                text_color=theme.ACCENT_CYAN if res.file_count > 0 else theme.TEXT_MUTED,
            )
        self._update_selected_summary()

    def _on_scan_complete(self, results: List[CacheScanResult]) -> None:
        total_bytes = sum(r.size_bytes for r in results)
        total_files = sum(r.file_count for r in results)
        self.total_size_label.configure(
            text=f"전체 스캔 용량: {format_bytes(total_bytes)} ({total_files:,}개 파일)"
        )
        self._set_busy(False)
        self._update_selected_summary()
        self._append_log(f"[스캔 완료] 총 {format_bytes(total_bytes)} ({total_files:,}개 파일) 확인")

    def _update_selected_summary(self) -> None:
        selected_bytes = 0
        selected_count = 0
        for target_id, var in self._check_vars.items():
            if var.get() and target_id in self._scan_results:
                selected_bytes += self._scan_results[target_id].size_bytes
                selected_count += 1
        self.selected_size_label.configure(
            text=f"선택된 {selected_count}개 항목 예상 대상: {format_bytes(selected_bytes)} (사용 중인 파일은 자동 보호)"
        )

    def _toggle_all(self) -> None:
        existing_ids = [
            t.id for t in self.cleaner.targets if self._scan_results.get(t.id, None) is None or self._scan_results[t.id].exists
        ]
        all_checked = all(self._check_vars[tid].get() for tid in existing_ids) if existing_ids else False
        new_val = not all_checked
        for tid in existing_ids:
            self._check_vars[tid].set(new_val)
        self._update_selected_summary()

    def _clean_selected(self) -> None:
        if self._is_busy or self._destroyed:
            return
        selected_ids = [tid for tid, var in self._check_vars.items() if var.get()]
        if not selected_ids:
            messagebox.showinfo("선택 필요", "정리할 캐시 항목을 하나 이상 선택해 주세요.", parent=self)
            return

        selected_names = [t.name for t in self.cleaner.targets if t.id in selected_ids]
        confirm_msg = (
            "다음 캐시 항목의 임시 파일을 안전하게 정리할까요?\n\n"
            + "\n".join(f"• {n}" for n in selected_names)
            + "\n\n※ 현재 실행 중인 앱이 사용 중인 파일은 건너뜁니다."
        )
        if not messagebox.askyesno("안전 캐시 정리 확인", confirm_msg, parent=self):
            return

        self._set_busy(True, "정리 중...")
        self._append_log("캐시 정리 시작")

        def on_progress(res: CacheCleanResult) -> None:
            if not self._destroyed:
                try:
                    self.after(0, lambda r=res: self._on_clean_item_done(r))
                except Exception:
                    pass

        def worker() -> None:
            results = self.cleaner.clean_selected(selected_ids, on_progress=on_progress)
            if not self._destroyed:
                try:
                    self.after(0, lambda rs=results: self._on_clean_complete(rs))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_clean_item_done(self, res: CacheCleanResult) -> None:
        self._status_labels[res.target.id].configure(
            text=f"{format_bytes(res.freed_bytes)} 확보",
            text_color=theme.ACCENT_GREEN,
        )
        msg = (
            f"[정리] {res.target.name}: {format_bytes(res.freed_bytes)} 확보 "
            f"(삭제 {res.deleted_files:,}개, 사용 중 건너뜀 {res.skipped_files:,}개)"
        )
        if res.error:
            msg += f" — 참고: {res.error}"
        self._append_log(msg)

    def _on_clean_complete(self, results: List[CacheCleanResult]) -> None:
        total_freed = sum(r.freed_bytes for r in results)
        total_deleted = sum(r.deleted_files for r in results)
        total_skipped = sum(r.skipped_files for r in results)
        self._append_log(
            f"정리 완료: 총 {format_bytes(total_freed)} 확보 "
            f"(삭제 {total_deleted:,}개 / 건너뜀 {total_skipped:,}개)"
        )
        self._set_busy(False)
        # 정리 후 현재 용량 자동 재스캔
        self.scan_now()

    def _set_busy(self, busy: bool, banner_text: str | None = None) -> None:
        self._is_busy = busy
        state = "disabled" if busy else "normal"
        self.scan_btn.configure(state=state)
        self.clean_btn.configure(state=state)
        self.toggle_all_btn.configure(state=state)
        if banner_text:
            self.total_size_label.configure(text=banner_text)

    def _append_log(self, text: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.report_box.configure(state="normal")
        self.report_box.insert("end", f"[{timestamp}] {text}\n")
        self.report_box.see("end")
        self.report_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self.report_box.configure(state="normal")
        self.report_box.delete("1.0", "end")
        self.report_box.configure(state="disabled")
