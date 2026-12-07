@echo off
setlocal EnableExtensions EnableDelayedExpansion

title HydraDesk Control Launcher

rem Resolve installation/repository root (works from both root\start-hydradesk.cmd and root\installer\start-hydradesk.cmd)
set "SCRIPT_DIR=%~dp0"
if exist "%SCRIPT_DIR%engine\daemon.py" (
    set "HYDRA_ROOT=%SCRIPT_DIR%"
) else (
    for %%I in ("%SCRIPT_DIR%..") do set "HYDRA_ROOT=%%~fI"
)
if "%HYDRA_ROOT:~-1%"=="\" set "HYDRA_ROOT=%HYDRA_ROOT:~0,-1%"

if defined PYTHONPATH (
    set "PYTHONPATH=%HYDRA_ROOT%;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%HYDRA_ROOT%"
)

rem Locate Python executable (HYDRA_PYTHON -> python -> py)
set "PY_EXE="
set "PYW_EXE="
if defined HYDRA_PYTHON (
    set "PY_EXE=%HYDRA_PYTHON%"
) else (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        if not defined PY_EXE set "PY_EXE=%%P"
    )
)
if not defined PY_EXE (
    for /f "delims=" %%P in ('where py 2^>nul') do (
        if not defined PY_EXE set "PY_EXE=%%P"
    )
)
if not defined PY_EXE (
    echo [HydraDesk Control] ERROR: Python 3.12+ not found in PATH.
    pause
    exit /b 1
)

for /f "delims=" %%W in ('where pythonw 2^>nul') do (
    if not defined PYW_EXE set "PYW_EXE=%%W"
)

echo [HydraDesk Control] Root: %HYDRA_ROOT%

rem Inline health-check snippet checking both %LOCALAPPDATA% and %PROGRAMDATA% runtime.json
set "HEALTH_PY=import json,os,urllib.request; ps=[os.path.join(os.environ.get('LOCALAPPDATA',''),'HydraDesk','runtime.json'),os.path.join(os.environ.get('PROGRAMDATA',r'C:\ProgramData'),'HydraDesk','runtime.json')]; d=next((json.load(open(f,encoding='utf-8-sig')) for f in ps if os.path.isfile(f)),{}); h=d.get('host','127.0.0.1'); p=d.get('port',47821); urllib.request.urlopen(f'http://{h}:{p}/api/v1/health',timeout=1.5).read()"

rem 1. Check if daemon or HydraDeskSvc is already healthy; if not, start user-mode daemon
"%PY_EXE%" -c "%HEALTH_PY%" >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [HydraDesk Control] Starting background multiseat daemon...
    if defined PYW_EXE (
        start "" /D "%HYDRA_ROOT%" "%PYW_EXE%" -m engine.daemon
    ) else (
        start "" /B /D "%HYDRA_ROOT%" "%PY_EXE%" -m engine.daemon
    )

    rem Wait up to 15 seconds for /api/v1/health
    set "READY=0"
    for /L %%T in (1,1,15) do (
        if !READY! EQU 0 (
            "%PY_EXE%" -c "%HEALTH_PY%" >nul 2>&1
            if !ERRORLEVEL! EQU 0 (
                set "READY=1"
            ) else (
                timeout /t 1 /nobreak >nul 2>&1
            )
        )
    )
    if !READY! EQU 0 (
        echo [HydraDesk Control] WARN: Daemon did not answer /api/v1/health within 15s; continuing launch...
    ) else (
        echo [HydraDesk Control] Daemon is ready.
    )
) else (
    echo [HydraDesk Control] Daemon is already running.
)

rem 2. Launch HydraTray.exe if built and not already running
set "TRAY_EXE=%HYDRA_ROOT%\ui\native\bin\HydraTray.exe"
if exist "%TRAY_EXE%" (
    tasklist /FI "IMAGENAME eq HydraTray.exe" 2>nul | find /I "HydraTray.exe" >nul 2>&1
    if !ERRORLEVEL! NEQ 0 (
        echo [HydraDesk Control] Launching HydraTray.exe...
        start "" /D "%HYDRA_ROOT%" "%TRAY_EXE%"
    )
)

rem 3. Launch HydraDesk.exe (or fallback to Edge/Browser app URL)
set "CONTROL_EXE=%HYDRA_ROOT%\ui\native\bin\HydraDesk.exe"
if exist "%CONTROL_EXE%" (
    echo [HydraDesk Control] Opening HydraDesk Control desktop window...
    start "" /D "%HYDRA_ROOT%" "%CONTROL_EXE%"
) else (
    echo [HydraDesk Control] Opening HydraDesk Control Web UI...
    "%PY_EXE%" -c "import json,os,webbrowser; ps=[os.path.join(os.environ.get('LOCALAPPDATA',''),'HydraDesk'),os.path.join(os.environ.get('PROGRAMDATA',r'C:\ProgramData'),'HydraDesk')]; ddir=next((d for d in ps if os.path.isfile(os.path.join(d,'runtime.json'))),ps[0]); rt=json.load(open(os.path.join(ddir,'runtime.json'),encoding='utf-8-sig')) if os.path.isfile(os.path.join(ddir,'runtime.json')) else {}; h=rt.get('host','127.0.0.1'); p=rt.get('port',47821); tf=rt.get('token_file') or os.path.join(ddir,'auth.token'); tok=open(tf,encoding='utf-8-sig').read().strip() if os.path.isfile(tf) else ''; webbrowser.open(f'http://{h}:{p}/?token={tok}')"
)

endlocal & exit /b 0
