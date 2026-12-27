#!/bin/sh
# Zero-Python, zero-npm VSIX packager for editors/vscode.
# Produces a standard Open VSX / VSCode installable .vsix archive.
set -eu

DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
VERSION="$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$DIR/package.json" | head -n 1)"
OUT="${1:-$DIR/strata-lang-$VERSION.vsix}"
NAME="$(sed -n 's/.*"name": *"\([^"]*\)".*/\1/p' "$DIR/package.json" | head -n 1)"
PUB="$(sed -n 's/.*"publisher": *"\([^"]*\)".*/\1/p' "$DIR/package.json" | head -n 1)"
DESC="$(sed -n 's/.*"description": *"\([^"]*\)".*/\1/p' "$DIR/package.json" | head -n 1)"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$STAGE/extension/syntaxes" "$STAGE/extension/snippets"
cp "$DIR/package.json" "$STAGE/extension/"
cp "$DIR/language-configuration.json" "$STAGE/extension/"
cp "$DIR/extension.js" "$STAGE/extension/"
cp "$DIR/lsp-client.js" "$STAGE/extension/"
cp "$DIR/README.md" "$STAGE/extension/"
cp "$DIR/syntaxes/strata.tmLanguage.json" "$STAGE/extension/syntaxes/"
cp "$DIR/snippets/strata.json" "$STAGE/extension/snippets/"
if [ -f "$DIR/icon.png" ]; then
    cp "$DIR/icon.png" "$STAGE/extension/icon.png"
fi

cat > "$STAGE/[Content_Types].xml" <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".md" ContentType="text/markdown"/>
  <Default Extension=".png" ContentType="image/png"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
XML

cat > "$STAGE/extension.vsixmanifest" <<XML
<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="$NAME" Version="$VERSION" Publisher="$PUB"/>
    <DisplayName>STRATA Language Support</DisplayName>
    <Description xml:space="preserve">$DESC</Description>
    <Categories>Programming Languages,Linters,Formatters,Testing,Snippets</Categories>
    <Tags>strata,core,lsp,zero-libc,simd,native</Tags>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/icon.png" Addressable="true"/>
  </Assets>
</PackageManifest>
XML

rm -f "$OUT"
(cd "$STAGE" && zip -qr "$OUT" "[Content_Types].xml" "extension.vsixmanifest" "extension")
ls -lh "$OUT"
echo "Built VSIX: $OUT"
