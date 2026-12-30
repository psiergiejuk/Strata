@echo off
setlocal enabledelayedexpansion
rem STRATA Native Windows Self-Hosted Bootstrap (zero-Python, zero-MinGW/LLVM)
rem Equivalent of `make bootstrap` + `make win-toolchain` using bin\win\stratac.exe.

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
cd /d "%ROOT%"

if not exist "build\win" mkdir "build\win"

set "SEED="
if exist "build\win\stratac.exe" (
    set "SEED=%ROOT%\build\win\stratac.exe"
) else if exist "bin\win\stratac.exe" (
    set "SEED=%ROOT%\bin\win\stratac.exe"
) else (
    echo error: neither build\win\stratac.exe nor bin\win\stratac.exe found >&2
    exit /b 1
)

echo === [1/3] Assembling compiler\src\*.core -^> build\stratac_all.core ===
rem Strip comments, blank lines, and leading indentation (matches Makefile $(STRATAC_SRC))
powershell -NoProfile -Command ^
  "$parts = Get-ChildItem -Path 'compiler\src\*.core' | Sort-Object Name;" ^
  "$out = New-Object System.Collections.Generic.List[string];" ^
  "foreach ($p in $parts) {" ^
  "  foreach ($line in [System.IO.File]::ReadLines($p.FullName)) {" ^
  "    $t = $line.TrimStart();" ^
  "    if ($t.Length -gt 0 -and -not $t.StartsWith('#')) { $out.Add($t) }" ^
  "  }" ^
  "}" ^
  "[System.IO.File]::WriteAllText('build\stratac_all.core', ($out -join \"`n\") + \"`n\", (New-Object System.Text.UTF8Encoding($false)))"
if errorlevel 1 (
    echo error: failed to assemble build\stratac_all.core >&2
    exit /b 1
)

echo === [2/3] Self-hosting fixed-point bootstrap (seed: %SEED%) ===
set "PREV=%SEED%"
set "ROUND=0"

:stage_loop
set /a ROUND+=1
if !ROUND! GTR 6 (
    echo error: bootstrap did not reach a fixed point after 6 stages >&2
    exit /b 1
)
set "NEXT=%ROOT%\build\win\stratac_n!ROUND!.exe"
echo   [stage !ROUND!] "!PREV!" --windows build\stratac_all.core -^> "!NEXT!"
"!PREV!" --windows "%ROOT%\build\stratac_all.core" "!NEXT!"
if errorlevel 1 (
    echo error: stage !ROUND! compilation failed >&2
    exit /b 1
)
if not exist "!NEXT!" (
    echo error: stage !ROUND! produced no output binary >&2
    exit /b 1
)
fc /b "!PREV!" "!NEXT!" >nul 2>&1
if not errorlevel 1 (
    for %%S in ("!NEXT!") do set "SZ=%%~zS"
    echo   [OK] fixed point reached after !ROUND! stage^(s^) ^(!SZ! B^)
    goto :fixed_point
)
set "PREV=!NEXT!"
goto :stage_loop

:fixed_point
move /y "!NEXT!" "%ROOT%\build\win\stratac.exe" >nul
for /l %%R in (1,1,6) do (
    if exist "%ROOT%\build\win\stratac_n%%R.exe" del /q "%ROOT%\build\win\stratac_n%%R.exe" >nul 2>&1
)

echo === [3/3] Building Windows PE32+ companion tools into build\win\ ===
set "STRATAC=%ROOT%\build\win\stratac.exe"

call :build_tool strata-core-level "-I tools tools\strata_core_level.core"
if errorlevel 1 exit /b 1
call :build_tool strata-c67        "-I tools tools\strata_c67.core"
if errorlevel 1 exit /b 1
call :build_tool strata-doc        "tools\strata_doc.core"
if errorlevel 1 exit /b 1
call :build_tool strata-pack       "tools\strata_pack.core"
if errorlevel 1 exit /b 1
if exist "tools\strata_fmt.core" (
    call :build_tool strata-fmt    "-I tools tools\strata_fmt.core"
    if errorlevel 1 exit /b 1
)

echo.
echo Bootstrapped Windows PE32+ toolchain into build\win\:
dir /b "build\win\*.exe"
exit /b 0

:build_tool
set "TNAME=%~1"
set "TARGS=%~2"
set "TOUT=%ROOT%\build\win\%TNAME%.tmp.exe"
set "TFIN=%ROOT%\build\win\%TNAME%.exe"
echo   [tool] %TNAME%.exe
"%STRATAC%" --windows %TARGS% "%TOUT%"
if errorlevel 1 (
    echo error: failed to compile %TNAME%.exe >&2
    exit /b 1
)
move /y "%TOUT%" "%TFIN%" >nul
exit /b 0
