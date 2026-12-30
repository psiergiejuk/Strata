@echo off
setlocal enabledelayedexpansion
rem STRATA Windows x86-64 installer (equivalent of install.sh)
rem Installs native Windows PE32+ binaries + strata.bat from build\win\ (or bin\win\)
rem into %STRATA_INSTALL_DIR% (default: %LOCALAPPDATA%\Strata\bin).

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

if defined STRATA_INSTALL_DIR (
    set "INSTALL_DIR=%STRATA_INSTALL_DIR%"
) else (
    set "INSTALL_DIR=%LOCALAPPDATA%\Strata\bin"
)

if /i not "%PROCESSOR_ARCHITECTURE%"=="AMD64" (
    if /i not "%PROCESSOR_ARCHITEW6432%"=="AMD64" (
        echo error: STRATA Windows native binaries require x86_64 ^(AMD64^), detected: %PROCESSOR_ARCHITECTURE% >&2
        exit /b 1
    )
)

set "SRC_DIR="
if exist "%ROOT%\build\win\stratac.exe" (
    set "SRC_DIR=%ROOT%\build\win"
) else if exist "%ROOT%\bin\win\stratac.exe" (
    set "SRC_DIR=%ROOT%\bin\win"
) else (
    echo error: no Windows binaries found in build\win\ or bin\win\. >&2
    echo note: clone the repo and run scripts\bootstrap.bat first: >&2
    echo       git clone https://github.com/psiergiejuk/Strata.git ^&^& cd Strata ^&^& scripts\bootstrap.bat >&2
    exit /b 1
)

if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"

set "COUNT=0"
for %%B in (stratac.exe strata-c67.exe strata-core-level.exe strata-doc.exe strata-pack.exe strata-fmt.exe) do (
    if exist "%SRC_DIR%\%%B" (
        copy /y "%SRC_DIR%\%%B" "%INSTALL_DIR%\%%B" >nul
        if errorlevel 1 (
            echo error: failed to copy %%B to %INSTALL_DIR% >&2
            exit /b 1
        )
        set /a COUNT+=1
        echo   [OK] Installed %%B
    )
)

if exist "%ROOT%\strata.bat" (
    copy /y "%ROOT%\strata.bat" "%INSTALL_DIR%\strata.bat" >nul
    echo   [OK] Installed strata.bat
)

echo.
echo Installed !COUNT! STRATA Windows binary/binaries to: %INSTALL_DIR%
echo Add "%INSTALL_DIR%" to your PATH, then verify with:
echo   stratac.exe --help
echo   stratac.exe --windows examples\hello.core hello.exe ^&^& hello.exe
echo.
echo NOTE: for full std.* imports, keep the Strata repository directory and pass -I ^<path-to-Strata^>
echo       or invoke strata.bat from inside the repository checkout.
exit /b 0
