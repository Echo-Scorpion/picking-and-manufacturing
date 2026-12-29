@echo off
setlocal
pushd "%~dp0"
set "PYTHONUTF8=1"
set "OMP_NUM_THREADS=1"
set "OPENBLAS_NUM_THREADS=1"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B -m warehouse_sim serve --open
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        python -B -m warehouse_sim serve --open
    ) else (
        py -3 -B -m warehouse_sim serve --open
    )
)
if errorlevel 1 (
    echo Unable to start. Check that Python 3.13 or 3.14 is installed.
    pause
)
popd
endlocal
