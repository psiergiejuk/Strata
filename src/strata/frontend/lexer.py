from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from strata.ir.span import LexError, Span


@dataclass(frozen=True, slots=True)
class Token:
    kind: str
    value: str
    span: dict[str, Any]


TWO_CHAR_TOKENS: dict[str, str] = {
    "==": "EQEQ",
    "!=": "NEQ",
    "<=": "LTE",
    ">=": "GTE",
    "->": "ARROW",
    "=>": "FAT_ARROW",
    "+=": "PLUSEQ",
    "-=": "MINUSEQ",
    "*=": "STAREQ",
    "<<": "SHL",
    ">>": "SHR",
    "..": "DOTDOT",
}

SINGLE_CHAR_TOKENS: dict[str, str] = {
    "(": "LPAREN",
    ")": "RPAREN",
    "{": "LBRACE",
    "}": "RBRACE",
    "[": "LBRACKET",
    "]": "RBRACKET",
    ".": "DOT",
    ",": "COMMA",
    ":": "COLON",
    "@": "AT",
    "=": "EQ",
    "<": "LT",
    ">": "GT",
    "+": "PLUS",
    "-": "MINUS",
    "*": "STAR",
    "/": "SLASH",
    "%": "PERCENT",
    "&": "AMP",
    "|": "PIPE",
    "^": "CARET",
    "?": "QUESTION",
}

STRING_ESCAPES: dict[str, str] = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "0": "\0",
    '"': '"',
    "\\": "\\",
}

CHAR_ESCAPES: dict[str, int] = {
    "n": 10,
    "t": 9,
    "r": 13,
    "0": 0,
    "\\": 92,
    "'": 39,
    '"': 34,
}


def tokenize(source: str, filename: str = "<stdin>") -> list[Token]:
    tokens: list[Token] = []
    i = 0
    n = len(source)
    line = 1
    col = 1

    while i < n:
        ch = source[i]

        if ch in (" ", "\t", "\r"):
            i += 1
            col += 1
            continue

        if ch == "\n":
            tokens.append(Token("NEWLINE", "\n", Span(filename, line, col).to_dict()))
            i += 1
            line += 1
            col = 1
            continue

        if ch == "#" or (ch == "/" and i + 1 < n and source[i + 1] == "/"):
            while i < n and source[i] != "\n":
                i += 1
                col += 1
            continue

        if ch == ";":
            raise LexError(
                "Semicolons are forbidden in STRATA uniform brace syntax",
                span=Span(filename, line, col),
                layer="core4",
            )

        if i + 1 < n and source[i : i + 2] in TWO_CHAR_TOKENS:
            pair = source[i : i + 2]
            tokens.append(Token(TWO_CHAR_TOKENS[pair], pair, Span(filename, line, col).to_dict()))
            i += 2
            col += 2
            continue

        if ch in SINGLE_CHAR_TOKENS:
            tokens.append(Token(SINGLE_CHAR_TOKENS[ch], ch, Span(filename, line, col).to_dict()))
            i += 1
            col += 1
            continue

        if ch == "'":
            start_line, start_col = line, col
            i += 1
            col += 1
            if i >= n:
                raise LexError("Unterminated char literal", span=Span(filename, start_line, start_col), layer="core4")
            if source[i] == "\\":
                i += 1
                col += 1
                if i >= n or source[i] not in CHAR_ESCAPES:
                    bad = source[i] if i < n else "EOF"
                    raise LexError(f"Unknown char escape '\\{bad}'", span=Span(filename, start_line, col), layer="core4")
                byte_val = CHAR_ESCAPES[source[i]]
                i += 1
                col += 1
            else:
                byte_val = ord(source[i])
                i += 1
                col += 1
            if i >= n or source[i] != "'":
                raise LexError("Expected closing quote in char literal", span=Span(filename, start_line, start_col), layer="core4")
            i += 1
            col += 1
            tokens.append(Token("INT", str(byte_val), Span(filename, start_line, start_col).to_dict()))
            continue

        if ch == '"':
            start_line, start_col = line, col
            i += 1
            col += 1
            chars: list[str] = []
            terminated = False
            while i < n:
                c = source[i]
                if c == '"':
                    i += 1
                    col += 1
                    terminated = True
                    break
                if c == "\n":
                    break
                if c == "\\":
                    esc_col = col
                    i += 1
                    col += 1
                    if i >= n:
                        break
                    esc_ch = source[i]
                    if esc_ch not in STRING_ESCAPES:
                        raise LexError(
                            f"Unknown escape sequence '\\{esc_ch}'",
                            span=Span(filename, line, esc_col),
                            layer="core4",
                        )
                    chars.append(STRING_ESCAPES[esc_ch])
                    i += 1
                    col += 1
                    continue
                chars.append(c)
                i += 1
                col += 1
            if not terminated:
                raise LexError(
                    "Unterminated string literal",
                    span=Span(filename, start_line, start_col),
                    layer="core4",
                )
            tokens.append(
                Token("STRING", "".join(chars), Span(filename, start_line, start_col).to_dict())
            )
            continue

        if ch == "0" and i + 1 < n and source[i + 1] in ("x", "X"):
            start_col = col
            start = i
            i += 2
            col += 2
            hex_digits = 0
            while i < n and source[i] in "0123456789abcdefABCDEF_":
                if source[i] != "_":
                    hex_digits += 1
                i += 1
                col += 1
            if hex_digits == 0:
                raise LexError("Invalid hex literal: expected at least one hex digit after '0x'", span=Span(filename, line, start_col), layer="core4")
            tokens.append(
                Token("INT", source[start:i].replace("_", ""), Span(filename, line, start_col).to_dict())
            )
            continue

        if ch.isdigit():
            start_col = col
            start = i
            while i < n and (source[i].isdigit() or source[i] == "_"):
                i += 1
                col += 1
            if i + 1 < n and source[i] == "." and source[i + 1].isdigit():
                i += 1
                col += 1
                while i < n and (source[i].isdigit() or source[i] == "_"):
                    i += 1
                    col += 1
                tokens.append(Token("FLOAT", source[start:i].replace("_", ""), Span(filename, line, start_col).to_dict()))
            else:
                tokens.append(Token("INT", source[start:i].replace("_", ""), Span(filename, line, start_col).to_dict()))
            continue

        if ch.isalpha() or ch == "_":
            start_col = col
            start = i
            while i < n and (source[i].isalnum() or source[i] == "_"):
                i += 1
                col += 1
            tokens.append(
                Token("IDENT", source[start:i], Span(filename, line, start_col).to_dict())
            )
            continue

        raise LexError(
            f"Unexpected character '{ch}'",
            span=Span(filename, line, col),
            layer="core4",
        )

    tokens.append(Token("EOF", "", Span(filename, line, col).to_dict()))
    return tokens
