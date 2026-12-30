@echo off
setlocal enabledelayedexpansion
rem Windows equivalent of pack_repo.sh (zero-Python)
rem Usage: pack_repo.bat [all|compiler|core|std|bench]

set "MODE=%~1"
if not defined MODE set "MODE=all"
if not defined CHUNK_BYTES set "CHUNK_BYTES=2097152"
if not defined OUT_DIR set "OUT_DIR=pack"

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"

if /i not "%MODE%"=="all" if /i not "%MODE%"=="compiler" if /i not "%MODE%"=="core" if /i not "%MODE%"=="std" if /i not "%MODE%"=="bench" (
    echo Usage: %~nx0 [all^|compiler^|core^|std^|bench] >&2
    exit /b 1
)

if exist "%OUT_DIR%" rmdir /s /q "%OUT_DIR%"
mkdir "%OUT_DIR%"

powershell -NoProfile -Command ^
  "$mode = '%MODE%'.ToLower();" ^
  "$chunkMax = [int64]'%CHUNK_BYTES%';" ^
  "$outDir = '%OUT_DIR%';" ^
  "$paths = switch ($mode) {" ^
  "  'all'      { @('.') }" ^
  "  'compiler' { @('compiler/src','Makefile','scripts/check_golden.sh') }" ^
  "  'core'     { @('compiler/src','tools','docs','Makefile','README.md','AGENTS.md') }" ^
  "  'std'      { @('std') }" ^
  "  'bench'    { @('README.md','benchmarks','suite/performance','suite/run_suite.py','suite/reports/latest.json','exp/core67') }" ^
  "};" ^
  "$excludes = @(':!bin/*',':!build/*',':!benchmarks/bin/*',':!*__pycache__*',':!*.pyc',':!*.class',':!*.png',':!*.gif',':!*.ico',':!*.apk',':!*.so',':!*.exe',':!pack_repo.sh',':!pack_repo.bat',':!core_rest.txt',':!part_*.txt');" ^
  "$argsList = @('grep','-Il','','--') + $paths + $excludes;" ^
  "$files = (& git @argsList) | Sort-Object;" ^
  "if (-not $files -or $files.Count -eq 0) { Write-Error \"No text files for mode: $mode\"; exit 1 }" ^
  "$enc = New-Object System.Text.UTF8Encoding($false);" ^
  "$sb = New-Object System.Text.StringBuilder;" ^
  "[void]$sb.AppendLine(\"=== REPO MANIFEST (mode=$mode, files=$($files.Count)) ===\");" ^
  "foreach ($f in $files) { [void]$sb.AppendLine($f) }" ^
  "[void]$sb.AppendLine('');" ^
  "$part = 0;" ^
  "function Flush-Part($text) { if ($text.Length -eq 0) { return }; $p = Join-Path $outDir ('part_{0:D2}.txt' -f $script:part); [System.IO.File]::WriteAllText($p, $text, $enc); $script:part++ }" ^
  "foreach ($f in $files) {" ^
  "  $body = \"=== $f ===`n\" + [System.IO.File]::ReadAllText($f) + \"`n`n\";" ^
  "  if ($sb.Length -gt 0 -and ($enc.GetByteCount($sb.ToString()) + $enc.GetByteCount($body)) -gt $chunkMax) { Flush-Part $sb.ToString(); $sb.Clear() | Out-Null }" ^
  "  [void]$sb.Append($body);" ^
  "}" ^
  "Flush-Part $sb.ToString();" ^
  "Write-Host \"Packed $($files.Count) files (mode=$mode, chunks=$part) -> $outDir\""
if errorlevel 1 exit /b 1

dir "%OUT_DIR%\part_*.txt"
exit /b 0
