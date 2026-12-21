from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from strata.frontend.lexer import Token, tokenize
from strata.ir.nodes import SIMD_REGISTERS, X86_64_REGISTERS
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

        imports: list[dict[str, Any]] = []
        functions: list[dict[str, Any]] = []
        body: list[dict[str, Any]] = []
        gvars: dict[str, int] = {}
        gvar_inits: list[tuple[int, int, dict[str, Any]]] = []
        gvar_first_span: dict[str, Any] | None = None
        while self.peek().kind != "EOF":
            tok = self.peek()
            if tok.kind == "IDENT" and tok.value == "import":
                imports.append(self.parse_import_stmt())
            elif tok.kind == "AT":
                functions.append(self.parse_annotated_fn())
            elif tok.kind == "IDENT" and tok.value == "pub":
                self.advance()
                if self.peek().kind == "AT":
                    fn_node = self.parse_annotated_fn()
                elif self.peek().kind == "IDENT" and self.peek().value == "extern":
                    fn_node = self.parse_extern_fn_def()
                else:
                    fn_node = self.parse_fn_def()
                fn_node["is_pub"] = True
                functions.append(fn_node)
            elif tok.kind == "IDENT" and tok.value == "extern":
                functions.append(self.parse_extern_fn_def())
            elif tok.kind == "IDENT" and tok.value == "fn":
                functions.append(self.parse_fn_def())
            elif tok.kind == "IDENT" and tok.value == "var":
                for gv_name, gv_init, gv_span in self.parse_global_var_decl():
                    if gv_name in gvars:
                        raise ParseError(
                            f"Duplicate global var '{gv_name}'",
                            span=Span.from_dict(gv_span),
                            layer="core4",
                        )
                    slot = len(gvars)
                    gvars[gv_name] = slot
                    if gvar_first_span is None:
                        gvar_first_span = dict(gv_span)
                    if gv_init != 0:
                        gvar_inits.append((slot, gv_init, dict(gv_span)))
            elif tok.kind == "IDENT" and tok.value == "table":
                body.extend(self.parse_table_decl_stmts())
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

        if gvars:
            safe_stem = re.sub(r"[^a-zA-Z0-9_]", "_", Path(self.filename).stem) or "main"
            gv_tbl = f"__gv_{safe_stem}"
            gv_span = gvar_first_span or Span(self.filename, 1, 1).to_dict()
            init_nodes: list[dict[str, Any]] = [
                {
                    "node": "TableDecl",
                    "layer": "core4",
                    "name": gv_tbl,
                    "rows": len(gvars),
                    "layout": "SoA",
                    "fields": [{"name": "v", "type": "i64"}],
                    "span": dict(gv_span),
                    "tags": [],
                }
            ]
            for slot, iv, sp in gvar_inits:
                init_nodes.append(
                    {
                        "node": "FieldStore",
                        "layer": "core4",
                        "table": gv_tbl,
                        "field": "v",
                        "index": {"node": "IntLit", "layer": "core4", "type": "i64", "value": slot, "span": dict(sp), "tags": []},
                        "value": {"node": "IntLit", "layer": "core4", "type": "i64", "value": iv, "span": dict(sp), "tags": []},
                        "span": dict(sp),
                        "tags": ["@no_alloc"],
                        "is_static_init": True,
                    }
                )
            body = init_nodes + [self._rewrite_globals(s, gv_tbl, gvars, set()) for s in body]
            new_fns: list[dict[str, Any]] = []
            for fn in functions:
                shadowed = {p["name"] for p in fn.get("params", [])}
                fn["body"] = [self._rewrite_globals(s, gv_tbl, gvars, shadowed) for s in fn.get("body", [])]
                new_fns.append(fn)
            functions = new_fns

        first_span = (
            dict(body[0]["span"])
            if body
            else dict(functions[0]["span"])
            if functions
            else dict(imports[0]["span"])
        )
        program: dict[str, Any] = {
            "node": "Program",
            "layer": "core4",
            "span": first_span,
            "tags": ["@no_alloc"],
            "body": body,
        }
        if imports:
            program["imports"] = imports
        if functions:
            program["functions"] = functions
        validate_ir(program, "core4")
        return program

    def parse_global_var_decl(self) -> list[tuple[str, int, dict[str, Any]]]:
        kw = self.expect_ident("var")
        names = [self.expect("IDENT").value]
        while self.peek().kind == "COMMA":
            self.advance()
            names.append(self.expect("IDENT").value)
        self.expect("COLON")
        self._parse_type_name()
        init_val = 0
        if self.peek().kind == "EQ":
            self.advance()
            neg = False
            if self.peek().kind == "MINUS":
                self.advance()
                neg = True
            num_tok = self.expect("INT")
            init_val = -int(num_tok.value, 0) if neg else int(num_tok.value, 0)
        return [(n, init_val, dict(kw.span)) for n in names]

    def _rewrite_globals(self, node: Any, gv_tbl: str, gvars: dict[str, int], shadowed: set[str]) -> Any:
        if isinstance(node, list):
            return [self._rewrite_globals(x, gv_tbl, gvars, shadowed) for x in node]
        if not isinstance(node, dict):
            return node
        kind = node.get("node")
        if kind == "VarRef" and node.get("name") in gvars and node["name"] not in shadowed:
            sp = dict(node["span"])
            return {
                "node": "FieldLoad",
                "layer": "core4",
                "table": gv_tbl,
                "field": "v",
                "index": {"node": "IntLit", "layer": "core4", "type": "i64", "value": gvars[node["name"]], "span": sp, "tags": []},
                "span": dict(sp),
                "tags": [],
            }
        if kind == "AssignStmt" and node.get("name") in gvars and node["name"] not in shadowed and "type" not in node:
            sp = dict(node["span"])
            return {
                "node": "FieldStore",
                "layer": "core4",
                "table": gv_tbl,
                "field": "v",
                "index": {"node": "IntLit", "layer": "core4", "type": "i64", "value": gvars[node["name"]], "span": sp, "tags": []},
                "value": self._rewrite_globals(node["value"], gv_tbl, gvars, shadowed),
                "span": dict(sp),
                "tags": ["@no_alloc"],
            }
        if kind == "PrintStmt" and node.get("value", {}).get("node") == "StrLit" and "{" in node["value"]["value"]:
            out = {k: (v if k in ("span", "tags") else self._rewrite_globals(v, gv_tbl, gvars, shadowed)) for k, v in node.items()}
            txt = node["value"]["value"]
            ie = dict(out.get("interp_exprs") or {})
            sp = dict(node["span"])
            for m in re.finditer(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", txt):
                gname = m.group(1)
                if gname in gvars and gname not in shadowed and gname not in ie:
                    ie[gname] = {
                        "node": "FieldLoad",
                        "layer": "core4",
                        "table": gv_tbl,
                        "field": "v",
                        "index": {"node": "IntLit", "layer": "core4", "type": "i64", "value": gvars[gname], "span": dict(sp), "tags": []},
                        "span": dict(sp),
                        "tags": [],
                    }
            if ie:
                out["interp_exprs"] = ie
            return out
        return {k: (v if k in ("span", "tags") else self._rewrite_globals(v, gv_tbl, gvars, shadowed)) for k, v in node.items()}

    def parse_import_stmt(self) -> dict[str, Any]:
        kw = self.expect_ident("import")
        parts = [self.expect("IDENT").value]
        while self.peek().kind == "DOT":
            self.advance()
            parts.append(self.expect("IDENT").value)
        return {
            "node": "ImportStmt",
            "layer": "core4",
            "path": parts,
            "alias": parts[-1],
            "span": dict(kw.span),
            "tags": [],
        }

    def _parse_type_name(self) -> str:
        if self.peek().kind == "LBRACKET":
            self.advance()
            self.expect("RBRACKET")
            elem = self.expect("IDENT").value
            return f"[]{elem}"
        base = self.expect("IDENT").value
        if base == "Result" and self.peek().kind == "LT":
            self.advance()
            ok_t = self._parse_type_name()
            self.expect("COMMA")
            err_t = self._parse_type_name()
            self.expect("GT")
            return f"Result<{ok_t},{err_t}>"
        if base == "Option" and self.peek().kind == "LT":
            self.advance()
            ok_t = self._parse_type_name()
            self.expect("GT")
            return f"Result<{ok_t},i64>"
        return base

    def _parse_params(self) -> list[dict[str, Any]]:
        self.expect("LPAREN")
        params: list[dict[str, Any]] = []
        if self.peek().kind != "RPAREN":
            while True:
                p_tok = self.expect("IDENT")
                p_type = "i64"
                if self.peek().kind == "COLON":
                    self.advance()
                    p_type = self._parse_type_name()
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
        is_option_return = False
        if self.peek().kind == "ARROW":
            self.advance()
            if self.peek().kind == "IDENT" and self.peek().value == "Option":
                is_option_return = True
            ret_type = self._parse_type_name()
        if self.peek().kind == "EQ":
            eq_tok = self.advance()
            expr = self.parse_expr()
            body = [{
                "node": "ReturnStmt",
                "layer": "core4",
                "span": dict(eq_tok.span),
                "tags": ["@no_alloc"],
                "value": expr,
            }]
        else:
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
            "is_option_return": is_option_return,
            "span": dict(kw.span),
            "tags": tags,
            "body": body,
            "explicit_no_alloc": bool(extra_tags and "@no_alloc" in extra_tags),
            "explicit_no_io": bool(extra_tags and "@no_io" in extra_tags),
            "explicit_no_syscall": bool(extra_tags and "@no_syscall" in extra_tags),
            "explicit_pure": bool(extra_tags and "@pure" in extra_tags),
            "explicit_must_close": bool(extra_tags and "@must_close" in extra_tags),
        }

    def parse_extern_fn_def(
        self,
        *,
        extra_tags: list[str] | None = None,
        target_os: str | None = None,
    ) -> dict[str, Any]:
        kw = self.expect_ident("extern")
        dll_tok = self.expect("STRING")
        self.expect_ident("fn")
        name_tok = self.expect("IDENT")
        params = self._parse_params()
        ret_type = "i64"
        if self.peek().kind == "ARROW":
            self.advance()
            ret_type = self._parse_type_name()
        tags = list(extra_tags) if extra_tags else []
        if "@no_alloc" not in tags:
            tags.append("@no_alloc")
        node: dict[str, Any] = {
            "node": "ExternFnDef",
            "layer": "core4",
            "name": name_tok.value,
            "dll": dll_tok.value,
            "extern_name": name_tok.value,
            "params": params,
            "return_type": ret_type,
            "span": dict(kw.span),
            "tags": tags,
        }
        if target_os is not None:
            node["target_os"] = target_os
        return node

    def parse_annotated_fn(self) -> dict[str, Any]:
        tags: list[str] = []
        mutate_min_score: int | None = None
        target_os: str | None = None
        while self.peek().kind == "AT":
            if self.peek(1).kind == "IDENT" and self.peek(1).value == "arch":
                fn = self.parse_annotated_core1_fn()
                if target_os is not None:
                    fn["target_os"] = target_os
                return fn
            self.advance()
            tag_name = self.expect("IDENT").value
            if tag_name == "target":
                self.expect("LPAREN")
                os_tok = self.expect("IDENT")
                self.expect("RPAREN")
                if os_tok.value not in ("linux", "windows", "macos", "freebsd"):
                    raise ParseError(
                        f"Unsupported @target OS '{os_tok.value}' (expected linux, windows, macos, freebsd)",
                        span=Span.from_dict(os_tok.span),
                        layer="core4",
                    )
                target_os = os_tok.value
                tags.append(f"@target({target_os})")
            elif tag_name == "mutate":
                if self.peek().kind == "LPAREN":
                    self.advance()
                    score_tok = self.expect("INT")
                    self.expect("RPAREN")
                    mutate_min_score = int(score_tok.value)
                else:
                    mutate_min_score = 100
                tags.append(f"@mutate({mutate_min_score})")
            else:
                tags.append(f"@{tag_name}")
            self.skip_newlines()
        is_pub = False
        if self.peek().kind == "IDENT" and self.peek().value == "pub":
            self.advance()
            is_pub = True
        if self.peek().kind == "IDENT" and self.peek().value == "extern":
            fn = self.parse_extern_fn_def(extra_tags=tags, target_os=target_os)
        else:
            fn = self.parse_fn_def(extra_tags=tags)
            if target_os is not None:
                fn["target_os"] = target_os
        if is_pub:
            fn["is_pub"] = True
        if mutate_min_score is not None:
            fn["mutate_min_score"] = mutate_min_score
        return fn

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
        if tok.kind == "IDENT" and tok.value in (X86_64_REGISTERS | SIMD_REGISTERS):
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
        if tok.kind == "IDENT" and tok.value == "const":
            return self.parse_const_decl()
        if tok.kind == "IDENT" and tok.value == "test":
            return self.parse_test_decl()
        if tok.kind == "IDENT" and tok.value == "benchmark":
            return self.parse_bench_decl()
        if tok.kind == "IDENT" and tok.value == "assert":
            return self.parse_assert_stmt()
        if tok.kind == "IDENT" and tok.value == "with":
            return self.parse_mock_scope()
        if tok.kind == "IDENT" and tok.value == "defer":
            kw = self.advance()
            inner = self.parse_stmt()
            return {"node": "DeferStmt", "layer": "core4", "stmt": inner, "span": dict(kw.span), "tags": ["@no_alloc"]}
        if tok.kind == "IDENT" and tok.value == "struct":
            return self.parse_struct_decl()
        if tok.kind == "IDENT" and tok.value == "enum":
            return self.parse_enum_decl()
        if tok.kind == "IDENT" and tok.value == "table":
            return self.parse_table_decl()
        if tok.kind == "IDENT" and tok.value == "buf":
            return self.parse_buf_decl()
        if tok.kind == "IDENT" and self.peek(1).kind == "LBRACKET":
            return self.parse_buf_store()
        if tok.kind == "IDENT" and tok.value == "os" and self.peek(1).kind == "DOT" and self.peek(2).value in ("mkdir", "rmdir", "remove", "rename", "exists"):
            return self.parse_os_path_op(as_stmt=True)
        if tok.kind == "IDENT" and self.peek(1).kind == "DOT" and self.peek(2).kind == "IDENT" and self.peek(3).kind == "LPAREN":
            expr = self.parse_primary()
            return {"node": "ExprStmt", "layer": "core4", "expr": expr, "span": dict(tok.span), "tags": ["@no_alloc"]}
        if tok.kind == "IDENT" and self.peek(1).kind == "DOT":
            return self.parse_field_store()
        if tok.kind == "IDENT" and self.peek(1).kind in ("EQ", "COLON", "PLUSEQ", "MINUSEQ", "STAREQ"):
            return self.parse_assign_stmt()
        if tok.kind == "IDENT" and tok.value == "if":
            return self.parse_if_stmt()
        if tok.kind == "IDENT" and tok.value == "guard":
            return self.parse_guard_stmt()
        if tok.kind == "IDENT" and tok.value == "match":
            return self.parse_match_stmt()
        if tok.kind == "IDENT" and tok.value == "loop":
            return self.parse_loop_stmt()
        if tok.kind == "IDENT" and tok.value == "for":
            return self.parse_for_stmt()
        if tok.kind == "IDENT" and tok.value == "break":
            t = self.advance()
            return {"node": "BreakStmt", "layer": "core4", "span": dict(t.span), "tags": ["@no_alloc"]}
        if tok.kind == "IDENT" and tok.value == "continue":
            t = self.advance()
            return {"node": "ContinueStmt", "layer": "core4", "span": dict(t.span), "tags": ["@no_alloc"]}
        if tok.kind == "IDENT" and tok.value == "return":
            return self.parse_return_stmt()
        if tok.kind == "IDENT" and tok.value == "exit":
            return self.parse_exit_stmt()
        if tok.kind == "IDENT" and tok.value == "print":
            return self.parse_print_stmt()
        if tok.kind == "IDENT" and tok.value == "file_write_buf" and self.peek(1).kind == "LPAREN":
            expr = self.parse_primary()
            return {"node": "ExprStmt", "layer": "core4", "expr": expr, "span": dict(tok.span), "tags": ["@no_alloc"]}
        if tok.kind == "IDENT" and tok.value == "file_write":
            return self.parse_file_write_stmt()
        if tok.kind == "IDENT" and tok.value == "file_close":
            return self.parse_file_close_stmt()
        if tok.kind == "IDENT" and self.peek(1).kind == "LPAREN":
            expr = self.parse_primary()
            return {"node": "ExprStmt", "layer": "core4", "expr": expr, "span": dict(tok.span), "tags": ["@no_alloc"]}
        raise ParseError(
            f"Unsupported statement starting with {tok.kind} ('{tok.value}')",
            span=Span.from_dict(tok.span),
            layer="core4",
        )

    def parse_test_decl(self) -> dict[str, Any]:
        kw = self.expect_ident("test")
        name_tok = self.expect("STRING")
        body = self.parse_block()
        return {
            "node": "TestDecl",
            "layer": "core4",
            "name": name_tok.value,
            "body": body,
            "span": dict(kw.span),
            "tags": [],
        }

    def parse_bench_decl(self) -> dict[str, Any]:
        kw = self.expect_ident("benchmark")
        name_tok = self.expect("STRING")
        body = self.parse_block()
        return {
            "node": "BenchDecl",
            "layer": "core4",
            "name": name_tok.value,
            "body": body,
            "span": dict(kw.span),
            "tags": [],
        }

    def parse_assert_stmt(self) -> dict[str, Any]:
        kw = self.expect_ident("assert")
        self.expect("LPAREN")
        cond = self.parse_cond()
        self.expect("RPAREN")
        return {
            "node": "AssertStmt",
            "layer": "core4",
            "cond": cond,
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
        }

    def _parse_dotted_fn_name(self) -> str:
        name = self.expect("IDENT").value
        while self.peek().kind == "DOT":
            self.advance()
            name = f"{name}.{self.expect('IDENT').value}"
        return name

    def parse_mock_scope(self) -> dict[str, Any]:
        kw = self.expect_ident("with")
        self.expect_ident("mock")
        bindings: list[dict[str, str]] = []
        while True:
            orig = self._parse_dotted_fn_name()
            self.expect("EQ")
            repl = self._parse_dotted_fn_name()
            bindings.append({"orig": orig, "mock": repl})
            if self.peek().kind == "COMMA":
                self.advance()
            else:
                break
        body = self.parse_block()
        return {
            "node": "MockScope",
            "layer": "core4",
            "bindings": bindings,
            "body": body,
            "span": dict(kw.span),
            "tags": [],
        }

    def parse_const_decl(self) -> dict[str, Any]:
        kw = self.expect_ident("const")
        name_tok = self.expect("IDENT")
        self.expect("EQ")
        val_expr = self.parse_expr()
        return {
            "node": "ConstDecl",
            "layer": "core4",
            "name": name_tok.value,
            "value": val_expr,
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
        }

    def parse_struct_decl(self) -> dict[str, Any]:
        kw = self.expect_ident("struct")
        name_tok = self.expect("IDENT")
        self.expect("LBRACE")
        self.skip_newlines()
        fields: list[dict[str, str]] = []
        while self.peek().kind != "RBRACE":
            f_name = self.expect("IDENT").value
            self.expect("COLON")
            f_type = self._parse_type_name()
            fields.append({"name": f_name, "type": f_type})
            if self.peek().kind == "NEWLINE":
                self.skip_newlines()
            elif self.peek().kind != "RBRACE":
                t = self.peek()
                raise ParseError(
                    f"Expected newline or '}}' after struct field, got {t.kind}",
                    span=Span.from_dict(t.span),
                    layer="core4",
                )
        self.expect("RBRACE")
        return {
            "node": "StructDecl",
            "layer": "core4",
            "name": name_tok.value,
            "fields": fields,
            "span": dict(kw.span),
            "tags": [],
        }

    def parse_buf_decl(self) -> dict[str, Any]:
        kw = self.expect_ident("buf")
        name_tok = self.expect("IDENT")
        self.expect("LBRACKET")
        size_tok = self.expect("INT")
        self.expect("RBRACKET")
        return {
            "node": "BufDecl",
            "layer": "core4",
            "name": name_tok.value,
            "size": int(size_tok.value, 0),
            "span": dict(kw.span),
            "tags": [],
        }

    def parse_buf_store(self) -> dict[str, Any]:
        name_tok = self.expect("IDENT")
        self.expect("LBRACKET")
        idx_expr = self.parse_expr()
        self.expect("RBRACKET")
        op_tok = self.peek()
        if op_tok.kind in ("PLUSEQ", "MINUSEQ", "STAREQ"):
            self.advance()
            rhs = self.parse_expr()
            op_char = {"PLUSEQ": "+", "MINUSEQ": "-", "STAREQ": "*"}[op_tok.kind]
            load_node = {
                "node": "FieldLoad",
                "layer": "core4",
                "table": tbl_tok.value,
                "field": field_tok.value,
                "index": idx_expr,
                "span": dict(tbl_tok.span),
                "tags": [],
            }
            val_expr: dict[str, Any] = {
                "node": "BinOp",
                "layer": "core4",
                "op": op_char,
                "left": load_node,
                "right": rhs,
                "span": dict(op_tok.span),
                "tags": [],
            }
        else:
            self.expect("EQ")
            val_expr = self.parse_expr()
        return {
            "node": "BufStore",
            "layer": "core4",
            "buf": name_tok.value,
            "index": idx_expr,
            "value": val_expr,
            "span": dict(name_tok.span),
            "tags": ["@no_alloc"],
        }

    def parse_table_decl_stmts(self) -> list[dict[str, Any]]:
        kw = self.expect_ident("table")
        name_tok = self.expect("IDENT")
        self.expect("LBRACKET")
        rows_tok = self.expect("INT")
        rows = int(rows_tok.value)
        self.expect("RBRACKET")
        if self.peek().kind == "EQ":
            self.advance()
            self.expect("LBRACKET")
            values: list[tuple[int, dict[str, Any]]] = []
            self.skip_newlines()
            while self.peek().kind != "RBRACKET":
                neg = False
                sp = dict(self.peek().span)
                if self.peek().kind == "MINUS":
                    self.advance()
                    neg = True
                num_tok = self.expect("INT")
                iv = -int(num_tok.value, 0) if neg else int(num_tok.value, 0)
                values.append((iv, sp))
                self.skip_newlines()
                if self.peek().kind == "COMMA":
                    self.advance()
                    self.skip_newlines()
                elif self.peek().kind != "RBRACKET":
                    t = self.peek()
                    raise ParseError(
                        f"Expected ',' or ']' in table initializer, got {t.kind}",
                        span=Span.from_dict(t.span),
                        layer="core4",
                    )
            self.expect("RBRACKET")
            if len(values) > rows:
                raise ParseError(
                    f"Table '{name_tok.value}' initializer has {len(values)} elements (capacity {rows})",
                    span=Span.from_dict(kw.span),
                    layer="core4",
                )
            stmts: list[dict[str, Any]] = [
                {
                    "node": "TableDecl",
                    "layer": "core4",
                    "name": name_tok.value,
                    "rows": rows,
                    "layout": "SoA",
                    "fields": [{"name": "v", "type": "i64"}],
                    "span": dict(kw.span),
                    "tags": [],
                }
            ]
            for idx, (iv, sp) in enumerate(values):
                if iv != 0:
                    stmts.append(
                        {
                            "node": "FieldStore",
                            "layer": "core4",
                            "table": name_tok.value,
                            "field": "v",
                            "index": {"node": "IntLit", "layer": "core4", "type": "i64", "value": idx, "span": dict(sp), "tags": []},
                            "value": {"node": "IntLit", "layer": "core4", "type": "i64", "value": iv, "span": dict(sp), "tags": []},
                            "span": dict(sp),
                            "tags": ["@no_alloc"],
                            "is_static_init": True,
                        }
                    )
            return stmts
        layout = "SoA"
        if self.peek().kind == "AT":
            self.advance()
            self.expect_ident("layout")
            self.expect("LPAREN")
            layout_tok = self.expect("IDENT")
            if layout_tok.value not in ("SoA", "AoS"):
                raise ParseError(
                    f"Unsupported table layout '{layout_tok.value}' (expected SoA or AoS)",
                    span=Span.from_dict(layout_tok.span),
                    layer="core4",
                )
            layout = layout_tok.value
            self.expect("RPAREN")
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
        return [
            {
                "node": "TableDecl",
                "layer": "core4",
                "name": name_tok.value,
                "rows": rows,
                "layout": layout,
                "fields": fields,
                "span": dict(kw.span),
                "tags": [],
            }
        ]

    def parse_table_decl(self) -> dict[str, Any]:
        return self.parse_table_decl_stmts()[0]

    def parse_field_store(self) -> dict[str, Any]:
        tbl_tok = self.expect("IDENT")
        self.expect("DOT")
        field_tok = self.expect("IDENT")
        if self.peek().kind != "LBRACKET":
            # Struct field assignment: p.x = val or p.x += val
            flat_name = f"{tbl_tok.value}__{field_tok.value}"
            op_tok = self.peek()
            if op_tok.kind in ("PLUSEQ", "MINUSEQ", "STAREQ"):
                self.advance()
                rhs = self.parse_expr()
                op_char = {"PLUSEQ": "+", "MINUSEQ": "-", "STAREQ": "*"}[op_tok.kind]
                val_e: dict[str, Any] = {
                    "node": "BinOp",
                    "layer": "core4",
                    "op": op_char,
                    "left": {"node": "VarRef", "layer": "core4", "name": flat_name, "span": dict(tbl_tok.span), "tags": []},
                    "right": rhs,
                    "span": dict(op_tok.span),
                    "tags": [],
                }
            else:
                self.expect("EQ")
                val_e = self.parse_expr()
            return {
                "node": "AssignStmt",
                "layer": "core4",
                "name": flat_name,
                "span": dict(tbl_tok.span),
                "tags": ["@no_alloc"],
                "value": val_e,
            }
        self.expect("LBRACKET")
        idx_expr = self.parse_expr()
        self.expect("RBRACKET")
        op_tok = self.peek()
        if op_tok.kind in ("PLUSEQ", "MINUSEQ", "STAREQ"):
            self.advance()
            rhs = self.parse_expr()
            op_char = {"PLUSEQ": "+", "MINUSEQ": "-", "STAREQ": "*"}[op_tok.kind]
            load_node = {
                "node": "FieldLoad",
                "layer": "core4",
                "table": tbl_tok.value,
                "field": field_tok.value,
                "index": idx_expr,
                "span": dict(tbl_tok.span),
                "tags": [],
            }
            val_expr: dict[str, Any] = {
                "node": "BinOp",
                "layer": "core4",
                "op": op_char,
                "left": load_node,
                "right": rhs,
                "span": dict(op_tok.span),
                "tags": [],
            }
        else:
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
        if self.peek().kind in ("NEWLINE", "RBRACE", "EOF"):
            val: dict[str, Any] = {
                "node": "IntLit",
                "layer": "core4",
                "type": "i64",
                "value": 0,
                "span": dict(kw.span),
                "tags": [],
            }
        else:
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
            if self.peek().kind == "IDENT" and self.peek().value == "table":
                stmts.extend(self.parse_table_decl_stmts())
            else:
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
        if self.peek().kind == "IDENT" and self.peek().value == "not":
            not_tok = self.advance()
            inner = self.parse_cmp_expr()
            invert = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", "<=": ">", ">": "<="}
            if inner["node"] == "CmpOp" and inner["op"] in invert:
                return {**inner, "op": invert[inner["op"]]}
            return {
                "node": "CmpOp",
                "layer": "core4",
                "op": "==",
                "left": inner,
                "right": {"node": "IntLit", "layer": "core4", "type": "i64", "value": 0, "span": dict(not_tok.span), "tags": []},
                "span": dict(not_tok.span),
                "tags": [],
            }
        if self.peek().kind == "LPAREN":
            saved = self.pos
            try:
                self.advance()
                inner_cond = self.parse_cond()
                if self.peek().kind == "RPAREN" and inner_cond["node"] == "BoolOp":
                    self.advance()
                    if self.peek().kind not in (
                        "EQEQ", "NEQ", "LT", "LTE", "GT", "GTE",
                        "PLUS", "MINUS", "STAR", "SLASH", "PERCENT",
                        "AMP", "PIPE", "CARET", "LSHIFT", "RSHIFT",
                    ):
                        return inner_cond
            except ParseError:
                pass
            self.pos = saved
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
        if left["node"] in ("BoolLit", "VarRef", "FieldLoad"):
            return left
        return {
            "node": "CmpOp",
            "layer": "core4",
            "op": "!=",
            "left": left,
            "right": {"node": "IntLit", "layer": "core4", "type": "i64", "value": 0, "span": dict(left["span"]), "tags": []},
            "span": dict(left["span"]),
            "tags": [],
        }

    def _parse_if_expr(self, kw: Token) -> dict[str, Any]:
        cond = self.parse_cond()
        self.skip_newlines()
        self.expect("LBRACE")
        self.skip_newlines()
        then_expr = self.parse_expr()
        self.skip_newlines()
        self.expect("RBRACE")
        self.expect_ident("else")
        self.skip_newlines()
        if self.peek().kind == "IDENT" and self.peek().value == "if":
            else_kw = self.advance()
            else_expr = self._parse_if_expr(else_kw)
        else:
            self.expect("LBRACE")
            self.skip_newlines()
            else_expr = self.parse_expr()
            self.skip_newlines()
            self.expect("RBRACE")
        return {
            "node": "IfExpr",
            "layer": "core4",
            "cond": cond,
            "then_expr": then_expr,
            "else_expr": else_expr,
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
        }

    def _parse_when_expr(self, kw: Token) -> dict[str, Any]:
        self.skip_newlines()
        self.expect("LBRACE")
        arms: list[tuple[dict[str, Any], dict[str, Any]]] = []
        else_expr: dict[str, Any] | None = None
        while True:
            self.skip_newlines()
            if self.peek().kind == "RBRACE":
                break
            if self.peek().kind == "IDENT" and self.peek().value == "else":
                self.advance()
                self.expect("FAT_ARROW")
                self.skip_newlines()
                else_expr = self.parse_expr()
                self.skip_newlines()
                if self.peek().kind == "COMMA":
                    self.advance()
                self.skip_newlines()
                break
            cond = self.parse_cond()
            self.expect("FAT_ARROW")
            self.skip_newlines()
            val = self.parse_expr()
            arms.append((cond, val))
            self.skip_newlines()
            if self.peek().kind == "COMMA":
                self.advance()
        self.expect("RBRACE")
        if else_expr is None:
            raise StrataError("'when' expression requires an 'else => <expr>' branch", span=kw.span, layer="core4")
        result = else_expr
        for cond, val in reversed(arms):
            result = {
                "node": "IfExpr",
                "layer": "core4",
                "cond": cond,
                "then_expr": val,
                "else_expr": result,
                "span": dict(kw.span),
                "tags": ["@no_alloc"],
            }
        return result

    def _negate_cond(self, cond: dict[str, Any], span: dict[str, Any]) -> dict[str, Any]:
        invert = {"==": "!=", "!=": "==", "<": ">=", ">=": "<", "<=": ">", ">": "<="}
        if cond["node"] == "CmpOp" and cond["op"] in invert:
            return {**cond, "op": invert[cond["op"]]}
        if cond["node"] == "BoolOp" and cond["op"] in ("and", "or"):
            return {
                **cond,
                "op": "or" if cond["op"] == "and" else "and",
                "left": self._negate_cond(cond["left"], span),
                "right": self._negate_cond(cond["right"], span),
            }
        return {
            "node": "CmpOp",
            "layer": "core4",
            "op": "==",
            "left": cond,
            "right": {"node": "IntLit", "layer": "core4", "type": "i64", "value": 0, "span": dict(span), "tags": []},
            "span": dict(span),
            "tags": ["@no_alloc"],
        }

    def parse_guard_stmt(self) -> dict[str, Any]:
        kw = self.expect("IDENT")
        cond = self.parse_cond()
        self.skip_newlines()
        self.expect_ident("else")
        fail_body = self.parse_block()
        neg_cond = self._negate_cond(cond, kw.span)
        return {
            "node": "IfStmt",
            "layer": "core4",
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
            "cond": neg_cond,
            "then_body": fail_body,
            "else_body": [],
        }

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

    def parse_enum_decl(self) -> dict[str, Any]:
        kw = self.expect_ident("enum")
        name_tok = self.expect("IDENT")
        self.skip_newlines()
        self.expect("LBRACE")
        self.skip_newlines()
        variants: list[str] = []
        while self.peek().kind != "RBRACE":
            variants.append(self.expect("IDENT").value)
            if self.peek().kind == "COMMA":
                self.advance()
            self.skip_newlines()
        self.expect("RBRACE")
        return {
            "node": "EnumDecl",
            "layer": "core4",
            "name": name_tok.value,
            "variants": variants,
            "span": dict(kw.span),
            "tags": [],
        }

    def parse_match_stmt(self) -> dict[str, Any]:
        kw = self.expect_ident("match")
        subject = self.parse_expr()
        self.expect("LBRACE")
        self.skip_newlines()
        if self.peek().kind == "IDENT" and self.peek().value in ("Ok", "Err", "Some", "None"):
            ok_var = ""
            ok_body: list[dict[str, Any]] = []
            err_var = ""
            err_body: list[dict[str, Any]] = []
            while self.peek().kind != "RBRACE":
                arm_tok = self.expect("IDENT")
                if arm_tok.value in ("Ok", "Some"):
                    self.expect("LPAREN")
                    ok_var = self.expect("IDENT").value
                    self.expect("RPAREN")
                    ok_body = self.parse_block()
                elif arm_tok.value == "Err":
                    self.expect("LPAREN")
                    err_var = self.expect("IDENT").value
                    self.expect("RPAREN")
                    err_body = self.parse_block()
                elif arm_tok.value == "None":
                    err_var = "__opt_none"
                    err_body = self.parse_block()
                else:
                    raise ParseError(
                        f"Expected 'Ok'/'Err' or 'Some'/'None' arm in match, got '{arm_tok.value}'",
                        span=Span.from_dict(arm_tok.span),
                        layer="core4",
                    )
                self.skip_newlines()
            self.expect("RBRACE")
            return {
                "node": "MatchResultStmt",
                "layer": "core4",
                "span": dict(kw.span),
                "tags": ["@no_alloc"],
                "subject": subject,
                "ok_var": ok_var,
                "ok_body": ok_body,
                "err_var": err_var,
                "err_body": err_body,
            }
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

    def parse_for_stmt(self) -> dict[str, Any]:
        kw = self.expect_ident("for")
        var_tok = self.expect("IDENT")
        self.expect_ident("in")
        start_expr = self.parse_expr()
        self.expect("DOTDOT")
        end_expr = self.parse_expr()
        body = self.parse_block()
        return {
            "node": "ForStmt",
            "layer": "core4",
            "var": var_tok.value,
            "start": start_expr,
            "end": end_expr,
            "body": body,
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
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
            explicit_type = self._parse_type_name()
        op_tok = self.peek()
        if explicit_type is None and op_tok.kind in ("PLUSEQ", "MINUSEQ", "STAREQ"):
            self.advance()
            rhs = self.parse_expr()
            op_char = {"PLUSEQ": "+", "MINUSEQ": "-", "STAREQ": "*"}[op_tok.kind]
            value: dict[str, Any] = {
                "node": "BinOp",
                "layer": "core4",
                "op": op_char,
                "left": {
                    "node": "VarRef",
                    "layer": "core4",
                    "name": name_tok.value,
                    "span": dict(name_tok.span),
                    "tags": [],
                },
                "right": rhs,
                "span": dict(op_tok.span),
                "tags": [],
            }
        else:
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

    def parse_os_path_op(self, *, as_stmt: bool = False) -> dict[str, Any]:
        os_tok = self.expect_ident("os")
        self.expect("DOT")
        op = self.expect("IDENT").value
        self.expect("LPAREN")
        path1 = self.expect("STRING").value
        path2: str | None = None
        if op == "rename":
            self.expect("COMMA")
            path2 = self.expect("STRING").value
        self.expect("RPAREN")
        node: dict[str, Any] = {
            "node": "OsPathStmt" if as_stmt else "OsPathExpr",
            "layer": "core4",
            "op": op,
            "path": path1,
            "span": dict(os_tok.span),
            "tags": ["@readonly"],
        }
        if path2 is not None:
            node["path2"] = path2
        return node

    def parse_file_write_stmt(self) -> dict[str, Any]:
        kw = self.expect_ident("file_write")
        self.expect("LPAREN")
        fd_expr = self.parse_expr()
        self.expect("COMMA")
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
            "node": "FileWriteStmt",
            "layer": "core4",
            "fd": fd_expr,
            "value": val,
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
        }

    def parse_file_close_stmt(self) -> dict[str, Any]:
        kw = self.expect_ident("file_close")
        self.expect("LPAREN")
        fd_expr = self.parse_expr()
        self.expect("RPAREN")
        return {
            "node": "FileCloseStmt",
            "layer": "core4",
            "fd": fd_expr,
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
        }

    def _scan_interp_exprs(self, raw_txt: str) -> dict[str, dict[str, Any]]:
        import re as _re
        from strata.frontend.lexer import tokenize as _tok

        exprs: dict[str, dict[str, Any]] = {}
        n = len(raw_txt)
        i = 0
        while i < n:
            if raw_txt[i] != "{":
                i += 1
                continue
            j = i + 1
            depth = 1
            in_q = ""
            has_colon_top = False
            has_quote = False
            while j < n and depth > 0:
                ch = raw_txt[j]
                if in_q:
                    if ch == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if ch == in_q:
                        in_q = ""
                else:
                    if ch in ('"', "'"):
                        has_quote = True
                        in_q = ch
                    elif ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    elif ch == ":" and depth == 1:
                        has_colon_top = True
                j += 1
            if depth != 0:
                i += 1
                continue
            stripped = raw_txt[i + 1 : j].strip()
            if stripped and not has_quote and not has_colon_top and not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", stripped):
                try:
                    sub = _Parser(_tok(stripped, self.filename), self.filename)
                    ast_node = sub.parse_expr()
                    if sub.peek().kind == "EOF":
                        exprs[stripped] = ast_node
                        i = j + 1
                        continue
                except Exception:
                    pass
            i += 1
        return exprs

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
        stmt: dict[str, Any] = {
            "node": "PrintStmt",
            "layer": "core4",
            "span": dict(kw.span),
            "tags": ["@no_alloc"],
            "value": val,
        }
        if val["node"] == "StrLit" and "{" in val["value"]:
            interp_exprs = self._scan_interp_exprs(val["value"])
            if interp_exprs:
                stmt["interp_exprs"] = interp_exprs
        return stmt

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
        return self.parse_bitor()

    def parse_bitor(self) -> dict[str, Any]:
        left = self.parse_bitxor()
        while self.peek().kind == "PIPE":
            op_tok = self.advance()
            right = self.parse_bitxor()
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

    def parse_bitxor(self) -> dict[str, Any]:
        left = self.parse_bitand()
        while self.peek().kind == "CARET":
            op_tok = self.advance()
            right = self.parse_bitand()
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

    def parse_bitand(self) -> dict[str, Any]:
        left = self.parse_shift()
        while self.peek().kind == "AMP":
            op_tok = self.advance()
            right = self.parse_shift()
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

    def parse_shift(self) -> dict[str, Any]:
        left = self.parse_additive()
        while self.peek().kind in ("SHL", "SHR"):
            op_tok = self.advance()
            right = self.parse_additive()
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
        while self.peek().kind in ("STAR", "SLASH", "PERCENT"):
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
                    "value": -int(int_tok.value, 0),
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
                "value": int(int_tok.value, 0),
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
        if tok.kind == "STRING":
            str_tok = self.advance()
            return {
                "node": "StrLit",
                "layer": "core4",
                "type": "[]u8",
                "value": str_tok.value,
                "span": dict(str_tok.span),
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
            if tok.value == "os" and self.peek(1).kind == "DOT" and self.peek(2).value in ("mkdir", "rmdir", "remove", "rename", "exists"):
                return self.parse_os_path_op(as_stmt=False)
            if tok.value == "os" and self.peek(1).kind == "DOT" and self.peek(2).value == "argc" and self.peek(3).kind == "LPAREN":
                os_tok = self.advance()
                self.advance()  # .
                self.advance()  # argc
                self.advance()  # (
                self.expect("RPAREN")
                return {"node": "OsArgcExpr", "layer": "core4", "span": dict(os_tok.span), "tags": ["@no_alloc"]}
            if tok.value == "os" and self.peek(1).kind == "DOT" and self.peek(2).value == "argv" and self.peek(3).kind == "LPAREN":
                os_tok = self.advance()
                self.advance()  # .
                self.advance()  # argv
                self.advance()  # (
                idx_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "OsArgvExpr", "layer": "core4", "index": idx_e, "span": dict(os_tok.span), "tags": ["@no_alloc"]}
            ident_tok = self.advance()
            if ident_tok.value == "if":
                return self._parse_if_expr(ident_tok)
            if ident_tok.value == "when":
                return self._parse_when_expr(ident_tok)
            if ident_tok.value == "__sys_argv_ptr" and self.peek().kind == "LPAREN":
                self.advance()
                self.expect("RPAREN")
                return {"node": "SysArgvPtrExpr", "layer": "core4", "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_time" and self.peek().kind == "LPAREN":
                self.advance()
                self.expect("RPAREN")
                return {"node": "SysTimeExpr", "layer": "core4", "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_monotonic_ns" and self.peek().kind == "LPAREN":
                self.advance()
                self.expect("RPAREN")
                return {"node": "SysMonotonicNsExpr", "layer": "core4", "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_sleep_ms" and self.peek().kind == "LPAREN":
                self.advance()
                ms_expr = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "SysSleepMsExpr", "layer": "core4", "ms": ms_expr, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_ui_present" and self.peek().kind == "LPAREN":
                self.advance()
                fb_expr = self.parse_expr()
                self.expect("COMMA")
                w_expr = self.parse_expr()
                self.expect("COMMA")
                h_expr = self.parse_expr()
                self.expect("RPAREN")
                return {
                    "node": "SysUiPresentExpr",
                    "layer": "core4",
                    "fb_ptr": fb_expr,
                    "width": w_expr,
                    "height": h_expr,
                    "span": dict(ident_tok.span),
                    "tags": ["@no_alloc"],
                }
            if ident_tok.value == "__atomic_add" and self.peek().kind == "LPAREN":
                self.advance()
                ptr_e = self.parse_expr()
                self.expect("COMMA")
                delta_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "AtomicAddExpr", "layer": "core4", "ptr": ptr_e, "delta": delta_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__atomic_cas" and self.peek().kind == "LPAREN":
                self.advance()
                ptr_e = self.parse_expr()
                self.expect("COMMA")
                exp_e = self.parse_expr()
                self.expect("COMMA")
                des_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "AtomicCasExpr", "layer": "core4", "ptr": ptr_e, "expected": exp_e, "desired": des_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__atomic_load" and self.peek().kind == "LPAREN":
                self.advance()
                ptr_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "AtomicLoadExpr", "layer": "core4", "ptr": ptr_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__atomic_store" and self.peek().kind == "LPAREN":
                self.advance()
                ptr_e = self.parse_expr()
                self.expect("COMMA")
                val_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "AtomicStoreExpr", "layer": "core4", "ptr": ptr_e, "value": val_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__atomic_fence" and self.peek().kind == "LPAREN":
                self.advance()
                self.expect("RPAREN")
                return {"node": "AtomicFenceExpr", "layer": "core4", "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "thread_spawn" and self.peek().kind == "LPAREN":
                self.advance()
                fn_tok = self.expect("IDENT")
                self.expect("COMMA")
                arg_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "ThreadSpawnExpr", "layer": "core4", "callee": fn_tok.value, "arg": arg_e, "span": dict(ident_tok.span), "tags": []}
            if ident_tok.value == "thread_join" and self.peek().kind == "LPAREN":
                self.advance()
                h_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "ThreadJoinExpr", "layer": "core4", "handle": h_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_subprocess_run" and self.peek().kind == "LPAREN":
                self.advance()
                cmd_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "SysSubprocessExpr", "layer": "core4", "cmd_ptr": cmd_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_shm_alloc" and self.peek().kind == "LPAREN":
                self.advance()
                sz_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "SysShmAllocExpr", "layer": "core4", "size": sz_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_shm_free" and self.peek().kind == "LPAREN":
                self.advance()
                ptr_e = self.parse_expr()
                self.expect("COMMA")
                sz_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "SysShmFreeExpr", "layer": "core4", "ptr": ptr_e, "size": sz_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_wx_exec" and self.peek().kind == "LPAREN":
                self.advance()
                ptr_e = self.parse_expr()
                self.expect("COMMA")
                sz_e = self.parse_expr()
                self.expect("COMMA")
                arg_e = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "SysWxExecExpr", "layer": "core4", "ptr": ptr_e, "size": sz_e, "arg": arg_e, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_tcp_listen" and self.peek().kind == "LPAREN":
                self.advance()
                port_expr = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "SysTcpListenExpr", "layer": "core4", "port": port_expr, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "__sys_accept" and self.peek().kind == "LPAREN":
                self.advance()
                fd_expr = self.parse_expr()
                self.expect("RPAREN")
                return {"node": "SysAcceptExpr", "layer": "core4", "fd": fd_expr, "span": dict(ident_tok.span), "tags": ["@no_alloc"]}
            if ident_tok.value == "file_open" and self.peek().kind == "LPAREN":
                self.advance()
                path_str: str | None = None
                path_expr: dict[str, Any] | None = None
                if self.peek().kind == "STRING":
                    path_str = self.advance().value
                else:
                    path_expr = self.parse_expr()
                self.expect("COMMA")
                if self.peek().kind == "STRING":
                    m_tok = self.advance()
                    mode_map = {"r": 0, "w": 1, "a": 2, "wx": 3}
                    if m_tok.value not in mode_map:
                        raise ParseError(
                            f"Unknown file_open mode '{m_tok.value}' (expected 'r', 'w', 'a', or 'wx')",
                            span=Span.from_dict(m_tok.span),
                            layer="core4",
                        )
                    mode_val = mode_map[m_tok.value]
                else:
                    mode_val = int(self.expect("INT").value, 0)
                self.expect("RPAREN")
                open_node: dict[str, Any] = {
                    "node": "FileOpenExpr",
                    "layer": "core4",
                    "mode": mode_val,
                    "span": dict(ident_tok.span),
                    "tags": ["@readonly"],
                }
                if path_str is not None:
                    open_node["path"] = path_str
                else:
                    open_node["path_expr"] = path_expr
                return open_node
            if ident_tok.value == "file_read" and self.peek().kind == "LPAREN":
                self.advance()
                fd_e = self.parse_expr()
                self.expect("COMMA")
                buf_tok = self.expect("IDENT")
                self.expect("COMMA")
                len_e = self.parse_expr()
                self.expect("RPAREN")
                return {
                    "node": "FileReadBufExpr",
                    "layer": "core4",
                    "fd": fd_e,
                    "buf": buf_tok.value,
                    "length": len_e,
                    "span": dict(ident_tok.span),
                    "tags": ["@no_alloc"],
                }
            if ident_tok.value == "file_write_buf" and self.peek().kind == "LPAREN":
                self.advance()
                fd_e = self.parse_expr()
                self.expect("COMMA")
                buf_tok = self.expect("IDENT")
                self.expect("COMMA")
                len_e = self.parse_expr()
                self.expect("RPAREN")
                return {
                    "node": "FileWriteBufExpr",
                    "layer": "core4",
                    "fd": fd_e,
                    "buf": buf_tok.value,
                    "length": len_e,
                    "span": dict(ident_tok.span),
                    "tags": ["@no_alloc"],
                }
            if ident_tok.value == "file_read_to" and self.peek().kind == "LPAREN":
                self.advance()
                in_fd = self.parse_expr()
                self.expect("COMMA")
                out_fd = self.parse_expr()
                self.expect("RPAREN")
                return {
                    "node": "FileReadToExpr",
                    "layer": "core4",
                    "in_fd": in_fd,
                    "out_fd": out_fd,
                    "span": dict(ident_tok.span),
                    "tags": ["@no_alloc"],
                }
            if self.peek().kind == "LPAREN":
                if ident_tok.value in ("Ok", "Some"):
                    self.advance()
                    inner = self.parse_expr()
                    self.expect("RPAREN")
                    return {
                        "node": "ResultOkExpr",
                        "layer": "core4",
                        "value": inner,
                        "span": dict(ident_tok.span),
                        "tags": [],
                    }
                if ident_tok.value == "Err":
                    self.advance()
                    inner = self.parse_expr()
                    self.expect("RPAREN")
                    return {
                        "node": "ResultErrExpr",
                        "layer": "core4",
                        "error": inner,
                        "span": dict(ident_tok.span),
                        "tags": [],
                    }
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
                call_node: dict[str, Any] = {
                    "node": "CallExpr",
                    "layer": "core4",
                    "callee": ident_tok.value,
                    "args": args,
                    "span": dict(ident_tok.span),
                    "tags": [],
                }
                if self.peek().kind == "QUESTION":
                    q_tok = self.advance()
                    return {
                        "node": "TryExpr",
                        "layer": "core4",
                        "expr": call_node,
                        "span": dict(q_tok.span),
                        "tags": [],
                    }
                return call_node
            if self.peek().kind == "DOT":
                self.advance()
                member_tok = self.expect("IDENT")
                if member_tok.value == "count" and self.peek().kind == "LPAREN" and self.peek(1).kind != "RPAREN":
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
                    node_tc: dict[str, Any] = {
                        "node": "TableCount",
                        "layer": "core4",
                        "table": ident_tok.value,
                        "left_field": left_col,
                        "op": op_tok.value,
                        "span": dict(ident_tok.span),
                        "tags": ["@readonly", "@noalias", "@bounds_ok"],
                    }
                    if self.peek().kind == "MINUS" and self.peek(1).kind == "INT":
                        self.advance()
                        node_tc["right_const"] = -int(self.advance().value, 0)
                    elif self.peek().kind == "INT":
                        node_tc["right_const"] = int(self.advance().value, 0)
                    else:
                        node_tc["right_field"] = self.expect("IDENT").value
                    self.expect("RPAREN")
                    return node_tc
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
                if member_tok.value in ("min", "max") and self.peek().kind == "LPAREN":
                    self.advance()
                    col = self.expect("IDENT").value
                    self.expect("RPAREN")
                    return {
                        "node": "TableMin" if member_tok.value == "min" else "TableMax",
                        "layer": "core4",
                        "table": ident_tok.value,
                        "field": col,
                        "span": dict(ident_tok.span),
                        "tags": ["@readonly", "@noalias", "@bounds_ok"],
                    }
                if member_tok.value == "filter" and self.peek().kind == "LPAREN":
                    self.advance()
                    left_col = self.expect("IDENT").value
                    op_tok = self.peek()
                    if op_tok.kind not in ("GT", "LT", "EQEQ"):
                        raise ParseError(
                            f"table.filter() supports '>', '<', '==', got {op_tok.kind}",
                            span=Span.from_dict(op_tok.span),
                            layer="core4",
                        )
                    self.advance()
                    right_col = self.expect("IDENT").value
                    self.expect("RPAREN")
                    self.expect("DOT")
                    self.expect_ident("sum")
                    self.expect("LPAREN")
                    sum_col = self.expect("IDENT").value
                    self.expect("RPAREN")
                    return {
                        "node": "TableFilterSum",
                        "layer": "core4",
                        "table": ident_tok.value,
                        "left_field": left_col,
                        "op": op_tok.value,
                        "right_field": right_col,
                        "sum_field": sum_col,
                        "span": dict(ident_tok.span),
                        "tags": ["@readonly", "@noalias", "@bounds_ok"],
                    }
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
                    call_node = {
                        "node": "CallExpr",
                        "layer": "core4",
                        "module": ident_tok.value,
                        "callee": member_tok.value,
                        "args": args,
                        "span": dict(ident_tok.span),
                        "tags": [],
                    }
                    if self.peek().kind == "QUESTION":
                        q_tok = self.advance()
                        return {
                            "node": "TryExpr",
                            "layer": "core4",
                            "expr": call_node,
                            "span": dict(q_tok.span),
                            "tags": [],
                        }
                    return call_node
                if member_tok.value == "len" and self.peek().kind != "LBRACKET":
                    return {
                        "node": "SliceLen",
                        "layer": "core4",
                        "var": ident_tok.value,
                        "span": dict(ident_tok.span),
                        "tags": [],
                    }
                if self.peek().kind != "LBRACKET":
                    return {
                        "node": "VarRef",
                        "layer": "core4",
                        "name": f"{ident_tok.value}__{member_tok.value}",
                        "span": dict(ident_tok.span),
                        "tags": [],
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
            if self.peek().kind == "LBRACKET":
                self.advance()
                idx_expr = self.parse_expr()
                if self.peek().kind == "DOTDOT":
                    self.advance()
                    end_expr = self.parse_expr()
                    self.expect("RBRACKET")
                    return {
                        "node": "SliceSub",
                        "layer": "core4",
                        "var": ident_tok.value,
                        "start": idx_expr,
                        "end": end_expr,
                        "span": dict(ident_tok.span),
                        "tags": [],
                    }
                self.expect("RBRACKET")
                return {
                    "node": "SliceIndex",
                    "layer": "core4",
                    "var": ident_tok.value,
                    "index": idx_expr,
                    "span": dict(ident_tok.span),
                    "tags": [],
                }
            if ident_tok.value == "None":
                return {
                    "node": "ResultErrExpr",
                    "layer": "core4",
                    "error": {
                        "node": "IntLit",
                        "layer": "core4",
                        "type": "i64",
                        "value": 0,
                        "span": dict(ident_tok.span),
                        "tags": [],
                    },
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
