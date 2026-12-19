from __future__ import annotations

import pytest

from strata.frontend.lexer import tokenize
from strata.ir.span import LexError


def test_tokenize_exit_42():
    tokens = tokenize("exit(42)", filename="main.core")
    assert [(t.kind, t.value) for t in tokens] == [
        ("IDENT", "exit"),
        ("LPAREN", "("),
        ("INT", "42"),
        ("RPAREN", ")"),
        ("EOF", ""),
    ]
    assert tokens[0].span == {"file": "main.core", "line": 1, "col": 1}
    assert tokens[1].span == {"file": "main.core", "line": 1, "col": 5}
    assert tokens[2].span == {"file": "main.core", "line": 1, "col": 6}
    assert tokens[3].span == {"file": "main.core", "line": 1, "col": 8}


def test_tokenize_tracks_lines_columns_and_comments():
    src = "# comment line\n\n  exit( 7 )\n"
    tokens = tokenize(src, filename="test.core")
    non_nl = [(t.kind, t.value, t.span["line"], t.span["col"]) for t in tokens if t.kind != "NEWLINE"]
    assert non_nl == [
        ("IDENT", "exit", 3, 3),
        ("LPAREN", "(", 3, 7),
        ("INT", "7", 3, 9),
        ("RPAREN", ")", 3, 11),
        ("EOF", "", 4, 1),
    ]


def test_tokenize_negative_sign_and_braces():
    tokens = tokenize("{ -1 }", filename="neg.core")
    assert [(t.kind, t.value) for t in tokens] == [
        ("LBRACE", "{"),
        ("MINUS", "-"),
        ("INT", "1"),
        ("RBRACE", "}"),
        ("EOF", ""),
    ]


def test_tokenize_rejects_semicolon_uniform_brace_syntax():
    with pytest.raises(LexError) as exc:
        tokenize("exit(42);", filename="bad.core")
    assert exc.value.span is not None
    assert exc.value.span.line == 1
    assert exc.value.span.col == 9


def test_tokenize_rejects_unknown_character():
    with pytest.raises(LexError) as exc:
        tokenize("exit($42)", filename="bad.core")
    assert exc.value.span is not None
    assert exc.value.span.col == 6


def test_tokenize_string_literal_and_escapes():
    tokens = tokenize(r'print("Hello, \"STRATA\"!\t\n")', filename="hello.core")
    assert [(t.kind, t.value) for t in tokens] == [
        ("IDENT", "print"),
        ("LPAREN", "("),
        ("STRING", 'Hello, "STRATA"!\t\n'),
        ("RPAREN", ")"),
        ("EOF", ""),
    ]
    assert tokens[2].span == {"file": "hello.core", "line": 1, "col": 7}


def test_tokenize_rejects_unterminated_string():
    with pytest.raises(LexError) as exc:
        tokenize('print("unterminated', filename="bad.core")
    assert exc.value.span is not None
    assert exc.value.span.col == 7


def test_tokenize_rejects_unknown_escape():
    with pytest.raises(LexError) as exc:
        tokenize(r'print("bad\q")', filename="bad.core")
    assert exc.value.span is not None
    assert exc.value.span.col == 11


def test_tokenize_assignment_and_arithmetic_operators():
    tokens = tokenize("x = 2 + 3 * 4 - 1 / 2", filename="arith.core")
    assert [(t.kind, t.value) for t in tokens] == [
        ("IDENT", "x"),
        ("EQ", "="),
        ("INT", "2"),
        ("PLUS", "+"),
        ("INT", "3"),
        ("STAR", "*"),
        ("INT", "4"),
        ("MINUS", "-"),
        ("INT", "1"),
        ("SLASH", "/"),
        ("INT", "2"),
        ("EOF", ""),
    ]


def test_tokenize_comparison_operators():
    tokens = tokenize("a == b != c < d <= e > f >= g", filename="cmp.core")
    ops = [t.kind for t in tokens if t.kind not in ("IDENT", "EOF")]
    assert ops == ["EQEQ", "NEQ", "LT", "LTE", "GT", "GTE"]


def test_tokenize_function_and_core1_punctuation():
    tokens = tokenize("@arch(x86_64) fn add(a: i64, b: i64) -> i64 { rax += rsi }", filename="fn.core")
    kinds = [t.kind for t in tokens if t.kind not in ("IDENT", "EOF")]
    assert kinds == ["AT", "LPAREN", "RPAREN", "LPAREN", "COLON", "COMMA", "COLON", "RPAREN", "ARROW", "LBRACE", "PLUSEQ", "RBRACE"]


def test_tokenize_table_brackets_and_dot():
    tokens = tokenize("sensors.temp[i] = 42", filename="tbl.core")
    assert [(t.kind, t.value) for t in tokens] == [
        ("IDENT", "sensors"),
        ("DOT", "."),
        ("IDENT", "temp"),
        ("LBRACKET", "["),
        ("IDENT", "i"),
        ("RBRACKET", "]"),
        ("EQ", "="),
        ("INT", "42"),
        ("EOF", ""),
    ]


def test_tokenize_float_literal_and_bool():
    tokens = tokenize("x: f64 = 3.14\nflag: bool = true", filename="types.core")
    assert ("FLOAT", "3.14") in [(t.kind, t.value) for t in tokens]
    assert ("IDENT", "true") in [(t.kind, t.value) for t in tokens]
