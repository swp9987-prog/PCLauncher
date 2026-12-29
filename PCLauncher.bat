@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "VENV_DIR=%~dp0.venv"
set "PYTHON_EXE=%VENV_DIR%\Scripts\python.exe"
set "PYTHONW_EXE=%VENV_DIR%\Scripts\pythonw.exe"

if not exist "%PYTHON_EXE%" (
    echo [PCLauncher] .venv 가상환경을 생성하고 필수 패키지를 설치합니다...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [오류] Python 가상환경 생성에 실패했습니다. Python 3.10+ 설치 여부를 확인하세요.
        pause
        exit /b 1
    )
    "%PYTHON_EXE%" -m pip install --upgrade pip
    "%PYTHON_EXE%" -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 (
        echo [오류] 필수 패키지 설치에 실패했습니다.
        pause
        exit /b 1
    )
)

if /I "%~1"=="--console" (
    "%PYTHON_EXE%" "%~dp0main.py"
    exit /b %ERRORLEVEL%
)

if exist "%PYTHONW_EXE%" (
    start "" "%PYTHONW_EXE%" "%~dp0main.py"
) else (
    start "" "%PYTHON_EXE%" "%~dp0main.py"
)
endlocal
