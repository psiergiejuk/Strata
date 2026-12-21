"""Static zero-FFI module resolver for STRATA `.core` imports."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from strata.frontend.parser import parse
from strata.ir.span import ModuleError, Span

# Built-in search roots for `std.*` modules (repo checkout + installed package fallback)
_REPO_ROOT = Path(__file__).resolve().parents[3]
_PKG_ROOT = Path(__file__).resolve().parents[1]


def _resolve_module_file(
    parts: list[str],
    base_dir: Path | None,
    span: dict[str, Any],
    dep_dirs: dict[str, Path] | None = None,
) -> Path:
    candidates: list[Path] = []
    dep_root: Path | None = None
    if dep_dirs and parts[0] in dep_dirs:
        dep_root = dep_dirs[parts[0]].resolve()
        if len(parts) == 1:
            candidates.extend(
                [
                    dep_root / "lib.core",
                    dep_root / f"{parts[0]}.core",
                    dep_root / "main.core",
                ]
            )
        else:
            sub_rel = Path(*parts[1:-1]) / f"{parts[-1]}.core" if len(parts) > 2 else Path(f"{parts[1]}.core")
            candidates.append(dep_root / sub_rel)

    rel = Path(*parts[:-1]) / f"{parts[-1]}.core" if len(parts) > 1 else Path(f"{parts[0]}.core")
    if base_dir is not None:
        candidates.append(base_dir / rel)
    candidates.append(_REPO_ROOT / rel)
    candidates.append(_PKG_ROOT / rel)

    for cand in candidates:
        if cand.is_file():
            resolved = cand.resolve()
            if dep_root is not None and cand.is_relative_to(dep_root) and (
                cand.is_symlink() or not resolved.is_relative_to(dep_root)
            ):
                raise ModuleError(
                    f"Module '{'.'.join(parts)}' may not be a symlink inside dependency directory '{dep_root}'",
                    span=Span.from_dict(span),
                    layer="core4",
                )
            return resolved

    mod_name = ".".join(parts)
    raise ModuleError(
        f"Cannot find module '{mod_name}' (searched: {', '.join(str(c) for c in candidates)})",
        span=Span.from_dict(span),
        layer="core4",
    )


def _collect_local_bindings(stmts: list[dict[str, Any]], out: set[str]) -> None:
    for st in stmts:
        nd = st.get("node")
        if nd == "AssignStmt" and isinstance(st.get("name"), str):
            out.add(st["name"])
        elif nd == "ForStmt":
            if isinstance(st.get("var"), str):
                out.add(st["var"])
            _collect_local_bindings(st.get("body", []), out)
        elif nd == "LoopStmt":
            _collect_local_bindings(st.get("body", []), out)
        elif nd == "IfStmt":
            _collect_local_bindings(st.get("then_body", []), out)
            _collect_local_bindings(st.get("else_body", []), out)
        elif nd == "MatchResultStmt":
            if isinstance(st.get("ok_var"), str):
                out.add(st["ok_var"])
            if isinstance(st.get("err_var"), str):
                out.add(st["err_var"])
            _collect_local_bindings(st.get("ok_body", []), out)
            _collect_local_bindings(st.get("err_body", []), out)


def _rewrite_calls(
    node: Any,
    *,
    local_prefix: str | None,
    local_fns: set[str],
    local_arenas: set[str],
    imported_aliases: dict[str, str],
    mod_exports: dict[str, set[str] | None],
    bound_locals: set[str] | None = None,
) -> None:
    if isinstance(node, list):
        for item in node:
            _rewrite_calls(
                item,
                local_prefix=local_prefix,
                local_fns=local_fns,
                local_arenas=local_arenas,
                imported_aliases=imported_aliases,
                mod_exports=mod_exports,
                bound_locals=bound_locals,
            )
        return
    if not isinstance(node, dict):
        return

    # Track function-local variable bindings so local vars shadowing a module arena aren't rewritten
    if node.get("node") == "FnDef":
        fn_locals: set[str] = {p["name"] for p in node.get("params", [])}
        _collect_local_bindings(node.get("body", []), fn_locals)
        bound_locals = fn_locals

    if local_prefix is not None and local_arenas:
        for key in ("table", "buf"):
            if key in node and isinstance(node[key], str) and node[key] in local_arenas:
                node[key] = f"{local_prefix}__{node[key]}"
        if (
            "var" in node
            and isinstance(node["var"], str)
            and node["var"] in local_arenas
            and (bound_locals is None or node["var"] not in bound_locals)
        ):
            node["var"] = f"{local_prefix}__{node['var']}"

    if node.get("node") == "MockScope":
        for b in node.get("bindings", []):
            for key in ("orig", "mock"):
                val_name = b[key]
                if "." in val_name:
                    mod_alias, fn_name = val_name.split(".", 1)
                    if mod_alias not in imported_aliases:
                        raise ModuleError(
                            f"Unknown imported module '{mod_alias}' in mock binding",
                            span=Span.from_dict(node["span"]),
                            layer="core4",
                        )
                    b[key] = f"{imported_aliases[mod_alias]}__{fn_name}"
                elif local_prefix is not None and val_name in local_fns:
                    b[key] = f"{local_prefix}__{val_name}"

    if node.get("node") == "CallExpr":
        mod = node.pop("module", None)
        if mod is not None:
            if mod not in imported_aliases:
                raise ModuleError(
                    f"Unknown imported module '{mod}'",
                    span=Span.from_dict(node["span"]),
                    layer="core4",
                )
            target_prefix = imported_aliases[mod]
            pub_set = mod_exports.get(target_prefix)
            if pub_set is not None and node["callee"] not in pub_set:
                raise ModuleError(
                    f"Function '{node['callee']}' in module '{mod}' is private (mark it 'pub fn' to export)",
                    span=Span.from_dict(node["span"]),
                    layer="core4",
                )
            node["callee"] = f"{target_prefix}__{node['callee']}"
        elif local_prefix is not None and node["callee"] in local_fns:
            node["callee"] = f"{local_prefix}__{node['callee']}"

    for val in node.values():
        if isinstance(val, (dict, list)):
            _rewrite_calls(
                val,
                local_prefix=local_prefix,
                local_fns=local_fns,
                local_arenas=local_arenas,
                imported_aliases=imported_aliases,
                mod_exports=mod_exports,
                bound_locals=bound_locals,
            )


def resolve_imports(
    program: dict[str, Any],
    *,
    base_dir: Path | None = None,
    dep_dirs: dict[str, Path] | None = None,
) -> dict[str, Any]:
    """Recursively load imported `.core` modules and merge their functions, arenas, structs, enums, and consts."""
    if not program.get("imports"):
        return program

    out = copy.deepcopy(program)
    merged_functions: list[dict[str, Any]] = []
    merged_decls: list[dict[str, Any]] = []
    loaded_cache: dict[Path, str] = {}
    used_prefixes: set[str] = set()
    # Maps module prefix -> set of exported pub fn names (or None if module has no pub fn -> all exported)
    mod_exports: dict[str, set[str] | None] = {}

    def _alloc_prefix(parts: list[str], mod_path: Path) -> str:
        if mod_path in loaded_cache:
            return loaded_cache[mod_path]
        # Use `__` separator so `a_b.core` ("a_b") and `a/b.core` ("a__b") never collide!
        base = "__".join(parts)
        cand = base
        idx = 2
        while cand in used_prefixes:
            cand = f"{base}__{idx}"
            idx += 1
        used_prefixes.add(cand)
        return cand

    def _load_module(mod_path: Path, prefix: str, stack: list[Path], span: dict[str, Any]) -> None:
        if mod_path in stack:
            chain = " -> ".join(p.name for p in [*stack, mod_path])
            raise ModuleError(
                f"Circular import detected: {chain}",
                span=Span.from_dict(span),
                layer="core4",
            )
        if mod_path in loaded_cache:
            return
        loaded_cache[mod_path] = prefix
        src = mod_path.read_text(encoding="utf-8")
        mod_ir = parse(src, filename=mod_path.name)

        sub_aliases: dict[str, str] = {}
        for imp in mod_ir.get("imports", []):
            sub_file = _resolve_module_file(imp["path"], mod_path.parent, imp["span"], dep_dirs=dep_dirs)
            sub_prefix = _alloc_prefix(imp["path"], sub_file)
            _load_module(sub_file, sub_prefix, [*stack, mod_path], imp["span"])
            sub_aliases[imp["alias"]] = loaded_cache[sub_file]

        local_arenas: set[str] = set()
        for stmt in mod_ir.get("body", []):
            nd = stmt.get("node")
            if nd in ("TableDecl", "BufDecl"):
                local_arenas.add(stmt["name"])
                arena_copy = copy.deepcopy(stmt)
                arena_copy["name"] = f"{prefix}__{stmt['name']}"
                merged_decls.append(arena_copy)
            elif nd in ("ConstDecl", "StructDecl", "EnumDecl"):
                merged_decls.append(copy.deepcopy(stmt))
            elif nd == "FieldStore" and stmt.get("is_static_init") and stmt.get("table") in local_arenas:
                store_copy = copy.deepcopy(stmt)
                store_copy["table"] = f"{prefix}__{stmt['table']}"
                merged_decls.append(store_copy)

        mod_fns = mod_ir.get("functions", [])
        pub_names = {fn["name"] for fn in mod_fns if fn.get("is_pub")}
        mod_exports[prefix] = pub_names if pub_names else None

        local_fn_names = {fn["name"] for fn in mod_fns}
        for fn in mod_fns:
            fn_copy = copy.deepcopy(fn)
            _rewrite_calls(
                fn_copy,
                local_prefix=prefix,
                local_fns=local_fn_names,
                local_arenas=local_arenas,
                imported_aliases=sub_aliases,
                mod_exports=mod_exports,
            )
            fn_copy["name"] = f"{prefix}__{fn['name']}"
            merged_functions.append(fn_copy)

    top_aliases: dict[str, str] = {}
    for imp in out.pop("imports", []):
        mod_file = _resolve_module_file(imp["path"], base_dir, imp["span"], dep_dirs=dep_dirs)
        prefix = _alloc_prefix(imp["path"], mod_file)
        _load_module(mod_file, prefix, [], imp["span"])
        top_aliases[imp["alias"]] = loaded_cache[mod_file]

    # Rewrite qualified calls inside main program & its local functions
    _rewrite_calls(
        out,
        local_prefix=None,
        local_fns=set(),
        local_arenas=set(),
        imported_aliases=top_aliases,
        mod_exports=mod_exports,
    )

    existing_fns = out.get("functions", [])
    out["functions"] = merged_functions + existing_fns
    if merged_decls:
        out["body"] = merged_decls + out.get("body", [])
    return out
