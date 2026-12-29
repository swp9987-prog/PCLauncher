# PCLauncher — 원클릭 PC 관리 & 모드 전환 데스크톱 앱

Windows 환경에서 원클릭으로 **게임 모드 / 작업 모드 / 커스텀 모드**를 전환하고, **실시간 PC 자원 상태(CPU·RAM·C: 디스크·가동 시간·메모리 TOP 5)** 확인 및 **안전 캐시 정리**를 수행할 수 있는 가볍고 깔끔한 한국어 다크모드 데스크톱 GUI 앱입니다.

---

## 주요 기능

### 1. 실시간 PC 상태 대시보드 & RAM 정리 팝업
- **CPU 사용률**, **RAM 사용량 / 총량 / 여유량**, **C: 드라이브 여유 공간**, **PC 연속 가동 시간(Uptime)**을 카드와 프로그레스 바로 시각화합니다.
- 현재 **메모리 점유 상위 프로세스 TOP 5**를 실시간 표시합니다.
- **2.5초 주기 자동 갱신**(스위치로 ON/OFF 가능)과 **수동 새로고침**을 지원하며, 백그라운드 스레드 수집으로 UI 버벅임이 없습니다.
- `메모리 (RAM)` 카드 우측의 **`정리`** 버튼을 누르면 **「RAM 정리」 팝업**이 열리며, Chrome·Discord·VS Code 같은 멀티 프로세스 앱의 RAM을 합산해 보여주고 Windows 시스템 프로세스는 자동 보호한 채 선택한 일반 앱만 안전하게 종료합니다.

### 2. 원클릭 모드 전환 & 범용 앱 · 게임 라이브러리
- **원클릭 모드 (게임 · 작업 · 커스텀):**
  - 최초 실행 시 PC에 실제로 설치된 프로그램(Steam, Discord, Riot Client, Battle.net, VS Code, Chrome, Edge 등)을 자동 탐지해 기본 프리셋을 생성합니다.
  - GUI 내에서 모드를 자유롭게 **추가 / 편집 / 삭제**할 수 있으며, 설정은 프로젝트 루트의 `modes.json`에 영구 저장됩니다.
  - 설치 경로를 몰라도 **PC에 설치된 앱·게임 및 현재 실행 중인 앱 목록**에서 검색해 **클릭 한 번으로 추가·제거**할 수 있으며, 웹 URL(프리셋 포함)·폴더·직접 `.exe` 지정도 지원합니다.
  - 종료할 앱 역시 시스템 프로세스를 제외하고 현재 실행 중이거나 설치된 앱 목록에서 검색해 원클릭으로 지정할 수 있습니다.
  - 실행 중이지 않은 프로세스를 종료하려 할 때 에러 없이 안전하게 건너뛰며, 모든 작업 결과를 **실행 결과 로그**에 기록합니다.
- **앱 · 게임 라이브러리 (모드 전환 하위 분류):**
  - Steam · Epic Games · Riot Games · Battle.net · Nexon 설치 게임, 시작 메뉴·바탕화면 앱, 그리고 **Microsoft Store(UWP) 앱(`shell:AppsFolder`)**까지 통합 스캔해 **게임 · 개발 · 브라우저 · 커뮤니케이션 · 미디어 · 문서 · 유틸리티 · 기타** 카테고리로 자동 분류합니다.
  - **`+ 앱 추가`** 버튼으로 바로가기가 없는 포터블(`.exe`), 바로가기(`.lnk`), URL을 라이브러리에 직접 영구 등록·삭제할 수 있으며, **`+ 새 카테고리`**와 **`분류 ▾`**로 나만의 카테고리를 자유롭게 관리할 수 있습니다 (`categories.json` 영구 저장).
  - `게임` 카테고리 선택 시 플랫폼별 필터(Steam·Riot·Battle.net·Epic·Nexon)와 설치 용량(Steam/Epic)을 함께 표시하며, 모든 항목에 대해 **원클릭 실행**, **원하는 모드(게임/작업/커스텀)에 바로 등록/해제**, **설치 폴더 열기**를 지원합니다.

### 3. 원클릭 안전 캐시 정리
- 아래 4개 경로의 누적 용량과 파일 수를 스캔해 표시하고, 체크한 항목만 안전하게 정리합니다.
  - `%LOCALAPPDATA%\Temp` (Windows 사용자 임시 파일)
  - `%LOCALAPPDATA%\NVIDIA\DXCache` (NVIDIA DirectX 셰이더 캐시)
  - `%LOCALAPPDATA%\D3DSCache` (Direct3D 셰이더 캐시)
  - `C:\ProgramData\NVIDIA Corporation\Downloader` (NVIDIA 드라이버 다운로드 캐시)
- 현재 실행 중인 앱이 점유(잠금) 중이거나 권한이 필요한 파일은 에러 없이 건너뛰고, 확보된 용량과 삭제/건너뛴 파일 수를 리포트로 표시합니다.

### 4. 드라이브 용량 확보
- **로컬 드라이브 현황:** 연결된 드라이브의 사용률과 여유 공간을 한눈에 확인하고, Windows 내장 **디스크 정리(`cleanmgr`)** 및 **저장소 설정(저장소 센스)**을 원클릭으로 열 수 있습니다.
- **빠른 공간 확보:** Windows 휴지통 용량 조회·비우기, Chrome/Edge 순수 웹 캐시(로그인·북마크 안전 보존), 앱 크래시 덤프, Python `pip` 캐시, `C:\Windows\Temp`를 스캔하고 선택 항목만 안전하게 정리합니다.
- **대용량 파일 찾기 (안전 삭제):** 다운로드·사용자 폴더·지정 폴더에서 기준 용량(`50MB`~`1GB+`) 이상 대용량 파일 TOP 30을 빠르게 스캔해 용량 순으로 보여줍니다. 각 파일은 **탐색기에서 위치 열기** 또는 영구 삭제가 아닌 **휴지통으로 안전 이동(복구 가능)**할 수 있습니다.

---

## 실행 환경 및 기술 스택
- **OS:** Windows 10 / 11
- **Python:** Python 3.10+ (본 환경: Python 3.13.14)
- **라이브러리:** `customtkinter`, `psutil`

---

## 설치 및 실행 방법

### 방법 1: 더블클릭으로 바로 실행 (권장 — 콘솔 창 없음)
- **`PCLauncher.vbs`** 파일을 더블클릭하면 검은 콘솔 창 없이 앱이 즉시 실행됩니다.
- 바탕화면 바로가기를 만들어 두면 편리합니다.

### 방법 2: 배치 파일로 실행 (최초 `.venv` 자동 초기화 포함)
- **`PCLauncher.bat`** 파일을 더블클릭하면 `.venv`가 없을 때 자동으로 생성·설치한 뒤 콘솔 창 없이 앱을 실행합니다.
- 로그나 오류 확인이 필요한 경우 터미널에서 아래처럼 실행할 수 있습니다.
  ```powershell
  .\PCLauncher.bat --console
  ```

### 방법 3: 수동 설치 및 터미널 실행
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\pythonw.exe main.py
```

---

## 프로젝트 구조
```text
PCLauncher/
├── main.py                     # 앱 진입점 (--smoke-test 옵션 지원)
├── PCLauncher.vbs              # 콘솔 창 없는 더블클릭 런처
├── PCLauncher.bat              # 자동 환경 구성 포함 배치 런처
├── modes.json                  # 사용자 모드 설정 (최초 실행 시 자동 생성)
├── categories.json             # 사용자 커스텀 카테고리 및 앱 분류 설정 (변경 시 자동 생성)
├── requirements.txt            # Python 의존성
├── pclauncher/
│   ├── utils.py                # 용량/시간 포맷, 경로 확장, Windows DPI 설정
│   ├── system_monitor.py       # psutil 기반 CPU/RAM/디스크/Uptime/TOP 5 모니터
│   ├── app_detector.py         # 설치된 앱·바로가기 및 실행 중인 앱 자동 탐지
│   ├── game_scanner.py         # Steam·Epic·Riot·Battle.net·Nexon 설치 게임 자동 스캐너
│   ├── app_catalog.py          # 범용 앱·게임 통합 카테고리 분류 및 커스텀 카테고리 관리
│   ├── mode_manager.py         # 모드 CRUD, modes.json 저장, 안전한 실행/종료
│   ├── cache_cleaner.py        # 4개 캐시 경로 스캔 및 안전 정리
│   ├── storage_optimizer.py    # 드라이브 현황, 휴지통·브라우저 캐시 정리, 대용량 파일 탐색
│   └── ui/
│       ├── theme.py            # 다크모드 색상, 맑은 고딕 폰트, 경량 위젯 및 스크롤 최적화
│       ├── app.py              # 메인 윈도우 및 무지연(tkraise) 사이드바 내비게이션
│       ├── dashboard_view.py   # 실시간 PC 상태 대시보드 뷰
│       ├── ram_cleaner_dialog.py # 앱별 RAM 합산 조회 및 선택 안전 종료 팝업
│       ├── modes_view.py       # 원클릭 모드 전환 + 하위 라이브러리 탭 컨테이너
│       ├── library_view.py     # 범용 앱 · 게임 카테고리 라이브러리 뷰
│       ├── mode_editor.py      # 모드 추가/편집 모달 다이얼로그 (설치 앱·게임 검색 선택)
│       ├── cache_view.py       # 안전 캐시 정리 뷰
│       └── storage_view.py     # 드라이브 용량 확보 뷰 (빠른 정리 + 대용량 파일 찾기)
└── tests/                      # 단위 테스트 모음 (pytest)
```

---

## 테스트 실행
```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe main.py --smoke-test
```

---

## 참고 및 주의사항
- `C:\ProgramData\NVIDIA Corporation\Downloader` 등 일부 시스템 폴더 내부 파일은 관리자 권한이 필요할 수 있으며, 권한이 없는 파일은 오류 없이 자동으로 건너뜁니다.
- 게임 모드/작업 모드 전환 시 종료 대상 프로세스를 `편집` 화면에서 본인 사용 습관에 맞게 자유롭게 수정할 수 있습니다.
