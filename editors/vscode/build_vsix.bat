@echo off
setlocal enabledelayedexpansion
rem Zero-Python, zero-npm VSIX packager for editors\vscode on Windows
rem Equivalent of editors/vscode/build_vsix.sh

set "DIR=%~dp0"
if "%DIR:~-1%"=="\" set "DIR=%DIR:~0,-1%"
set "OUT_ARG=%~1"

powershell -NoProfile -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$dir = '%DIR%';" ^
  "$pkg = Get-Content -Raw (Join-Path $dir 'package.json') | ConvertFrom-Json;" ^
  "$out = '%OUT_ARG%'; if (-not $out) { $out = Join-Path $dir ('strata-lang-' + $pkg.version + '.vsix') };" ^
  "$stage = Join-Path $env:TEMP ('strata_vsix_' + [System.Guid]::NewGuid().ToString('N'));" ^
  "New-Item -ItemType Directory -Force -Path (Join-Path $stage 'extension\syntaxes'), (Join-Path $stage 'extension\snippets') | Out-Null;" ^
  "try {" ^
  "  foreach ($f in @('package.json','language-configuration.json','extension.js','lsp-client.js','README.md')) { Copy-Item (Join-Path $dir $f) (Join-Path $stage 'extension') }" ^
  "  Copy-Item (Join-Path $dir 'syntaxes\strata.tmLanguage.json') (Join-Path $stage 'extension\syntaxes');" ^
  "  Copy-Item (Join-Path $dir 'snippets\strata.json') (Join-Path $stage 'extension\snippets');" ^
  "  if (Test-Path (Join-Path $dir 'icon.png')) { Copy-Item (Join-Path $dir 'icon.png') (Join-Path $stage 'extension\icon.png') }" ^
  "  $nl = [Environment]::NewLine;" ^
  "  $ct = (@('<?xml version=\"1.0\" encoding=\"utf-8\"?>','<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">','  <Default Extension=\".json\" ContentType=\"application/json\"/>','  <Default Extension=\".js\" ContentType=\"application/javascript\"/>','  <Default Extension=\".md\" ContentType=\"text/markdown\"/>','  <Default Extension=\".png\" ContentType=\"image/png\"/>','  <Default Extension=\".vsixmanifest\" ContentType=\"text/xml\"/>','</Types>') -join $nl) + $nl;" ^
  "  $mfTpl = (@('<?xml version=\"1.0\" encoding=\"utf-8\"?>','<PackageManifest Version=\"2.0.0\" xmlns=\"http://schemas.microsoft.com/developer/vsx-schema/2011\">','  <Metadata>','    <Identity Language=\"en-US\" Id=\"{0}\" Version=\"{1}\" Publisher=\"{2}\"/>','    <DisplayName>STRATA Language Support</DisplayName>','    <Description xml:space=\"preserve\">{3}</Description>','    <Categories>Programming Languages,Linters,Formatters,Testing,Snippets</Categories>','    <Tags>strata,core,lsp,zero-libc,simd,native</Tags>','  </Metadata>','  <Installation>','    <InstallationTarget Id=\"Microsoft.VisualStudio.Code\"/>','  </Installation>','  <Dependencies/>','  <Assets>','    <Asset Type=\"Microsoft.VisualStudio.Code.Manifest\" Path=\"extension/package.json\" Addressable=\"true\"/>','    <Asset Type=\"Microsoft.VisualStudio.Services.Content.Details\" Path=\"extension/README.md\" Addressable=\"true\"/>','    <Asset Type=\"Microsoft.VisualStudio.Services.Icons.Default\" Path=\"extension/icon.png\" Addressable=\"true\"/>','  </Assets>','</PackageManifest>') -join $nl) + $nl;" ^
  "  $mf = $mfTpl -f $pkg.name, $pkg.version, $pkg.publisher, $pkg.description;" ^
  "  $enc = New-Object System.Text.UTF8Encoding($false);" ^
  "  [System.IO.File]::WriteAllText((Join-Path $stage '[Content_Types].xml'), $ct, $enc);" ^
  "  [System.IO.File]::WriteAllText((Join-Path $stage 'extension.vsixmanifest'), $mf, $enc);" ^
  "  if (Test-Path $out) { Remove-Item -Force $out };" ^
  "  Add-Type -AssemblyName System.IO.Compression.FileSystem;" ^
  "  [System.IO.Compression.ZipFile]::CreateFromDirectory($stage, $out);" ^
  "  Write-Host ('Built VSIX: ' + $out);" ^
  "} finally { Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue }"
exit /b %ERRORLEVEL%
