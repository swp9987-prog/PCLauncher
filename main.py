"""PCLauncher 진입점 스크립트."""

from __future__ import annotations

import argparse
import sys

from pclauncher.utils import enable_windows_dpi_awareness


def main() -> int:
    parser = argparse.ArgumentParser(description="PCLauncher — 원클릭 PC 관리 & 모드 전환 데스크톱 앱")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="GUI를 초기화하고 각 화면 렌더링을 점검한 뒤 자동으로 종료합니다.",
    )
    args = parser.parse_args()

    enable_windows_dpi_awareness()

    from pclauncher.ui.app import PCLauncherApp

    app = PCLauncherApp()

    if args.smoke_test:
        def run_smoke() -> None:
            app.update_idletasks()
            app.select_tab("modes")
            app.update_idletasks()
            app.modes_view._on_subtab_changed("앱 · 게임 라이브러리 (카테고리별 보기)")
            app.update_idletasks()
            app.modes_view._on_subtab_changed("원클릭 모드 (게임 · 작업 · 커스텀)")
            app.update_idletasks()
            app.select_tab("cache")
            app.update_idletasks()
            app.select_tab("storage")
            app.update_idletasks()
            app.select_tab("dashboard")
            app.update_idletasks()
            app.after(600, app._on_close)

        app.after(400, run_smoke)

    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
