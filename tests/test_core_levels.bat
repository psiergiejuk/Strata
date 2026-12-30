@echo off
setlocal enabledelayedexpansion
rem Windows equivalent of tests/test_core_levels.sh (zero-Python)
rem Validates Core 0..7 classification, onion_app rules, and std/*.core audit using native .exe tools.

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
cd /d "%ROOT%"

set "STRATAC=%ROOT%\build\win\stratac.exe"
set "CL=%ROOT%\build\win\strata-core-level.exe"
if not exist "%STRATAC%" set "STRATAC=%ROOT%\bin\win\stratac.exe"
if not exist "%CL%" set "CL=%ROOT%\bin\win\strata-core-level.exe"

if not exist "%CL%" (
    echo error: strata-core-level.exe not found - run scripts\bootstrap.bat >&2
    exit /b 1
)

set "TMPDIR=%TEMP%\strata_cl_test_%RANDOM%_%RANDOM%"
mkdir "%TMPDIR%"
set "PASS=0"
set "FAIL=0"

echo === [1/4] Classify all 43 single-file examples (examples\levels\core0..core7) ===
set "EX_CNT=0"
for %%F in ("%ROOT%\examples\levels\core*.core") do (
    set /a EX_CNT+=1
    set "BN=%%~nxF"
    set "LVL=!BN:~4,1!"
    "%CL%" --check-imports -I "%ROOT%" "%%~fF" >"%TMPDIR%\cl.out" 2>&1
    if errorlevel 1 (
        echo   [FAIL] classifier failed on !BN! >&2
        type "%TMPDIR%\cl.out" >&2
        set /a FAIL+=1
    ) else (
        findstr /c:"effective=Core !LVL! " "%TMPDIR%\cl.out" >nul
        if not errorlevel 1 (
            set /a PASS+=1
        ) else (
            echo   [FAIL] wrong effective core on !BN! ^(expected Core !LVL!^) >&2
            type "%TMPDIR%\cl.out" >&2
            set /a FAIL+=1
        )
    )
)
if !EX_CNT! EQU 43 (
    echo   [OK] !EX_CNT!/43 examples classified cleanly
    set /a PASS+=1
) else (
    echo   [FAIL] expected 43 examples, found !EX_CNT! >&2
    set /a FAIL+=1
)

echo === [2/4] Compile & run Core 0/2/3/4/5 level examples natively on Windows ===
set "RUN_OK=0"
set "RUN_TOT=0"
for %%L in (0 2 3 4 5) do (
    for %%F in ("%ROOT%\examples\levels\core%%L_*.core") do (
        set /a RUN_TOT+=1
        set "BN=%%~nF"
        "%STRATAC%" --windows -I "%ROOT%" "%%~fF" "%TMPDIR%\!BN!.exe" >"%TMPDIR%\!BN!.log" 2>&1
        if errorlevel 1 (
            echo   [FAIL] build %%~nxF >&2
            type "%TMPDIR%\!BN!.log" >&2
            set /a FAIL+=1
        ) else (
            "%TMPDIR%\!BN!.exe" >nul 2>&1
            if not errorlevel 1 (
                set /a RUN_OK+=1
                set /a PASS+=1
            ) else (
                echo   [FAIL] run %%~nxF ^(exit !ERRORLEVEL!^) >&2
                set /a FAIL+=1
            )
        )
    )
)
echo   [OK] !RUN_OK!/!RUN_TOT! Windows-portable Core 0/2/3/4/5 examples built and exited 0

echo === [3/4] Multi-file onion_app (6 layers + broken middle link E6010) ===
call :check_onion "low_math.core" 2
call :check_onion "checked_guard.core" 3
call :check_onion "arena_store.core" 4
call :check_onion "scope_report.core" 5
call :check_onion "oop_shape.core" 6
call :check_onion "app_main.core" 7

xcopy /e /i /q "%ROOT%\examples\levels\onion_app" "%TMPDIR%\onion_bad" >nul
> "%TMPDIR%\onion_bad\high6.core" (
    echo @core^(6^)
    echo class Illegal { x: i64 }
)
> "%TMPDIR%\onion_bad\arena_store.core" (
    echo @core^(4^)
    echo import high6
)
"%CL%" --check-imports -I "%ROOT%" -I "%TMPDIR%\onion_bad" "%TMPDIR%\onion_bad\arena_store.core" >"%TMPDIR%\ob.out" 2>&1
set "OB_RC=!ERRORLEVEL!"
findstr /c:"[E6010]" "%TMPDIR%\ob.out" >nul
if not errorlevel 1 (
    if "!OB_RC!"=="1" (
        echo   [OK] onion_app classifies 6/6 and catches broken middle link [E6010]
        set /a PASS+=1
    ) else (
        echo   [FAIL] broken onion link returned rc=!OB_RC! instead of 1 >&2
        set /a FAIL+=1
    )
) else (
    echo   [FAIL] broken onion link did not emit [E6010] >&2
    type "%TMPDIR%\ob.out" >&2
    set /a FAIL+=1
)

echo === [4/4] Audit std\*.core (zero false Core 6/7, E6010, E6900) ===
set "STD_CNT=0"
set "STD_FP=0"
for %%F in ("%ROOT%\std\*.core") do (
    set /a STD_CNT+=1
    "%CL%" --check-imports -I "%ROOT%" "%%~fF" >"%TMPDIR%\std.out" 2>&1
    if errorlevel 1 (
        echo   [FAIL] std audit error on %%~nxF >&2
        type "%TMPDIR%\std.out" >&2
        set /a STD_FP+=1
    ) else (
        findstr /r /c:"Core [67]" /c:"E6010" /c:"E6900" "%TMPDIR%\std.out" >nul
        if not errorlevel 1 (
            echo   [FAIL] unexpected Core 6/7 or E6010/E6900 on %%~nxF >&2
            type "%TMPDIR%\std.out" >&2
            set /a STD_FP+=1
        )
    )
)
if !STD_FP! EQU 0 (
    echo   [OK] !STD_CNT!/!STD_CNT! std\*.core modules passed audit
    set /a PASS+=1
) else (
    set /a FAIL+=!STD_FP!
)

rmdir /s /q "%TMPDIR%" >nul 2>&1
echo === test_core_levels.bat: PASS=!PASS! FAIL=!FAIL! ===
if !FAIL! GTR 0 exit /b 1
exit /b 0

:check_onion
set "OFN=%~1"
set "OLVL=%~2"
"%CL%" --check-imports -I "%ROOT%" -I "%ROOT%\examples\levels\onion_app" "%ROOT%\examples\levels\onion_app\%OFN%" >"%TMPDIR%\on.out" 2>&1
if errorlevel 1 (
    echo   [FAIL] onion_app\%OFN% failed >&2
    type "%TMPDIR%\on.out" >&2
    set /a FAIL+=1
    exit /b 0
)
findstr /c:"effective=Core %OLVL% " "%TMPDIR%\on.out" >nul
if not errorlevel 1 (
    set /a PASS+=1
) else (
    echo   [FAIL] onion_app\%OFN% expected Core %OLVL% >&2
    type "%TMPDIR%\on.out" >&2
    set /a FAIL+=1
)
exit /b 0
