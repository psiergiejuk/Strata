@echo off
setlocal enabledelayedexpansion
rem STRATA Windows x86-64 native smoke & regression test suite (zero-Python)
rem Equivalent of scripts\test.sh core checks for Windows PE32+.

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
cd /d "%ROOT%"

set "STRATAC=%ROOT%\build\win\stratac.exe"
if not exist "%STRATAC%" set "STRATAC=%ROOT%\bin\win\stratac.exe"
if not exist "%STRATAC%" (
    echo error: stratac.exe not found in build\win\ or bin\win\ - run scripts\bootstrap.bat >&2
    exit /b 1
)

set "TMPDIR=%TEMP%\strata_win_test_%RANDOM%_%RANDOM%"
mkdir "%TMPDIR%"
set "PASS=0"
set "FAIL=0"

echo === STRATA Windows PE32+ Native Test Suite (%STRATAC%) ===

echo.
echo === [1/4] Compiler diagnostics (--check / --json / error reporting) ===
"%STRATAC%" --windows --check --json -I "%ROOT%" "%ROOT%\examples\telemetry_engine.core" >"%TMPDIR%\chk.out" 2>&1
if not errorlevel 1 (
    echo   [OK] check --json telemetry_engine.core
    set /a PASS+=1
) else (
    echo   [FAIL] check --json telemetry_engine.core >&2
    type "%TMPDIR%\chk.out" >&2
    set /a FAIL+=1
)

> "%TMPDIR%\bad.core" echo fn broken^( {
"%STRATAC%" --windows --check "%TMPDIR%\bad.core" >nul 2>&1
if errorlevel 1 (
    echo   [OK] syntax error rejected cleanly
    set /a PASS+=1
) else (
    echo   [FAIL] expected non-zero exit on syntax error >&2
    set /a FAIL+=1
)

echo.
echo === [2/4] Compile & run Windows-compatible examples ===
call :run_example "examples\exit42.core" 42
call :run_example "examples\arith.core" 0
call :run_example "examples\hello.core" 0
call :run_example "examples\fib.core" 0
call :run_example "examples\functions.core" 0
call :run_example "examples\types_f64.core" 0
call :run_example "examples\table_soa.core" 0
call :run_example "examples\core4_demo.core" 0
call :run_example "examples\core5_demo.core" 0
call :run_example "examples\telemetry_engine.core" 0

echo.
echo === [3/4] Core 0..7 level classifier & onion rules ===
if exist "%ROOT%\tests\test_core_levels.bat" (
    call "%ROOT%\tests\test_core_levels.bat"
    if not errorlevel 1 (
        set /a PASS+=1
    ) else (
        set /a FAIL+=1
    )
)

echo.
echo === [4/4] Core 6/7 lowering (strata-c67.exe) ===
if exist "%ROOT%\tests\test_c67.bat" (
    call "%ROOT%\tests\test_c67.bat"
    if not errorlevel 1 (
        set /a PASS+=1
    ) else (
        set /a FAIL+=1
    )
)

rmdir /s /q "%TMPDIR%" >nul 2>&1

echo.
echo === Summary: PASS=!PASS! FAIL=!FAIL! ===
if !FAIL! GTR 0 exit /b 1
exit /b 0

:run_example
set "EX_SRC=%~1"
set "EXP_RC=%~2"
for %%F in ("%EX_SRC%") do set "EX_NAME=%%~nF"
set "EX_BIN=%TMPDIR%\!EX_NAME!.exe"
"%STRATAC%" --windows -I "%ROOT%" "%ROOT%\%EX_SRC%" "!EX_BIN!" >"%TMPDIR%\!EX_NAME!.log" 2>&1
if errorlevel 1 (
    echo   [FAIL] build %EX_SRC% >&2
    type "%TMPDIR%\!EX_NAME!.log" >&2
    set /a FAIL+=1
    exit /b 0
)
"!EX_BIN!" >"%TMPDIR%\!EX_NAME!.out" 2>&1
set "GOT_RC=!ERRORLEVEL!"
if "!GOT_RC!"=="%EXP_RC%" (
    echo   [OK] %EX_SRC% ^(exit !GOT_RC!^)
    set /a PASS+=1
) else (
    echo   [FAIL] %EX_SRC%: expected exit %EXP_RC%, got !GOT_RC! >&2
    type "%TMPDIR%\!EX_NAME!.out" >&2
    set /a FAIL+=1
)
exit /b 0
