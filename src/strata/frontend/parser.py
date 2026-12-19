from __future__ import annotations

from typing import Any

from strata.frontend.lexer import Token, tokenize
from strata.ir.nodes import X86_64_REGISTERS
from strata.ir.span import ParseError, Span
from strata.ir.validator import validate_ir


class _Parser:
    def __init__(self, tokens: list[Token], filename: str) -> None:
        self.tokens = tokens
        self.filename = filename
        self.pos = 0

    def peek(self, offset: int = 0) -> Token:
        idx = min(self.pos + offset, len(self.tokens) - 1)
        return self.tokens[idx]

    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def skip_newlines(self) -> None:
        while self.peek().kind == "NEWLINE":
            self.advance()

    def expect(self, kind: str) -> Token:
        tok = self.peek()
        if tok.kind != kind:
            raise ParseError(
                f"Expected {kind}, got {tok.kind} ('{tok.value}')",
                span=Span.from_dict(tok.span),
                layer="core4",
            )
        return self.advance()

    def expect_ident(self, value: str) -> Token:
        tok = self.expect("IDENT")
        if tok.value != value:
            raise ParseError(
                f"Expected '{value}', got '{tok.value}'",
                span=Span.from_dict(tok.span),
                layer="core4",
            )
        return tok

    def parse_program(self) -> dict[str, Any]:
        self.skip_newlines()
        if self.peek().kind == "EOF":
            raise ParseError(
                "Empty STRATA program",
                span=Span(self.filename, 1, 1),
                layer="core4",
            )

        functions: list[dict[str, Any]] = []
        body: list[dict[str, Any]] = []
        while self.peek().kind != "EOF":
            tok = self.peek()
            if tok.kind == "AT":
                functions.append(self.parse_annotated_fn())
            elif tok.kind == "IDENT" and tok.value == "fn":
                functions.append(self.parse_fn_def())
            else:
                body.append(self.parse_stmt())
            if self.peek().kind == "NEWLINE":
                self.skip_newlines()
            elif self.peek().kind != "EOF":
                t = self.peek()
                raise ParseError(
                    f"Expected newline or EOF after statement, got {t.kind} ('{t.value}')",
                    span=Span.from_dict(t.span),
                    layer="core4",
                )

        first_span = dict(body[0]["span"]) if body else dict(functions[0]["span"])
        program: dict[str, Any] = {
            "node": "Program",
            "layer": "core4",
            "span": first_span,
            "tags": ["@no_alloc"],
            "body": body,
        }
        if functions:
            program["functions"] = functions
        validate_ir(program, "core4")
        return program

    def _parse_params(self) -> list[dict[str, Any]]:
        self.expect("LPAREN")
        params: list[dict[str, Any]] = []
        if self.peek().kind != "RPAREN":
            while True:
                p_tok = self.expect("IDENT")
                p_type = "i64"
                if self.peek().kind == "COLON":
                    self.advance()
                    p_type = self.expect("IDENT").value
                params.append({"name": p_tok.value, "type": p_type})
                if self.peek().kind == "COMMA":
                    self.advance()
                else:
                    break
        self.expect("RPAREN")
        return params

    def parse_fn_def(self, *, extra_tags: list[str] | None = None) -> dict[str, Any]:
        kw = self.expect_ident("fn")
        name_tok = self.expect("IDENT")
        params = self._parse_params()
        ret_type = "i64"
        if self.peek().kind == "ARROW":
            self.advance()
            ret_type = self.expect("IDENT").value
        body = self.parse_block()
        tags = list(extra_tags) if extra_tags else []
        if "@no_alloc" not in tags:
            tags.append("@no_alloc")
        return {
            "node": "FnDef",
            "layer": "core4",
            "name": name_tok.value,
            "params": params,
            "return_type": ret_type,
            "span": dict(kw.span),
            "tags": tags,
            "body": body,
            "explicit_no_alloc": bool(extra_tags and "@no_alloc" in extra_tags),
        }

    def parse_annotated_fn(self) -> dict[str, Any]:
        if self.peek(1).kind == "IDENT" and self.peek(1).value == "arch":
            return self.parse_annotated_core1_fn()
        tags: list[str] = []
        while self.peek().kind == "AT":
            self.advance()
            tag_name = self.expect("IDENT").value
            tags.append(f"@{tag_name}")
            self.skip_newlines()
        return self.parse_fn_def(extra_tags=tags)

    def parse_annotated_core1_fn(self) -> dict[str, Any]:
        at_tok = self.expect("AT")
        self.expect_ident("arch")
        self.expect("LPAREN")
        arch = self.expect("IDENT").value
        self.expect("RPAREN")
        self.skip_newlines()
        self.expect_ident("core1")
        self.expect_ident("fn")
        name_tok = self.expect("IDENT")
        params = self._parse_params()
        ret_type = "i64"
        if self.peek().kind == "ARROW":
            self.advance()
            ret_type = self.expect("IDENT").value
        clobbers: list[str] = []
        if self.peek().kind == "IDENT" and self.peek().value == "clobbers":
            self.advance()
            self.expect("LPAREN")
            if self.peek().kind != "RPAREN":
                while True:
                    clobbers.append(self.expect("IDENT").value)
                    if self.peek().kind == "COMMA":
                        self.advance()
                    else:
                        break
            self.expect("RPAREN")
        instructions = self._parse_core1_block()
        return {
            "node": "Core1FnDef",
            "layer": "core4",
            "arch": arch,
            "name": name_tok.value,
            "params": params,
            "return_type": ret_type,
            "clobbers": clobbers,
            "span": dict(at_tok.span),
            "tags": ["@no_alloc"],
            "instructions": instructions,
        }

    def _parse_core1_block(self) -> list[dict[str, Any]]:
        self.expect("LBRACE")
        self.skip_newlines()
        insts: list[dict[str, Any]] = []
        while self.peek().kind != "RBRACE":
            if self.peek().kind == "EOF":
                tok = self.peek()
                raise ParseError(
                    "Unterminated core1 '{' block before EOF",
                    span=Span.from_dict(tok.span),
                    layer="core1",
                )
            insts.append(self._parse_core1_inst())
            if self.peek().kind == "NEWLINE":
                self.skip_newlines()
            elif self.peek().kind != "RBRACE":
                tok = self.peek()
                raise ParseError(
                    f"Expected newline or '}}' after core1 instruction, got {tok.kind}",
                    span=Span.from_dict(tok.span),
                    layer="core1",
                )
        self.expect("RBRACE")
        return insts

    def _parse_core1_inst(self) -> dict[str, Any]:
        tok = self.peek()
        if tok.kind == "IDENT" and tok.value == "ret":
            t = self.advance()
            return {"node": "Ret", "layer": "core1", "span": dict(t.span), "tags": ["@no_alloc"]}
        if tok.kind == "IDENT" and tok.value == "syscall":
            t = self.advance()
            return {"node": "Syscall", "layer": "core1", "span": dict(t.span), "tags": ["@no_alloc"]}
        if tok.kind == "IDENT" and tok.value in X86_64_REGISTERS:
            dst_tok = self.advance()
            op_tok = self.peek()
            if op_tok.kind == "EQ":
                self.advance()
                rhs = self.peek()
                if rhs.kind == "MINUS" and self.peek(1).kind == "INT":
                    self.advance()
                    val = -int(self.advance().value)
                    return {
                        "node": "MovImm",
                        "layer": "core1",
                        "dst": dst_tok.value,
                        "value": val,
                        "span": dict(dst_tok.span),
                        "tags": ["@no_alloc"],
                    }
                if rhs.kind == "INT":
                    val = int(self.advance().value)
                    return {
                        "node": "MovImm",
                        "layer": "core1",
                        "dst": dst_tok.value,
                        "value": val,
                        "span": dict(dst_tok.span),
                        "tags": ["@no_alloc"],
                    }
                if rhs.kind == "IDENT":
                    src_tok = self.advance()
                    return {
                        "node": "MovReg",
                        "layer": "core1",
                        "dst": dst_tok.value,
                        "src": src_tok.value,
                        "span": dict(dst_tok.span),
                        "tags": ["@no_alloc"],
                    }
            elif op_tok.kind in ("PLUSEQ", "MINUSEQ", "STAREQ"):
                self.advance()
                src_tok = self.expect("IDENT")
                node_name = {"PLUSEQ": "AddReg", "MINUSEQ": "SubReg", "STAREQ": "MulReg"}[op_tok.kind]
                return {
                    "node": node_name,
                    "layer": "core1",
                    "dst": dst_tok.value,
                    "src": src_tok.value,
                    "span": dict(dst_tok.span),
                    "tags": ["@no_alloc"],
                }
        raise ParseError(
            f"Unsupported core1 instruction starting with {tok.kind} ('{tok.value}')",
            span=Span.from_dict(tok.span),
            layer="core1",
        )

    def parse_stmt(self) -> dict[str, Any]:
        tok = self.peek()
        if tok.kind == "IDENT" and tok.value == "table":
            return self.parse_table_decl()
        if tok.kind == "IDENT" and self.peek(1).kind == "DOT":
            return self.parse_field_store()
        if tok.kind == "IDENT" and self.peek(1).kind in ("EQ", "COLON"):
            return self.parse_assign_stmt()
        if tok.kind == "IDENT" and tok.value == "if":
            return self.parse_if_stmt()
        if tok.kind == "IDENT" and tok.value == "match":
            return self.parse_match_stmt()
        if tok.kind == "IDENT" and tok.value == "loop":
            return self.parse_loop_stmt()
        if tok.kind == "IDENT" and tok.value == "return":
            return self.parse_return_stmt()
        if tok.kind == "IDENT" and tok.value == "exit":
            return self.parse_exit_stmt()
        if tok.kind == "IDENT" and tok.value == "print":
            return self.parse_print_stmt()
        raise ParseError(
            f"Unsupported statement starting with {tok.kind} ('{tok.value}')",
            span=Span.from_dict(tok.span),
            layer="core4",
        )

    def parse_table_decl(self) -> dict[str, Any]:
        kw = self.expect_ident("table")
        name_tok = self.expect("IDENT")
        self.expect("LBRACKET")
        rows_tok = self.expect("INT")
        self.expect("RBRACKET")
        self.expect("LBRACE")
        self.skip_newlines()
        fields: list[dict[str, str]] = []
        while self.peek().kind != "RBRACE":
            f_name = self.expect("IDENT").value
            self.expect("COLON")
            f_type = self.expect("IDENT").value
            fields.append({"name": f_name, "type": f_type})
            if self.peek().kind == "NEWLINE":
                self.skip_newlines()
            elif self.peek().kind != "RBRACE":
                t = self.peek()
                raise ParseError(
                    f"Expected newline or '}}' after table field, got {t.kind}",
                    span=Span.from_dict(t.span),
                    layer="core4",
                )
        self.expect("RBRACE")
        return {
            "node": "TableDecl",
            "layer": "core4",
            "name": name_tok.value,
            "rows": int(rows_tok.value),
            "fields": fields,
            "span": dict(kw.span),
            "tags": [],
        }

    def parse_field_store(self) -> dict[str, Any]:
        tbl_tok = self.expect("IDENT")
        self.expect("DOT")
        field_tok = self.expect("IDENT")
        self.expect("LBRACKET")
        idx_expr = self.parse_expr()
        self.expect("RBRACKET")
        self.expect("EQ")
        val_expr = self.parse_expr()
        return {
            "node": "FieldStore",
            "layer": "core4",
            "table": tbl_tok.value,
            "field": field_tok.value,
            "index": idx_expr,
            "value": val_expr,
            "span": dict(tbl_tok.span),
            "tags": ["@no_alloc"],
        }

    def parse_return_stmt(self) -> dict[str, Any]:
        kw = self.expect_ident("return")
        val = self.parse_expr()
        return {
            "node": "ReturnStmt",
            "layer": "core4",
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
            "value": val,
        }

    def parse_block(self) -> list[dict[str, Any]]:
        self.expect("LBRACE")
        self.skip_newlines()
        stmts: list[dict[str, Any]] = []
        while self.peek().kind != "RBRACE":
            if self.peek().kind == "EOF":
                tok = self.peek()
                raise ParseError(
                    "Unterminated '{' block before EOF",
                    span=Span.from_dict(tok.span),
                    layer="core4",
                )
            stmts.append(self.parse_stmt())
            if self.peek().kind == "NEWLINE":
                self.skip_newlines()
            elif self.peek().kind != "RBRACE":
                tok = self.peek()
                raise ParseError(
                    f"Expected newline or '}}' after statement, got {tok.kind} ('{tok.value}')",
                    span=Span.from_dict(tok.span),
                    layer="core4",
                )
        self.expect("RBRACE")
        return stmts

    def parse_cond(self) -> dict[str, Any]:
        return self.parse_or_cond()

    def parse_or_cond(self) -> dict[str, Any]:
        left = self.parse_and_cond()
        while self.peek().kind == "IDENT" and self.peek().value == "or":
            op_tok = self.advance()
            right = self.parse_and_cond()
            left = {
                "node": "BoolOp",
                "layer": "core4",
                "op": "or",
                "left": left,
                "right": right,
                "span": dict(op_tok.span),
                "tags": [],
            }
        return left

    def parse_and_cond(self) -> dict[str, Any]:
        left = self.parse_cmp_expr()
        while self.peek().kind == "IDENT" and self.peek().value == "and":
            op_tok = self.advance()
            right = self.parse_cmp_expr()
            left = {
                "node": "BoolOp",
                "layer": "core4",
                "op": "and",
                "left": left,
                "right": right,
                "span": dict(op_tok.span),
                "tags": [],
            }
        return left

    def parse_cmp_expr(self) -> dict[str, Any]:
        left = self.parse_expr()
        tok = self.peek()
        if tok.kind in ("EQEQ", "NEQ", "LT", "LTE", "GT", "GTE"):
            op_tok = self.advance()
            right = self.parse_expr()
            return {
                "node": "CmpOp",
                "layer": "core4",
                "op": op_tok.value,
                "left": left,
                "right": right,
                "span": dict(op_tok.span),
                "tags": [],
            }
        # Allow standalone boolean expressions (`if flag { ... }`, `if true { ... }`)
        if left["node"] in ("BoolLit", "VarRef", "FieldLoad"):
            return left
        raise ParseError(
            f"Expected comparison operator, got {tok.kind} ('{tok.value}')",
            span=Span.from_dict(tok.span),
            layer="core4",
        )

    def parse_if_stmt(self) -> dict[str, Any]:
        kw = self.expect("IDENT")
        cond = self.parse_cond()
        then_body = self.parse_block()
        else_body: list[dict[str, Any]] = []
        if self.peek().kind == "IDENT" and self.peek().value == "else":
            self.advance()
            if self.peek().kind == "IDENT" and self.peek().value == "if":
                else_body = [self.parse_if_stmt()]
            else:
                else_body = self.parse_block()
        return {
            "node": "IfStmt",
            "layer": "core4",
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
            "cond": cond,
            "then_body": then_body,
            "else_body": else_body,
        }

    def parse_match_stmt(self) -> dict[str, Any]:
        kw = self.expect_ident("match")
        subject = self.parse_expr()
        self.expect("LBRACE")
        self.skip_newlines()
        cases: list[dict[str, Any]] = []
        else_body: list[dict[str, Any]] = []
        while self.peek().kind != "RBRACE":
            tok = self.peek()
            if tok.kind == "IDENT" and tok.value == "case":
                c_tok = self.advance()
                c_val = self.parse_expr()
                c_body = self.parse_block()
                cases.append({"value": c_val, "body": c_body, "span": dict(c_tok.span)})
            elif tok.kind == "IDENT" and tok.value == "else":
                self.advance()
                else_body = self.parse_block()
            else:
                raise ParseError(
                    f"Expected 'case', 'else', or '}}' inside match, got {tok.kind} ('{tok.value}')",
                    span=Span.from_dict(tok.span),
                    layer="core4",
                )
            self.skip_newlines()
        self.expect("RBRACE")
        return {
            "node": "MatchStmt",
            "layer": "core4",
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
            "subject": subject,
            "cases": cases,
            "else_body": else_body,
        }

    def parse_loop_stmt(self) -> dict[str, Any]:
        kw = self.expect("IDENT")
        cond = self.parse_cond()
        body = self.parse_block()
        return {
            "node": "LoopStmt",
            "layer": "core4",
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
            "cond": cond,
            "body": body,
        }

    def parse_assign_stmt(self) -> dict[str, Any]:
        name_tok = self.expect("IDENT")
        explicit_type: str | None = None
        if self.peek().kind == "COLON":
            self.advance()
            explicit_type = self.expect("IDENT").value
        self.expect("EQ")
        value = self.parse_expr()
        stmt: dict[str, Any] = {
            "node": "AssignStmt",
            "layer": "core4",
            "name": name_tok.value,
            "span": dict(name_tok.span),
            "tags": ["@no_alloc"],
            "value": value,
        }
        if explicit_type is not None:
            stmt["type"] = explicit_type
        return stmt

    def parse_print_stmt(self) -> dict[str, Any]:
        kw = self.expect("IDENT")
        self.expect("LPAREN")
        if self.peek().kind == "STRING":
            str_tok = self.advance()
            val: dict[str, Any] = {
                "node": "StrLit",
                "layer": "core4",
                "type": "[]u8",
                "value": str_tok.value,
                "span": dict(str_tok.span),
                "tags": [],
            }
        else:
            val = self.parse_expr()
        self.expect("RPAREN")
        return {
            "node": "PrintStmt",
            "layer": "core4",
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
            "value": val,
        }

    def parse_exit_stmt(self) -> dict[str, Any]:
        kw = self.expect("IDENT")
        self.expect("LPAREN")
        code = self.parse_expr()
        self.expect("RPAREN")
        return {
            "node": "ExitStmt",
            "layer": "core4",
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
            "code": code,
        }

    def parse_expr(self) -> dict[str, Any]:
        return self.parse_additive()

    def parse_additive(self) -> dict[str, Any]:
        left = self.parse_multiplicative()
        while self.peek().kind in ("PLUS", "MINUS"):
            op_tok = self.advance()
            right = self.parse_multiplicative()
            left = {
                "node": "BinOp",
                "layer": "core4",
                "op": op_tok.value,
                "left": left,
                "right": right,
                "span": dict(op_tok.span),
                "tags": [],
            }
        return left

    def parse_multiplicative(self) -> dict[str, Any]:
        left = self.parse_unary()
        while self.peek().kind in ("STAR", "SLASH"):
            op_tok = self.advance()
            right = self.parse_unary()
            left = {
                "node": "BinOp",
                "layer": "core4",
                "op": op_tok.value,
                "left": left,
                "right": right,
                "span": dict(op_tok.span),
                "tags": [],
            }
        return left

    def parse_unary(self) -> dict[str, Any]:
        tok = self.peek()
        if tok.kind == "MINUS":
            minus_tok = self.advance()
            if self.peek().kind == "INT":
                int_tok = self.advance()
                return {
                    "node": "IntLit",
                    "layer": "core4",
                    "type": "i64",
                    "value": -int(int_tok.value),
                    "span": dict(minus_tok.span),
                    "tags": [],
                }
            if self.peek().kind == "FLOAT":
                flt_tok = self.advance()
                return {
                    "node": "FloatLit",
                    "layer": "core4",
                    "type": "f64",
                    "value": -float(flt_tok.value),
                    "span": dict(minus_tok.span),
                    "tags": [],
                }
            operand = self.parse_unary()
            return {
                "node": "UnaryOp",
                "layer": "core4",
                "op": "-",
                "operand": operand,
                "span": dict(minus_tok.span),
                "tags": [],
            }
        return self.parse_primary()

    def parse_primary(self) -> dict[str, Any]:
        tok = self.peek()
        if tok.kind == "INT":
            int_tok = self.advance()
            return {
                "node": "IntLit",
                "layer": "core4",
                "type": "i64",
                "value": int(int_tok.value),
                "span": dict(int_tok.span),
                "tags": [],
            }
        if tok.kind == "FLOAT":
            flt_tok = self.advance()
            return {
                "node": "FloatLit",
                "layer": "core4",
                "type": "f64",
                "value": float(flt_tok.value),
                "span": dict(flt_tok.span),
                "tags": [],
            }
        if tok.kind == "IDENT" and tok.value in ("true", "false"):
            b_tok = self.advance()
            return {
                "node": "BoolLit",
                "layer": "core4",
                "type": "bool",
                "value": b_tok.value == "true",
                "span": dict(b_tok.span),
                "tags": [],
            }
        if tok.kind == "IDENT":
            ident_tok = self.advance()
            if self.peek().kind == "LPAREN":
                self.advance()
                args: list[dict[str, Any]] = []
                if self.peek().kind != "RPAREN":
                    while True:
                        args.append(self.parse_expr())
                        if self.peek().kind == "COMMA":
                            self.advance()
                        else:
                            break
                self.expect("RPAREN")
                return {
                    "node": "CallExpr",
                    "layer": "core4",
                    "callee": ident_tok.value,
                    "args": args,
                    "span": dict(ident_tok.span),
                    "tags": [],
                }
            if self.peek().kind == "DOT":
                self.advance()
                member_tok = self.expect("IDENT")
                if member_tok.value == "count" and self.peek().kind == "LPAREN":
                    self.advance()
                    left_col = self.expect("IDENT").value
                    op_tok = self.peek()
                    if op_tok.kind not in ("GT", "LT", "EQEQ"):
                        raise ParseError(
                            f"table.count() supports '>', '<', '==', got {op_tok.kind}",
                            span=Span.from_dict(op_tok.span),
                            layer="core4",
                        )
                    self.advance()
                    right_col = self.expect("IDENT").value
                    self.expect("RPAREN")
                    return {
                        "node": "TableCount",
                        "layer": "core4",
                        "table": ident_tok.value,
                        "left_field": left_col,
                        "op": op_tok.value,
                        "right_field": right_col,
                        "span": dict(ident_tok.span),
                        "tags": ["@readonly", "@noalias", "@bounds_ok"],
                    }
                if member_tok.value == "sum" and self.peek().kind == "LPAREN":
                    self.advance()
                    col = self.expect("IDENT").value
                    self.expect("RPAREN")
                    return {
                        "node": "TableSum",
                        "layer": "core4",
                        "table": ident_tok.value,
                        "field": col,
                        "span": dict(ident_tok.span),
                        "tags": ["@readonly", "@noalias", "@bounds_ok"],
                    }
                self.expect("LBRACKET")
                idx_expr = self.parse_expr()
                self.expect("RBRACKET")
                return {
                    "node": "FieldLoad",
                    "layer": "core4",
                    "table": ident_tok.value,
                    "field": member_tok.value,
                    "index": idx_expr,
                    "span": dict(ident_tok.span),
                    "tags": [],
                }
            return {
                "node": "VarRef",
                "layer": "core4",
                "name": ident_tok.value,
                "span": dict(ident_tok.span),
                "tags": [],
            }
        if tok.kind == "LPAREN":
            self.advance()
            expr = self.parse_expr()
            self.expect("RPAREN")
            return expr
        raise ParseError(
            f"Expected expression, got {tok.kind} ('{tok.value}')",
            span=Span.from_dict(tok.span),
            layer="core4",
        )


def parse(source: str, filename: str = "<stdin>") -> dict[str, Any]:
    tokens = tokenize(source, filename=filename)
    return _Parser(tokens, filename).parse_program()
