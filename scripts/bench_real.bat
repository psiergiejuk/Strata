@echo off
setlocal enabledelayedexpansion
rem STRATA Real-World CPU Benchmark Runner for Windows x86-64 (zero-Python)
rem Equivalent of scripts/bench_real.sh for native Windows PE32+ binaries.
rem Usage:
rem   scripts\bench_real.bat                run CPU benchmarks & print summary table
rem   scripts\bench_real.bat --print-jsonl  emit JSONL lines for benchmark_log.jsonl import

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
cd /d "%ROOT%"

set "PRINT_JSONL=0"
if /i "%~1"=="--print-jsonl" set "PRINT_JSONL=1"

set "STRATAC=%ROOT%\build\win\stratac.exe"
if not exist "%STRATAC%" set "STRATAC=%ROOT%\bin\win\stratac.exe"
if not exist "%STRATAC%" (
    echo error: stratac.exe not found - run scripts\bootstrap.bat first >&2
    exit /b 1
)

set "OUT_DIR=%ROOT%\build\real_bench_win"
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"

set "COMMIT=unknown"
for /f "delims=" %%C in ('git rev-parse --short HEAD 2^>nul') do set "COMMIT=%%C"
set "HOST_NAME=%COMPUTERNAME%-Win64"
for /f "delims=" %%T in ('powershell -NoProfile -Command "[DateTime]::UtcNow.ToString(\"yyyy-MM-ddTHH:mm:ssZ\")" 2^>nul') do set "TS=%%T"
if not defined TS set "TS=1970-01-01T00:00:00Z"

if "!PRINT_JSONL!"=="0" (
    echo.
    echo === STRATA Real-World Benchmark Suite [Windows PE32+] ^(commit=%COMMIT%, host=%HOST_NAME%^) ===
    echo Benchmark                 Backend    Median_us   p95_us      Metric          Checksum
    echo ------------------------- ---------- ----------- ----------- --------------- ------------
)

set "FAILS=0"
for %%B in (cpu_csv_etl cpu_kv_engine cpu_json_stream cpu_db_engine cpu_db_olap_join cpu_transformer_block) do (
    call :run_one %%B
)

if !FAILS! GTR 0 exit /b 1
exit /b 0

:run_one
set "BNAME=%~1"
set "SRC=%ROOT%\benchmarks\real\%BNAME%.core"
set "BIN=%OUT_DIR%\%BNAME%.exe"
"%STRATAC%" --windows -I "%ROOT%" "%SRC%" "%BIN%" >"%OUT_DIR%\%BNAME%.build.log" 2>&1
if errorlevel 1 (
    echo [ERR] build failed for %BNAME% >&2
    type "%OUT_DIR%\%BNAME%.build.log" >&2
    set /a FAILS+=1
    exit /b 0
)

set "LINE="
for /f "delims=" %%L in ('"%BIN%" 2^>nul ^| findstr /b "REAL_BENCH "') do set "LINE=%%L"
if not defined LINE (
    echo [ERR] no REAL_BENCH output from %BNAME% >&2
    set /a FAILS+=1
    exit /b 0
)

set "BK=cpu"
set "MU=0"
set "PU=0"
set "MT=0"
set "UN=ops/s"
set "CK=0"
for /f "tokens=2-9 delims= " %%A in ("!LINE!") do (
    for %%P in ("%%A" "%%B" "%%C" "%%D" "%%E" "%%F" "%%G" "%%H") do (
        for /f "tokens=1,2 delims==" %%K in ("%%~P") do (
            if "%%K"=="backend" set "BK=%%L"
            if "%%K"=="median_us" set "MU=%%L"
            if "%%K"=="p95_us" set "PU=%%L"
            if "%%K"=="metric" set "MT=%%L"
            if "%%K"=="unit" set "UN=%%L"
            if "%%K"=="checksum" set "CK=%%L"
        )
    )
)

if "!PRINT_JSONL!"=="1" (
    echo {"ts":"%TS%","commit":"%COMMIT%","host":"%HOST_NAME%","backend":"!BK!","bench":"%BNAME%","median_us":!MU!,"p95_us":!PU!,"metric":!MT!,"unit":"!UN!","checksum":"!CK!"}
) else (
    echo %BNAME%    !BK!    !MU! us    !PU! us    !MT! !UN!    !CK!
)
exit /b 0
