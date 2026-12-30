@echo off
setlocal enabledelayedexpansion
rem STRATA Windows x86-64 CLI wrapper (equivalent of ./strata on Linux)
rem Uses freshly bootstrapped build\win\*.exe if present, else checked-in bin\win\*.exe.

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

set "STRATAC=%ROOT%\build\win\stratac.exe"
set "C67=%ROOT%\build\win\strata-c67.exe"
set "CLEVEL=%ROOT%\build\win\strata-core-level.exe"
set "SDOC=%ROOT%\build\win\strata-doc.exe"
set "SPACK=%ROOT%\build\win\strata-pack.exe"
set "SFMT=%ROOT%\build\win\strata-fmt.exe"
set "USING_SEED=0"

if not exist "%STRATAC%" (
    if exist "%ROOT%\bin\win\stratac.exe" (
        set "STRATAC=%ROOT%\bin\win\stratac.exe"
        set "C67=%ROOT%\bin\win\strata-c67.exe"
        set "CLEVEL=%ROOT%\bin\win\strata-core-level.exe"
        set "SDOC=%ROOT%\bin\win\strata-doc.exe"
        set "SPACK=%ROOT%\bin\win\strata-pack.exe"
        set "SFMT=%ROOT%\bin\win\strata-fmt.exe"
        set "USING_SEED=1"
    ) else (
        echo error: neither build\win\stratac.exe nor bin\win\stratac.exe found - run scripts\bootstrap.bat >&2
        exit /b 1
    )
)

if "%~1"=="" goto :usage
set "CMD=%~1"
shift

if /i "%CMD%"=="--help" goto :usage
if /i "%CMD%"=="-h" goto :usage
if /i "%CMD%"=="help" goto :usage

if /i "%CMD%"=="bootstrap" (
    call "%ROOT%\scripts\bootstrap.bat" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)

if /i "%CMD%"=="--version" (
    echo strata.bat (Windows x86-64 wrapper, compiler: %STRATAC%)
    if "!USING_SEED!"=="1" echo note: using checked-in seed bin\win\stratac.exe ^(run scripts\bootstrap.bat to rebuild from source^)
    exit /b 0
)

if "!USING_SEED!"=="1" (
    echo warning: build\win\stratac.exe not found - using checked-in seed bin\win\stratac.exe >&2
    echo warning: run scripts\bootstrap.bat to build the toolchain matching this checkout >&2
)

if /i "%CMD%"=="core-level" (
    "%CLEVEL%" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)
if /i "%CMD%"=="c67" (
    "%C67%" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)
if /i "%CMD%"=="doc" (
    "%SDOC%" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)
if /i "%CMD%"=="pack" (
    "%SPACK%" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)
if /i "%CMD%"=="fmt" (
    if not exist "%SFMT%" (
        echo error: strata-fmt.exe not built yet - run scripts\bootstrap.bat >&2
        exit /b 1
    )
    "%SFMT%" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)

if /i "%CMD%"=="check" (
    "%STRATAC%" --windows --check -I "%ROOT%" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)

if /i "%CMD%"=="xray" (
    "%STRATAC%" --windows --xray -I "%ROOT%" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)

if /i "%CMD%"=="ir" (
    "%STRATAC%" --windows --ir -I "%ROOT%" %1 %2 %3 %4 %5 %6 %7 %8 %9
    exit /b !ERRORLEVEL!
)

if /i "%CMD%"=="build" goto :cmd_build

if /i "%CMD%"=="run" (
    if "%~1"=="" (
        echo error: usage: strata.bat run ^<file.core^> [args...] >&2
        exit /b 2
    )
    set "RUN_SRC=%~1"
    shift
    set "TMP_EXE=%TEMP%\strata_run_%RANDOM%_%RANDOM%.exe"
    "%STRATAC%" --windows -I "%ROOT%" "%RUN_SRC%" "!TMP_EXE!"
    if errorlevel 1 (
        if exist "!TMP_EXE!" del /q "!TMP_EXE!" >nul 2>&1
        exit /b !ERRORLEVEL!
    )
    "!TMP_EXE!" %1 %2 %3 %4 %5 %6 %7 %8 %9
    set "RC=!ERRORLEVEL!"
    if exist "!TMP_EXE!" del /q "!TMP_EXE!" >nul 2>&1
    exit /b !RC!
)

if /i "%CMD%"=="test" (
    if "%~1"=="" (
        call "%ROOT%\scripts\test.bat"
        exit /b !ERRORLEVEL!
    )
    if /i "%~1"=="--all" (
        call "%ROOT%\scripts\test.bat"
        exit /b !ERRORLEVEL!
    )
    set "TEST_SRC=%~1"
    set "TMP_EXE=%TEMP%\strata_test_%RANDOM%_%RANDOM%.exe"
    "%STRATAC%" --windows --test -I "%ROOT%" "%TEST_SRC%" "!TMP_EXE!"
    if errorlevel 1 (
        if exist "!TMP_EXE!" del /q "!TMP_EXE!" >nul 2>&1
        exit /b !ERRORLEVEL!
    )
    "!TMP_EXE!"
    set "RC=!ERRORLEVEL!"
    if exist "!TMP_EXE!" del /q "!TMP_EXE!" >nul 2>&1
    exit /b !RC!
)

echo error: unknown command '%CMD%' ^(run 'strata.bat --help'^) >&2
exit /b 2

:cmd_build
set "IN_FILE="
set "OUT_FILE="
set "EXTRA_FLAGS="
set "TARGET_SET=0"

:build_parse
if "%~1"=="" goto :build_exec
if /i "%~1"=="-o" (
    set "OUT_FILE=%~2"
    shift
    shift
    goto :build_parse
)
if /i "%~1"=="--target" (
    set "TARGET_SET=1"
    set "EXTRA_FLAGS=!EXTRA_FLAGS! --target %~2"
    shift
    shift
    goto :build_parse
)
if /i "%~1"=="--windows" (
    set "TARGET_SET=1"
    set "EXTRA_FLAGS=!EXTRA_FLAGS! --windows"
    shift
    goto :build_parse
)
set "ARG=%~1"
if "!ARG:~0,1!"=="-" (
    set "EXTRA_FLAGS=!EXTRA_FLAGS! %~1"
) else (
    if not defined IN_FILE (
        set "IN_FILE=%~1"
    ) else if not defined OUT_FILE (
        set "OUT_FILE=%~1"
    )
)
shift
goto :build_parse

:build_exec
if not defined IN_FILE (
    echo error: usage: strata.bat build [flags] ^<file.core^> [-o out.exe] >&2
    exit /b 2
)
if not defined OUT_FILE (
    for %%F in ("%IN_FILE%") do set "OUT_FILE=%%~dpnF.exe"
)
set "TGT_FLAG=--windows"
if "!TARGET_SET!"=="1" set "TGT_FLAG="
"%STRATAC%" !TGT_FLAG! -I "%ROOT%" !EXTRA_FLAGS! "%IN_FILE%" "%OUT_FILE%"
exit /b !ERRORLEVEL!

:usage
echo STRATA Windows x86-64 CLI wrapper ^(zero-Python native PE32+ toolchain^)
echo.
echo Usage:
echo   strata.bat bootstrap                      Rebuild build\win\*.exe from source ^(fixed-point^)
echo   strata.bat build [flags] ^<file.core^> [-o out.exe]
echo   strata.bat run ^<file.core^> [args...]     Compile ^& run natively on Windows
echo   strata.bat check [flags] ^<file.core^>     Type-check / diagnostics
echo   strata.bat test [file.core ^| --all]       Run native tests
echo   strata.bat xray ^<file.core^>              Inspect lowering ^& SIMD
echo   strata.bat ir ^<file.core^>                Dump IR
echo   strata.bat core-level [args...]           Run strata-core-level.exe
echo   strata.bat c67 [args...]                  Run strata-c67.exe ^(Core 7 -^> 6 -^> 5^)
echo   strata.bat doc [args...]                  Run strata-doc.exe
echo   strata.bat pack [args...]                 Run strata-pack.exe ^(SUEF v1^)
echo   strata.bat fmt [args...]                  Run strata-fmt.exe
echo   strata.bat --version ^| --help
exit /b 0
