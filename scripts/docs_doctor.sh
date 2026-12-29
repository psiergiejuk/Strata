#!/bin/sh
# docs_doctor.sh — dokumentacja ma mówić to, co robi drzewo (grupa [41/41] w scripts/test.sh).
#
# Audyt 2026-12-20 (analiza/STRATA-DOKUMENTACJA-REVIEW.md) pokazał, że w `*.md` zdążyło się rozjechać
# 6 liczb, 25 nagłówków `### std.X (N L)`, tabela plików kompilatora i dwa kody błędów, których kod nie
# zna. Ten skrypt zamienia każdą z tych klas w błąd budowania, więc dokumentacja nie może już cicho
# skłamać. Wszystko jest liczone z drzewa i z `./strata features`; zero Pythona (Golden Rule G1).
#
# Usage: scripts/docs_doctor.sh        (exit 0 = dokumentacja zgodna, 1 = lista rozjazdów)
set -eu

ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
STRATA="$ROOT/build/strata"

if [ ! -x "$STRATA" ]; then
    echo "docs_doctor: error: $STRATA missing — run 'make bootstrap' first" >&2
    exit 1
fi

cd "$ROOT"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FAIL=0
fail() { echo "docs_doctor: FAIL: $*"; FAIL=1; }
CHECKS=0
ok() { CHECKS=$((CHECKS + 1)); echo "docs_doctor: ok: $*"; }

# Dokumenty "żywe" — CHANGELOG to historia (liczby z przeszłości są tam poprawne), CODE_REVIEW to
# świadomy snapshot. Reszta musi zgadzać się z drzewem.
LIVE="README.md AGENTS.md SECURITY.md skills/strata/SKILL.md"
for f in docs/*.md; do
    case "$f" in
        docs/CHANGELOG.md | docs/CODE_REVIEW.md) continue ;;
    esac
    LIVE="$LIVE $f"
done
LIVE="$LIVE editors/README.md editors/vscode/README.md editors/vim/README.md"
LIVE="$LIVE examples/c67/README.md examples/android_ui/README.md"

VERSION="$("$STRATA" --version | awk '{print $2}')"
"$STRATA" features > "$TMP/features.json"
CMDS=$(sed -n '/"commands": \[/,/\]/p' "$TMP/features.json" | grep -c '"' )
CMDS=$((CMDS - 1))
MODS=$(sed -n '/"stdlib": \[/,/\]/p' "$TMP/features.json" | grep -c '"' )
MODS=$((MODS - 1))
BLOCKS=$(grep -cE '^(pub )?block ' std/blocks.core)
SRC_N=$(ls compiler/src/*.core | wc -l | tr -d ' ')
TFILES=$(ls tests/std/test_*.core tests/test_*.sh 2>/dev/null | wc -l | tr -d ' ')

echo "docs_doctor: facts from the tree: version=$VERSION commands=$CMDS modules=$MODS blocks=$BLOCKS compiler_files=$SRC_N test_files=$TFILES"

# ---------------------------------------------------------------- 1. liczby CLI
for pat in 'CLI (sub)?commands' ; do :; done
if grep -ohE "[0-9]+ CLI subcommands|[0-9]+ (\*\*)?CLI commands|\*\*[0-9]+\*\* CLI commands" $LIVE \
    | grep -oE '[0-9]+' | sort -u | grep -qvx "$CMDS"; then
    fail "a document claims a different number of CLI commands than $CMDS:
$(grep -ohE "[0-9]+ CLI subcommands|[0-9]+ (\*\*)?CLI commands|\*\*[0-9]+\*\* CLI commands" $LIVE | sort -u | grep -vx "$CMDS" | sed 's/^/    /')"
else
    ok "CLI command count in every document == $CMDS"
fi

# ----------------------------------------------------------------- 2. liczniki
check_count() { # $1 = regex, $2 = expected, $3 = label
    BAD="$(grep -ohE "$1" $LIVE | grep -oE '[0-9]+' | sort -u | grep -vx "$2" || true)"
    if [ -n "$BAD" ]; then
        fail "$3: expected $2, documents also say: $(echo $BAD | tr '\n' ' ')"
    else
        ok "$3 == $2"
    fi
}
check_count "[0-9]+ (\`std\.\*\` )?modules" "$MODS" "std.* module count"
check_count "[0-9]{2,} (Core 8 )?blocks" "$BLOCKS" "Core 8 block count"

# --------------------------------------------- 3. tabela plików kompilatora (ARCHITECTURE)
grep -oE '^\| `[0-9a-z_]+\.core` \| [0-9,]+ ' docs/ARCHITECTURE.md \
    | sed 's/^| `//; s/` | / /' > "$TMP/arch.txt"
grep -oE '^\| `[0-9a-z_]+\.core` \| [0-9,]+ ' docs/ARCHITECTURE.md \
    | sed 's/^| `//; s/` | / /' > "$TMP/arch.txt"
TABLE_ROWS=0
ARCH_BAD=0
while read -r name num; do
    [ -n "$name" ] || continue
    TABLE_ROWS=$((TABLE_ROWS + 1))
    real=$(wc -l < "compiler/src/$name" | tr -d ' ')
    num=$(echo "$num" | tr -d ', ')
    if [ "$num" != "$real" ]; then
        fail "docs/ARCHITECTURE.md: $name documented as $num lines, real $real"
        ARCH_BAD=1
    fi
done < "$TMP/arch.txt"
if [ "$TABLE_ROWS" -ne "$SRC_N" ]; then
    fail "docs/ARCHITECTURE.md lists $TABLE_ROWS compiler files, the tree has $SRC_N"
else
    [ "$ARCH_BAD" -ne 0 ] || ok "compiler file table: $TABLE_ROWS files, every line count matches wc -l"
fi

# ------------------------------------- 4. nagłówki `### std.X (N L)` w STDLIB_REFERENCE
grep -oE '^### `std\.[a-z0-9_]+` \(`[0-9,]+` L\)' docs/STDLIB_REFERENCE.md \
    | sed 's/^### `std\.//; s/` (`/ /; s/` L)//' > "$TMP/std.txt"
STD_BAD=0
while read -r mod num; do
    real=$(wc -l < "std/$mod.core" | tr -d ' ')
    num=$(echo "$num" | tr -d ', ')
    if [ "$num" != "$real" ]; then
        fail "docs/STDLIB_REFERENCE.md: std.$mod documented as $num lines, real $real"
        STD_BAD=1
    fi
done < "$TMP/std.txt"
[ "$STD_BAD" -ne 0 ] || ok "std.* line counts in STDLIB_REFERENCE match wc -l ($(wc -l < "$TMP/std.txt" | tr -d ' ') modules)"

# -------------------------------------------------------------- 5. kody błędów E*
{
    grep -ohE '"(E[0-9]{4})"' compiler/src/*.core tools/*.core | tr -d '"'
    grep -ohE 'record_err\([0-9]{4}' compiler/src/*.core tools/*.core | sed 's/record_err(/E/'
    grep -ohE '_add_viol\([0-9]{4}' compiler/src/*.core tools/*.core | sed 's/_add_viol(/E/'
    # `tools/strata_core_level_rules.core` liczy kod warstwy arytmetycznie: 6000 + layer (1..7) + 6010
    printf 'E6001\nE6002\nE6003\nE6004\nE6005\nE6006\nE6007\nE6010\nE6900\n'
} | sort -u > "$TMP/codes.txt"

# Kody z dokumentów projektowych Core 8, które są ŚWIADOMIE opisane jako "phase 4 / not implemented"
# (docs/CORE8.md §10 i §14) — nie ma ich w kodzie i mieć nie ma, dopóki faza 4 nie powstanie.
printf 'E8022\nE8023\n' >> "$TMP/codes.txt"
sort -u -o "$TMP/codes.txt" "$TMP/codes.txt"
grep -rohE 'E[0-9]{4}' $LIVE | sort -u > "$TMP/doc_codes.txt"

# ------------------------------- 5b. indeks kodów (docs/ERRORS.md) <-> kod źródłowy
# Każdy kod, który kompilator/narzędzia potrafią wpisać w pole `code`, musi mieć wiersz
# w docs/ERRORS.md — i odwrotnie, żaden wiersz nie może opisywać kodu, którego nie ma.
# Bez tego nowy E-kod żyje tylko w komunikatcie: nikt nie wie, że istnieje, dopóki go nie zobaczy.
if [ -f docs/ERRORS.md ]; then
    grep -oE '^\| `E[0-9]{4}`' docs/ERRORS.md | tr -d '|` ' | sort -u > "$TMP/err_doc.txt"
    grep -ohE '"E[0-9]{4}"' compiler/src/*.core tools/*.core | tr -d '"' | sort -u > "$TMP/err_src.txt"
    MISSING_IDX="$(comm -13 "$TMP/err_doc.txt" "$TMP/err_src.txt" || true)"
    PHANTOM_IDX="$(comm -23 "$TMP/err_doc.txt" "$TMP/err_src.txt" || true)"
    if [ -n "$MISSING_IDX" ]; then
        fail "docs/ERRORS.md is missing codes the toolchain emits: $(echo $MISSING_IDX | tr '\n' ' ')"
    elif [ -n "$PHANTOM_IDX" ]; then
        fail "docs/ERRORS.md documents codes the toolchain never emits: $(echo $PHANTOM_IDX | tr '\n' ' ')"
    else
        ok "docs/ERRORS.md lists exactly the $(wc -l < "$TMP/err_src.txt" | tr -d ' ') error codes the toolchain emits"
    fi
else
    fail "docs/ERRORS.md is missing (it is the canonical error-code index)"
fi

PHANTOM="$(comm -23 "$TMP/doc_codes.txt" "$TMP/codes.txt" || true)"
if [ -n "$PHANTOM" ]; then
    fail "documents name error codes the toolchain never emits: $(echo $PHANTOM | tr '\n' ' ')"
else
    ok "every E-code in the documents exists in compiler/src or tools/ ($(wc -l < "$TMP/doc_codes.txt" | tr -d ' ') codes)"
fi

# -------- 6. każdy blok ```strata / ```core z `exit(` (czyli "do skopiowania") musi się kompilować
mkdir -p "$TMP/blk"
(cd "$TMP/blk" && awk '
FNR == 1 { base = FILENAME; sub(/.*\//, "", base); n = 0 }
/^```(strata|core)[ \t]*$/ { inb = 1; n++; buf = ""; he = 0; next }
inb && /^```[ \t]*$/ { inb = 0; if (he) { out = sprintf("b_%s_%03d.core", base, n); printf "%s", buf > out; close(out) } next }
inb { buf = buf $0 "\n"; if ($0 ~ /exit\(/) he = 1 }
' $(cd "$ROOT" && ls $LIVE | sed "s|^|$ROOT/|"))
BLK_N=$(ls "$TMP/blk" | wc -l | tr -d ' ')
BLK_BAD=""
for b in "$TMP"/blk/*.core; do
    [ -e "$b" ] || continue
    if ! "$STRATA" check "$b" > "$b.err" 2>&1; then
        BLK_BAD="$BLK_BAD $(basename "$b"):$(head -1 "$b.err")"
    fi
done
if [ -n "$BLK_BAD" ]; then
    fail "runnable-looking \`\`\`strata blocks (contain exit()) that do not compile:$BLK_BAD"
else
    ok "all $BLK_N copy-pasteable code blocks (\`\`\`strata / \`\`\`core with exit()) compile"
fi

# ------------------------------------------------- 7. wersja edytora == wersja projektu
EDIT_V="$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' editors/vscode/package.json | head -n 1)"
if [ "$EDIT_V" != "$VERSION" ]; then
    fail "editors/vscode/package.json is $EDIT_V but the project is $VERSION"
else
    ok "VSCode extension version == $VERSION"
fi

# ------------------------- 8. `strata sign <bin> <key>`: klucz pozycyjny naprawdę działa
printf 'docs-doctor-sign-probe' > "$TMP/probe.bin"
if ! "$STRATA" sign "$TMP/probe.bin" klucz-jeden > "$TMP/s1.log" 2>&1; then
    fail "strata sign <bin> <key> failed: $(head -1 "$TMP/s1.log")"
else
    cp "$TMP/probe.bin.sig" "$TMP/sig1"
    "$STRATA" verify-sig "$TMP/probe.bin" klucz-jeden > /dev/null 2>&1 ||
        fail "strata verify-sig <bin> <key> rejects the signature made with the same key"
    if "$STRATA" verify-sig "$TMP/probe.bin" klucz-dwa > /dev/null 2>&1; then
        fail "strata verify-sig accepts a signature under a different key (key is ignored)"
    fi
    "$STRATA" sign "$TMP/probe.bin" --key klucz-jeden > /dev/null 2>&1
    cmp -s "$TMP/sig1" "$TMP/probe.bin.sig" ||
        fail "--key klucz-jeden and the positional key give different signatures"
    "$STRATA" sign "$TMP/probe.bin" klucz-dwa > /dev/null 2>&1
    if cmp -s "$TMP/sig1" "$TMP/probe.bin.sig"; then
        fail "strata sign ignores the positional key (identical signature for two different keys)"
    fi
    ok "sign/verify-sig honour the positional key and --key (and reject a wrong key)"
fi


# ------------------------------- 11. liczby wyprowadzone z drzewa (kompilator, binarki)
# Te dwie liczby starzały się po cichu w każdej rundzie, która dodawała plik kompilatora albo
# binarkę („21-file compiler map", „12 core binaries + 2 adapters = 14"): nikt ich nie sprawdzał,
# bo nie były ani liczbą komend CLI, ani liczbą modułów std.
BIN_ECHO="$(grep -E '^[[:space:]]*@echo "Bootstrapped' Makefile | head -1)"
BIN_CORE=$(printf '%s\n' "$BIN_ECHO" | grep -oE 'build/[a-z0-9-]+' | wc -l | tr -d ' ')
BIN_ADAPT=$(printf '%s\n' "$BIN_ECHO" | sed -n 's/.*adapters: *\([^)]*\)).*/\1/p' | tr ',' '\n' | grep -c '[a-z]' || true)
BIN_TOTAL=$((BIN_CORE + BIN_ADAPT))
BAD_NUM=0
for n in $(grep -ohE '[0-9]+-file compiler map' $LIVE | grep -oE '^[0-9]+' | sort -u); do
    if [ "$n" != "$SRC_N" ]; then
        fail "a document claims a $n-file compiler map, the tree has $SRC_N files"
        BAD_NUM=1
    fi
done
for n in $(grep -ohE '[0-9]+ core binaries' $LIVE | grep -oE '^[0-9]+' | sort -u); do
    if [ "$n" != "$BIN_CORE" ]; then
        fail "a document claims $n core binaries, make bootstrap builds $BIN_CORE"
        BAD_NUM=1
    fi
done
for pair in $(grep -ohE '[0-9]+ adapters? = [0-9]+ binaries' $LIVE | sed -E 's/([0-9]+) adapters? = ([0-9]+) binaries/\1:\2/' | sort -u); do
    a=$(printf '%s' "$pair" | cut -d: -f1)
    t=$(printf '%s' "$pair" | cut -d: -f2)
    if [ "$a" != "$BIN_ADAPT" ] || [ "$t" != "$BIN_TOTAL" ]; then
        fail "a document claims $a adapters / $t binaries, the tree has $BIN_ADAPT adapters / $BIN_TOTAL binaries"
        BAD_NUM=1
    fi
done
[ "$BAD_NUM" -ne 0 ] || ok "derived counts match the tree: $SRC_N compiler files, $BIN_CORE core binaries + $BIN_ADAPT adapters = $BIN_TOTAL"

# ------------------------------- 12. rozmiary binarek podane w tabelach
# Tabela w TUTORIAL.md podawała `stratac 575K` przy zmierzonych 758K — rozmiar rósł w każdej
# rundzie, a liczba w dokumencie nie. Sprawdzamy każdy wiersz `| `tool` | … | NNNK |`, dla którego
# `build/<tool>` istnieje.
BAD_SZ=0
for row in $(grep -ohE '^\| `[a-z0-9-]+` \|.*\| [0-9]+K \|' $LIVE | sed -E 's/^\| `([a-z0-9-]+)` \|.*\| ([0-9]+)K \|/\1:\2/' | sort -u); do
    tn=$(printf '%s' "$row" | cut -d: -f1)
    tk=$(printf '%s' "$row" | cut -d: -f2)
    [ -x "build/$tn" ] || continue
    real=$(( ($(wc -c < "build/$tn") + 1023) / 1024 ))
    if [ "$tk" != "$real" ]; then
        fail "a document claims build/$tn is ${tk}K, the built binary is ${real}K"
        BAD_SZ=1
    fi
done
[ "$BAD_SZ" -ne 0 ] || ok "binary sizes quoted in the documents match the built binaries"

# ------------------------------- 13. liczba testów w `strata test --all`
# „111 files / 394 tests” przeżyło pięć rund, bo nikt tego nie porównywał z drzewem. Przebieg
# `test --all` trwa ~2 s, więc sprawdzamy nim każdą deklarację typu „N files, M tests”.
TM_SUM="$("$STRATA" test --all 2>&1 | grep -E '^Summary:' | head -1)"
TM_FILES=$(printf '%s\n' "$TM_SUM" | sed -nE 's/.*\(([0-9]+) files.*/\1/p')
TM_TESTS=$(printf '%s\n' "$TM_SUM" | sed -nE 's/.*, ([0-9]+)\/[0-9]+ tests passed.*/\1/p')
BAD_TM=0
for pair in $(grep -ohE '[0-9]+ files?,? [0-9]+/[0-9]+ (tests passed|passed)' $LIVE | sed -E 's/([0-9]+) files?,? ([0-9]+)\/[0-9]+.*/\1:\2/' | sort -u); do
    f=$(printf '%s' "$pair" | cut -d: -f1)
    t=$(printf '%s' "$pair" | cut -d: -f2)
    if [ -n "$TM_FILES" ] && { [ "$f" != "$TM_FILES" ] || [ "$t" != "$TM_TESTS" ]; }; then
        fail "a document claims $f files / $t tests, 'strata test --all' reports $TM_FILES files / $TM_TESTS tests"
        BAD_TM=1
    fi
done
[ "$BAD_TM" -ne 0 ] || ok "test counts in the documents match 'strata test --all' ($TM_FILES files / $TM_TESTS tests)"

if [ "$FAIL" -ne 0 ]; then
    echo "docs_doctor: DOCUMENTATION IS OUT OF SYNC WITH THE TREE"
    exit 1
fi
# Liczba sprawdzeń jest LICZONA, nie wpisana na sztywno: wpisana liczba starzeje się
# dokładnie tak samo jak każda inna liczba w dokumentacji (ta runda dodała dziesiąte sprawdzenie).
echo "docs_doctor: PASS ($CHECKS checks)"
