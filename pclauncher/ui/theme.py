"""Windows 11 Fluent / PowerToys 스타일 흑연 다크 디자인 시스템 및 경량 위젯 헬퍼."""

from __future__ import annotations

import ctypes
import os
import tkinter as tk
from contextlib import contextmanager
from typing import Callable, Iterator

import customtkinter as ctk

# ── Windows 11 Mica / Neutral Graphite 다크 팔레트 ───────────────────────
BG_WINDOW = "#191919"      # 기본 캔버스 (순수 흑연)
BG_SIDEBAR = "#141414"     # 사이드바 / 타이틀바 연동 톤
BG_CARD = "#202020"        # 섹션 / 카드 레이어
BG_SURFACE = "#292929"     # 입력창 / 보조 버튼 기본 표면
BG_HOVER = "#333333"       # 호버 표면
BG_ROW_ALT = "#242424"     # 리스트 교차 행
BG_SELECTED = "#262626"    # 활성 네비 / 선택 행 배경
BG_TINT_ACTIVE = "#1E2A38" # 선택/등록 완료 은은한 블루 틴트
BG_TINT_DANGER = "#2F2020" # 종료 대상 은은한 레드 틴트

BORDER_SUBTLE = "#2D2D2D"  # 1px 헤어라인 구분선
BORDER_CONTROL = "#3A3A3A" # 버튼/입력창 테두리

TEXT_PRIMARY = "#F0F0F0"
TEXT_SECONDARY = "#9E9EA3"
TEXT_MUTED = "#6E6E73"

# 단일 포인트 컬러 (Windows 11 Fluent Blue — 핵심 1차 버튼·활성 인디케이터 전용)
ACCENT = "#2979CC"
ACCENT_HOVER = "#3588DC"
ACCENT_INDICATOR = "#4CC2FF"  # 사이드바 3px 세로 인디케이터

# 하위 호환 별칭 (모든 곳에서 원색 남발 없이 절제된 톤으로 매핑)
ACCENT_BLUE = ACCENT
ACCENT_BLUE_HOVER = ACCENT_HOVER
ACCENT_PURPLE = ACCENT
ACCENT_PURPLE_HOVER = ACCENT_HOVER
ACCENT_GREEN = "#2E7D5B"
ACCENT_GREEN_HOVER = "#38916A"
ACCENT_AMBER = "#C69026"
ACCENT_RED = "#C44545"
ACCENT_RED_HOVER = "#D65555"
ACCENT_CYAN = "#6CB6FF"

# 모드 포인트 색상 (원색 대신 차분한 톤다운 스와치)
MODE_ACCENT_PRESETS = [
    ("블루", "#2979CC"),
    ("슬레이트", "#52627A"),
    ("그린", "#2E7D5B"),
    ("앰버", "#A67C2E"),
    ("로즈", "#A64B5A"),
    ("바이올렛", "#6B5CA5"),
]

# 플랫폼 배지 — 무지개 원색 대신 차분한 중립 칩으로 통일
PLATFORM_COLORS = {
    "Steam": "#2B2B2B",
    "Epic Games": "#2B2B2B",
    "Riot Games": "#2B2B2B",
    "Battle.net": "#2B2B2B",
    "Nexon": "#2B2B2B",
}

RADIUS_CARD = 6
RADIUS_CTRL = 4

KOREAN_FONT_FAMILY = "맑은 고딕"


def font(size: int = 12, bold: bool = False) -> ctk.CTkFont:
    """한국어 친화적 CTkFont 생성 헬퍼."""
    return ctk.CTkFont(
        family=KOREAN_FONT_FAMILY,
        size=size,
        weight="bold" if bold else "normal",
    )


def tk_font(size: int = 9, bold: bool = False) -> tuple[str, int, str]:
    """스크롤 리스트 내 경량 네이티브 tk 위젯용 폰트 튜플."""
    return (KOREAN_FONT_FAMILY, size, "bold" if bold else "normal")


def usage_color(percent: float) -> str:
    """사용률(%)에 따라 차분한 상태 색상을 반환합니다."""
    if percent >= 85.0:
        return ACCENT_RED
    if percent >= 70.0:
        return ACCENT_AMBER
    return ACCENT_INDICATOR


def darken_hex(hex_color: str, factor: float = 0.88) -> str:
    """HEX 색상을 미세하게 조정해 호버 색상을 계산합니다."""
    raw = hex_color.lstrip("#")
    if len(raw) != 6:
        return ACCENT_HOVER
    try:
        r = max(0, min(255, int(int(raw[0:2], 16) * factor)))
        g = max(0, min(255, int(int(raw[2:4], 16) * factor)))
        b = max(0, min(255, int(int(raw[4:6], 16) * factor)))
        return f"#{r:02X}{g:02X}{b:02X}"
    except ValueError:
        return ACCENT_HOVER


def apply_win11_titlebar(window: tk.Misc, caption_hex: str = BG_SIDEBAR) -> None:
    """Windows 11 네이티브 다크 타이틀바 및 캡션 색상을 앱 배경과 일체화합니다."""
    if os.name != "nt":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        dark = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))

        # DWMWA_CAPTION_COLOR = 35 (COLORREF: 0x00BBGGRR)
        raw = caption_hex.lstrip("#")
        if len(raw) == 6:
            r, g, b = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
            colorref = ctypes.c_int((b << 16) | (g << 8) | r)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))
    except Exception:
        pass


def tune_scrollable_frame(scroll_frame: ctk.CTkScrollableFrame, increment: int = 3) -> None:
    """CTkScrollableFrame의 마우스 휠 스크롤 반응 속도를 쾌적하게 조정합니다."""
    try:
        scroll_frame._parent_canvas.configure(yscrollincrement=increment)
    except Exception:
        pass


def reset_scroll_position(scroll_frame: ctk.CTkScrollableFrame) -> None:
    """스크롤 영역 크기를 재계산하고 스크롤을 맨 위로 초기화합니다."""
    try:
        scroll_frame.update_idletasks()
        canvas = scroll_frame._parent_canvas
        bbox = canvas.bbox("all")
        if bbox is not None:
            canvas.configure(scrollregion=bbox)
        canvas.yview_moveto(0.0)
    except Exception:
        pass


@contextmanager
def freeze_redraw(widget: tk.Misc) -> Iterator[None]:
    """Windows WM_SETREDRAW로 갱신 중 중간 페인트를 막고 완료 후 일괄 렌더링합니다."""
    hwnd = 0
    if os.name == "nt":
        try:
            hwnd = int(widget.winfo_id())
            if hwnd:
                ctypes.windll.user32.SendMessageW(hwnd, 0x000B, 0, 0)
        except Exception:
            hwnd = 0
    try:
        yield
        try:
            widget.update_idletasks()
        except Exception:
            pass
    finally:
        if hwnd:
            try:
                ctypes.windll.user32.SendMessageW(hwnd, 0x000B, 1, 0)
                ctypes.windll.user32.RedrawWindow(hwnd, None, None, 0x01 | 0x04 | 0x80 | 0x100 | 0x400)
            except Exception:
                pass


def make_flat_button(
    parent: tk.Misc,
    text: str,
    command: Callable[[], None],
    bg: str = BG_SURFACE,
    hover_bg: str | None = None,
    fg: str = TEXT_PRIMARY,
    font_size: int = 9,
    bold: bool = False,
    padx: int = 10,
    pady: int = 4,
    width: int | None = None,
    border: str | None = BORDER_CONTROL,
) -> tk.Button:
    """Windows 11 스타일의 단정한 경량 플랫 버튼 (1px 테두리 옵션 지원)."""
    hover = hover_bg or (BG_HOVER if bg in (BG_SURFACE, BG_CARD) else darken_hex(bg, 0.88))
    kwargs: dict = {
        "text": text,
        "command": command,
        "bg": bg,
        "fg": fg,
        "activebackground": hover,
        "activeforeground": fg,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 1 if border else 0,
        "highlightbackground": border or bg,
        "highlightcolor": border or bg,
        "cursor": "hand2",
        "font": tk_font(font_size, bold=bold),
        "padx": padx,
        "pady": pady,
    }
    if width is not None:
        kwargs["width"] = width

    btn = tk.Button(parent, **kwargs)
    btn._normal_bg = bg  # type: ignore[attr-defined]
    btn._hover_bg = hover  # type: ignore[attr-defined]

    def _on_enter(_e: tk.Event) -> None:
        btn.configure(bg=btn._hover_bg)  # type: ignore[attr-defined]

    def _on_leave(_e: tk.Event) -> None:
        btn.configure(bg=btn._normal_bg)  # type: ignore[attr-defined]

    btn.bind("<Enter>", _on_enter, add="+")
    btn.bind("<Leave>", _on_leave, add="+")
    return btn


def update_flat_button(
    btn: tk.Button,
    text: str,
    bg: str,
    hover_bg: str,
    fg: str = TEXT_PRIMARY,
    border: str | None = None,
) -> None:
    """경량 플랫 버튼의 텍스트·색상·테두리를 제자리에서 갱신합니다."""
    btn._normal_bg = bg  # type: ignore[attr-defined]
    btn._hover_bg = hover_bg  # type: ignore[attr-defined]
    cfg: dict = {
        "text": text,
        "bg": bg,
        "activebackground": hover_bg,
        "fg": fg,
        "activeforeground": fg,
    }
    if border is not None:
        cfg["highlightbackground"] = border
        cfg["highlightcolor"] = border
    btn.configure(**cfg)
