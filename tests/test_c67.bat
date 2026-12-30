@echo off
setlocal enabledelayedexpansion
rem Windows equivalent of tests/test_c67.sh (zero-Python)
rem End-to-end test suite for strata-c67.exe (Core 7 -> Core 6 -> Core 5 -> Windows PE32+).

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
cd /d "%ROOT%"

set "C67=%ROOT%\build\win\strata-c67.exe"
set "STRATAC=%ROOT%\build\win\stratac.exe"
set "CLEVEL=%ROOT%\build\win\strata-core-level.exe"
if not exist "%C67%" set "C67=%ROOT%\bin\win\strata-c67.exe"
if not exist "%STRATAC%" set "STRATAC=%ROOT%\bin\win\stratac.exe"
if not exist "%CLEVEL%" set "CLEVEL=%ROOT%\bin\win\strata-core-level.exe"

if not exist "%C67%" (
    echo error: strata-c67.exe not found - run scripts\bootstrap.bat >&2
    exit /b 1
)

set "TMPDIR=%TEMP%\strata_c67_test_%RANDOM%_%RANDOM%"
mkdir "%TMPDIR%"
set "PASS=0"
set "FAIL=0"

echo === [1/3] Core 6 OOP + interface dyn dispatch + with LIFO deinit + ?? ===
> "%TMPDIR%\c6_oop.core" (
    echo @core^(6^)
    echo import std.arena
    echo var g_deinit_log: i64 = 0
    echo interface Shape {
    echo     fn area^(self^) -^> i64
    echo     fn scale^(self, f: i64^)
    echo }
    echo class Rect : Shape {
    echo     w: i64
    echo     h: i64
    echo     fn init^(self, w: i64, h: i64^) {
    echo         self.w = w
    echo         self.h = h
    echo     }
    echo     fn area^(self^) -^> i64 {
    echo         return self.w * self.h
    echo     }
    echo     fn scale^(self, f: i64^) {
    echo         self.w = self.w * f
    echo         self.h = self.h * f
    echo     }
    echo     deinit {
    echo         g_deinit_log = g_deinit_log * 10 + 1
    echo     }
    echo }
    echo class Square : Shape {
    echo     side: i64
    echo     fn init^(self, s: i64^) {
    echo         self.side = s
    echo     }
    echo     fn area^(self^) -^> i64 {
    echo         return self.side * self.side
    echo     }
    echo     fn scale^(self, f: i64^) {
    echo         self.side = self.side * f
    echo     }
    echo     deinit {
    echo         g_deinit_log = g_deinit_log * 10 + 2
    echo     }
    echo }
    echo fn measure^(s: Shape^) -^> i64 {
    echo     s.scale^(2^)
    echo     return s.area^(^)
    echo }
    echo ar = arena.new^(4096^)
    echo total = 0
    echo with r = Rect.new^(ar, 3, 4^) {
    echo     with q = Square.new^(ar, 5^) {
    echo         total = measure^(r^) + measure^(q^)
    echo     }
    echo }
    echo fallback = 0 ?? 77
    echo present = 19 ?? 77
    echo arena.destroy^(ar^)
    echo if total != 148 { exit^(10^) }
    echo if g_deinit_log != 21 { exit^(11^) }
    echo if fallback != 77 { exit^(12^) }
    echo if present != 19 { exit^(13^) }
    echo exit^(0^)
)
call :lower_and_run "%TMPDIR%\c6_oop.core" "Core 6 OOP/interface/LIFO deinit/??"

echo === [2/3] All examples\levels\core6_*.core lowered to Core 5 & run ===
for %%F in ("%ROOT%\examples\levels\core6_*.core") do (
    call :lower_and_run "%%~fF" "%%~nxF"
)

echo === [3/3] All examples\levels\core7_*.core lowered to Core 5 & run ===
for %%F in ("%ROOT%\examples\levels\core7_*.core") do (
    call :lower_and_run "%%~fF" "%%~nxF"
)

rmdir /s /q "%TMPDIR%" >nul 2>&1
echo === test_c67.bat: PASS=!PASS! FAIL=!FAIL! ===
if !FAIL! GTR 0 exit /b 1
exit /b 0

:lower_and_run
set "SRC=%~1"
set "LBL=%~2"
for %%F in ("%SRC%") do set "BN=%%~nF"
set "C5=%TMPDIR%\!BN!.c5.core"
set "BIN=%TMPDIR%\!BN!.exe"
"%C67%" "%SRC%" -o "!C5!" >"%TMPDIR%\!BN!.log" 2>&1
if errorlevel 1 (
    echo   [FAIL] strata-c67 lower %LBL% >&2
    type "%TMPDIR%\!BN!.log" >&2
    set /a FAIL+=1
    exit /b 0
)
"%CLEVEL%" --max-core=5 -I "%ROOT%" "!C5!" >"%TMPDIR%\!BN!.log" 2>&1
if errorlevel 1 (
    echo   [FAIL] max-core=5 check %LBL% >&2
    type "%TMPDIR%\!BN!.log" >&2
    set /a FAIL+=1
    exit /b 0
)
"%STRATAC%" --windows -I "%ROOT%" "!C5!" "!BIN!" >"%TMPDIR%\!BN!.log" 2>&1
if errorlevel 1 (
    echo   [FAIL] stratac --windows %LBL% >&2
    type "%TMPDIR%\!BN!.log" >&2
    set /a FAIL+=1
    exit /b 0
)
"!BIN!" >"%TMPDIR%\!BN!.out" 2>&1
if not errorlevel 1 (
    echo   [OK] %LBL%
    set /a PASS+=1
) else (
    echo   [FAIL] run %LBL% ^(exit !ERRORLEVEL!^) >&2
    type "%TMPDIR%\!BN!.out" >&2
    set /a FAIL+=1
)
exit /b 0
