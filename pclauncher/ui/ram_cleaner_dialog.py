"""RAM 점유 상위 일반 앱 선택 종료 팝업 대화상자 (네이티브 ttk.Treeview 고속 스크롤)."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Dict, List

import customtkinter as ctk
import psutil

from pclauncher.system_monitor import AppMemoryGroup, RamCleanupResult, SystemMonitor
from pclauncher.ui import theme
from pclauncher.utils import format_bytes


RAM_THRESHOLDS = {
    "100 MB 이상": 100 * 1024 * 1024,
    "200 MB 이상": 200 * 1024 * 1024,
    "500 MB 이상": 500 * 1024 * 1024,
    "전체 사용자 앱": 1,
}


class RamCleanerDialog(ctk.CTkToplevel):
    """앱별 합산 RAM 점유량을 단일 네이티브 리스트로 부드럽게 표시하고 안전하게 종료하는 팝업."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        monitor: SystemMonitor,
        on_cleaned: Callable[[], None] | None = None,
        on_close_callback: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master)
        self.monitor = monitor
        self.on_cleaned = on_cleaned
        self.on_close_callback = on_close_callback
        self._destroyed = False
        self._is_busy = False

        self.title("RAM 정리")
        self.geometry("680x560")
        self.minsize(580, 480)
        self.configure(fg_color=theme.BG_WINDOW)
        self.transient(master.winfo_toplevel())
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._close)

        self._groups: List[AppMemoryGroup] = []
        self._group_by_name: Dict[str, AppMemoryGroup] = {}
        self._selected: Dict[str, bool] = {}

        self._configure_treeview_style()
        self._build_ui()
        self.after(20, self._center_on_parent)
        self.after(10, lambda: theme.apply_win11_titlebar(self, theme.BG_WINDOW))
        self.after(40, self.refresh_list)

    def _close(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        if self.on_close_callback:
            try:
                self.on_close_callback()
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

    def _configure_treeview_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "RamDark.Treeview",
            background=theme.BG_CARD,
            fieldbackground=theme.BG_CARD,
            foreground=theme.TEXT_PRIMARY,
            rowheight=34,
            borderwidth=0,
            relief="flat",
            font=theme.tk_font(9),
        )
        style.map(
            "RamDark.Treeview",
            background=[("selected", theme.BG_TINT_ACTIVE)],
            foreground=[("selected", theme.TEXT_PRIMARY)],
        )
        style.configure(
            "RamDark.Treeview.Heading",
            background=theme.BG_SURFACE,
            foreground=theme.TEXT_SECONDARY,
            borderwidth=0,
            relief="flat",
            padding=(8, 6),
            font=theme.tk_font(9, bold=True),
        )
        style.map(
            "RamDark.Treeview.Heading",
            background=[("active", theme.BG_HOVER)],
            foreground=[("active", theme.TEXT_PRIMARY)],
        )
        style.layout("RamDark.Treeview", [("RamDark.Treeview.treearea", {"sticky": "nswe"})])

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # 1) 상단 요약 & 필터 바
        top_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        top_card.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        top_card.grid_columnconfigure(0, weight=1)

        row0 = ctk.CTkFrame(top_card, fg_color="transparent")
        row0.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        row0.grid_columnconfigure(0, weight=1)

        self.ram_summary_lbl = ctk.CTkLabel(
            row0,
            text="메모리 상태 확인 중...",
            font=theme.font(13, bold=True),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self.ram_summary_lbl.grid(row=0, column=0, sticky="w")

        self.threshold_menu = ctk.CTkOptionMenu(
            row0,
            values=list(RAM_THRESHOLDS.keys()),
            width=120,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            button_color=theme.BG_HOVER,
            button_hover_color="#3D3D3D",
            text_color=theme.TEXT_PRIMARY,
            command=lambda _: self.refresh_list(),
        )
        self.threshold_menu.set("100 MB 이상")
        self.threshold_menu.grid(row=0, column=1, padx=(8, 6))

        self.refresh_btn = ctk.CTkButton(
            row0,
            text="새로고침",
            width=72,
            height=28,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self.refresh_list,
        )
        self.refresh_btn.grid(row=0, column=2)

        self.status_lbl = ctk.CTkLabel(
            top_card,
            text="Windows 시스템 프로세스 및 PCLauncher는 자동 보호됩니다. 행을 클릭해 종료할 앱을 선택하세요.",
            font=theme.font(11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        self.status_lbl.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))

        # 2) 단일 네이티브 Treeview 리스트 (60fps 무지연 스크롤)
        list_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            corner_radius=theme.RADIUS_CARD,
            border_width=1,
            border_color=theme.BORDER_SUBTLE,
        )
        list_card.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 10))
        list_card.grid_columnconfigure(0, weight=1)
        list_card.grid_rowconfigure(0, weight=1)

        inner = tk.Frame(list_card, bg=theme.BG_CARD, bd=0, highlightthickness=0)
        inner.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        inner.grid_columnconfigure(0, weight=1)
        inner.grid_rowconfigure(0, weight=1)

        self.tree = ttk.Treeview(
            inner,
            columns=("check", "app", "procs", "mem"),
            show="headings",
            selectmode="none",
            style="RamDark.Treeview",
        )
        self.tree.heading("check", text="선택", anchor="center")
        self.tree.heading("app", text="앱", anchor="w")
        self.tree.heading("procs", text="프로세스", anchor="w")
        self.tree.heading("mem", text="메모리 점유", anchor="e")

        self.tree.column("check", width=52, minwidth=48, stretch=False, anchor="center")
        self.tree.column("app", width=180, minwidth=120, stretch=True, anchor="w")
        self.tree.column("procs", width=210, minwidth=140, stretch=True, anchor="w")
        self.tree.column("mem", width=148, minwidth=120, stretch=False, anchor="e")

        self.tree.tag_configure("even", background=theme.BG_CARD, foreground=theme.TEXT_PRIMARY)
        self.tree.tag_configure("odd", background=theme.BG_ROW_ALT, foreground=theme.TEXT_PRIMARY)
        self.tree.tag_configure("checked", background=theme.BG_TINT_ACTIVE, foreground=theme.ACCENT_INDICATOR)
        self.tree.tag_configure("empty", background=theme.BG_CARD, foreground=theme.TEXT_MUTED)

        scrollbar = ctk.CTkScrollbar(
            inner,
            orientation="vertical",
            command=self.tree.yview,
            fg_color=theme.BG_CARD,
            button_color=theme.BG_SURFACE,
            button_hover_color=theme.BG_HOVER,
        )
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        # 클릭 & 스페이스바 토글, 마우스 휠 직접 처리 (다른 창 CTkScrollableFrame bind_all 간섭 차단)
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<MouseWheel>", self._on_tree_wheel)

        # 3) 하단 선택 요약 및 실행 바
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 14))
        footer.grid_columnconfigure(0, weight=1)

        self.selection_lbl = ctk.CTkLabel(
            footer,
            text="선택 0개",
            font=theme.font(12, bold=True),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        self.selection_lbl.grid(row=0, column=0, sticky="w")

        btn_box = ctk.CTkFrame(footer, fg_color="transparent")
        btn_box.grid(row=0, column=1, sticky="e")

        ctk.CTkButton(
            btn_box,
            text="선택 해제",
            width=76,
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_SECONDARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._clear_selection,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            btn_box,
            text="닫기",
            width=70,
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(11),
            fg_color=theme.BG_SURFACE,
            hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            border_width=1,
            border_color=theme.BORDER_CONTROL,
            command=self._close,
        ).pack(side="left", padx=(0, 6))

        self.terminate_btn = ctk.CTkButton(
            btn_box,
            text="선택 앱 종료",
            width=112,
            height=32,
            corner_radius=theme.RADIUS_CTRL,
            font=theme.font(12, bold=True),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            text_color="#FFFFFF",
            state="disabled",
            command=self._confirm_and_terminate,
        )
        self.terminate_btn.pack(side="left")

    def _on_tree_wheel(self, event: tk.Event) -> str:
        delta = -int(event.delta / 120) * 3
        if delta != 0:
            self.tree.yview_scroll(delta, "units")
        return "break"

    def _on_tree_click(self, event: tk.Event) -> str | None:
        if self._is_busy:
            return "break"
        region = self.tree.identify_region(event.x, event.y)
        if region not in ("cell", "tree"):
            return None
        row_id = self.tree.identify_row(event.y)
        if not row_id or row_id not in self._group_by_name:
            return "break"
        self._toggle_row(row_id)
        return "break"

    def _toggle_row(self, proc_name: str) -> None:
        new_state = not self._selected.get(proc_name, False)
        self._selected[proc_name] = new_state
        self._refresh_row_visual(proc_name)
        self._update_selection_summary()

    def _refresh_row_visual(self, proc_name: str) -> None:
        g = self._group_by_name.get(proc_name)
        if g is None or not self.tree.exists(proc_name):
            return
        is_checked = self._selected.get(proc_name, False)
        idx = self.tree.index(proc_name)
        tag = "checked" if is_checked else ("even" if idx % 2 == 0 else "odd")
        proc_txt = f"{g.process_name} ({g.process_count}개)" if g.process_count > 1 else g.process_name
        mem_txt = f"{format_bytes(g.rss_bytes)}  ({g.memory_percent:.1f}%)"
        self.tree.item(
            proc_name,
            values=("☑" if is_checked else "☐", g.display_name, proc_txt, mem_txt),
            tags=(tag,),
        )

    def refresh_list(self) -> None:
        if self._is_busy or self._destroyed:
            return
        self._set_busy(True)
        min_bytes = RAM_THRESHOLDS.get(self.threshold_menu.get(), 100 * 1024 * 1024)

        def worker() -> None:
            try:
                vm = psutil.virtual_memory()
                groups = self.monitor.get_memory_app_groups(min_bytes=min_bytes, include_protected=False)
            except Exception:
                vm, groups = None, []
            if not self._destroyed:
                try:
                    self.after(0, lambda v=vm, g=groups: self._on_loaded(v, g))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_loaded(self, vm: object | None, groups: List[AppMemoryGroup]) -> None:
        self._set_busy(False)
        if self._destroyed:
            return
        if vm is not None:
            self.ram_summary_lbl.configure(
                text=(
                    f"RAM {vm.percent:.1f}%  ·  "  # type: ignore[attr-defined]
                    f"사용 {format_bytes(vm.used)} / 총 {format_bytes(vm.total)} "  # type: ignore[attr-defined]
                    f"(여유 {format_bytes(vm.available)})"  # type: ignore[attr-defined]
                )
            )

        self._groups = groups
        self._group_by_name = {g.process_name: g for g in groups}
        self._selected.clear()
        self._render_rows()
        self._update_selection_summary()

    def _render_rows(self) -> None:
        existing = self.tree.get_children()
        if existing:
            self.tree.delete(*existing)

        if not self._groups:
            self.tree.insert(
                "",
                "end",
                iid="__empty__",
                values=("", "기준 용량 이상을 사용하는 일반 앱이 없습니다.", "", ""),
                tags=("empty",),
            )
            return

        for idx, g in enumerate(self._groups):
            tag = "even" if idx % 2 == 0 else "odd"
            proc_txt = f"{g.process_name} ({g.process_count}개)" if g.process_count > 1 else g.process_name
            mem_txt = f"{format_bytes(g.rss_bytes)}  ({g.memory_percent:.1f}%)"
            self.tree.insert(
                "",
                "end",
                iid=g.process_name,
                values=("☐", g.display_name, proc_txt, mem_txt),
                tags=(tag,),
            )
        self.tree.yview_moveto(0.0)

    def _clear_selection(self) -> None:
        for proc_name, is_on in list(self._selected.items()):
            if is_on:
                self._selected[proc_name] = False
                self._refresh_row_visual(proc_name)
        self._update_selection_summary()

    def _update_selection_summary(self) -> None:
        selected_groups = [g for g in self._groups if self._selected.get(g.process_name)]
        count = len(selected_groups)
        est_bytes = sum(g.rss_bytes for g in selected_groups)
        if count == 0:
            self.selection_lbl.configure(text="선택 0개", text_color=theme.TEXT_MUTED)
            self.terminate_btn.configure(state="disabled")
        else:
            self.selection_lbl.configure(
                text=f"선택 {count}개 · 약 {format_bytes(est_bytes)} 확보 예상",
                text_color=theme.ACCENT_INDICATOR,
            )
            self.terminate_btn.configure(state="normal")

    def _confirm_and_terminate(self) -> None:
        if self._is_busy:
            return
        selected_groups = [g for g in self._groups if self._selected.get(g.process_name)]
        if not selected_groups:
            return

        est_bytes = sum(g.rss_bytes for g in selected_groups)
        names_preview = "\n".join(
            f"• {g.display_name} ({g.process_name} · {format_bytes(g.rss_bytes)})"
            for g in selected_groups[:10]
        )
        if len(selected_groups) > 10:
            names_preview += f"\n• 외 {len(selected_groups) - 10}개 앱"

        if not messagebox.askyesno(
            "선택 앱 종료 확인",
            f"선택한 {len(selected_groups)}개 앱(약 {format_bytes(est_bytes)})을 종료할까요?\n\n"
            f"{names_preview}\n\n"
            "※ 저장하지 않은 문서나 브라우저 작업 내용이 유실될 수 있습니다.",
            parent=self,
        ):
            return

        self._set_busy(True)
        self.status_lbl.configure(text="선택한 앱을 안전하게 종료하고 있습니다...", text_color=theme.TEXT_SECONDARY)
        names = [g.process_name for g in selected_groups]

        def worker() -> None:
            result = self.monitor.terminate_app_groups(names)
            if not self._destroyed:
                try:
                    self.after(0, lambda r=result: self._on_terminate_done(r))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_terminate_done(self, result: RamCleanupResult) -> None:
        self._set_busy(False)
        if self._destroyed:
            return

        self.status_lbl.configure(
            text=(
                f"정리 완료: {result.terminated_apps}개 앱 종료 · "
                f"약 {format_bytes(result.freed_bytes)} 메모리 확보"
            ),
            text_color=theme.ACCENT_INDICATOR,
        )
        if self.on_cleaned:
            self.on_cleaned()
        self.refresh_list()

    def _set_busy(self, busy: bool) -> None:
        self._is_busy = busy
        state = "disabled" if busy else "normal"
        self.refresh_btn.configure(state=state)
        self.threshold_menu.configure(state=state)
        if busy:
            self.terminate_btn.configure(state="disabled")
