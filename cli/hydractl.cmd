@echo off
setlocal EnableExtensions

rem Resolve project/install root (parent of cli\)
set "HYDRA_CLI_DIR=%~dp0"
for %%I in ("%HYDRA_CLI_DIR%..") do set "HYDRA_ROOT=%%~fI"

rem Prepend HYDRA_ROOT to PYTHONPATH without clobbering existing entries
if defined PYTHONPATH (
    set "PYTHONPATH=%HYDRA_ROOT%;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%HYDRA_ROOT%"
)

rem Locate Python executable (HYDRA_PYTHON -> python -> py -3)
set "HYDRA_PY_EXE="
set "HYDRA_PY_ARGS="

if defined HYDRA_PYTHON (
    set "HYDRA_PY_EXE=%HYDRA_PYTHON%"
    goto :invoke
)

where python >nul 2>&1
if not errorlevel 1 (
    set "HYDRA_PY_EXE=python"
    goto :invoke
)

where py >nul 2>&1
if not errorlevel 1 (
    set "HYDRA_PY_EXE=py"
    set "HYDRA_PY_ARGS=-3"
    goto :invoke
)

echo Error: Python 3.12+ not found in PATH. Set HYDRA_PYTHON or install Python 3. >&2
endlocal & exit /b 9009

:invoke
if defined HYDRA_PY_ARGS (
    "%HYDRA_PY_EXE%" %HYDRA_PY_ARGS% -m cli.hydractl %*
) else (
    "%HYDRA_PY_EXE%" -m cli.hydractl %*
)
set "EXIT_CODE=%ERRORLEVEL%"

rem Preserve exact exit code (critical for HydraDesk -wpn returning 1..12)
endlocal & exit /b %EXIT_CODE%
