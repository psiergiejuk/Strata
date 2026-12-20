"""Static zero-FFI module resolver for STRATA `.core` imports."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from strata.frontend.parser import parse
from strata.ir.span import ModuleError, Span

# Built-in search root for `std.*` modules (repo root containing `std/`)
_REPO_ROOT = Path(__file__).resolve().parents[3]


def _resolve_module_file(parts: list[str], base_dir: Path | None, span: dict[str, Any]) -> Path:
    rel = Path(*parts[:-1]) / f"{parts[-1]}.core" if len(parts) > 1 else Path(f"{parts[0]}.core")
    candidates: list[Path] = []
    if base_dir is not None:
        candidates.append(base_dir / rel)
    candidates.append(_REPO_ROOT / rel)

    for cand in candidates:
        if cand.is_file():
            return cand.resolve()

    mod_name = ".".join(parts)
    raise ModuleError(
        f"Cannot find module '{mod_name}' (searched: {', '.join(str(c) for c in candidates)})",
        span=Span.from_dict(span),
        layer="core4",
    )


def _rewrite_calls(
    node: Any,
    *,
    local_prefix: str | None,
    local_fns: set[str],
    local_arenas: set[str],
    imported_aliases: dict[str, str],
) -> None:
    if isinstance(node, list):
        for item in node:
            _rewrite_calls(
                item,
                local_prefix=local_prefix,
                local_fns=local_fns,
                local_arenas=local_arenas,
                imported_aliases=imported_aliases,
            )
        return
    if not isinstance(node, dict):
        return

    if local_prefix is not None and local_arenas:
        for key in ("table", "buf", "var"):
            if key in node and isinstance(node[key], str) and node[key] in local_arenas:
                node[key] = f"{local_prefix}__{node[key]}"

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
            node["callee"] = f"{imported_aliases[mod]}__{node['callee']}"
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
            )


def resolve_imports(program: dict[str, Any], *, base_dir: Path | None = None) -> dict[str, Any]:
    """Recursively load imported `.core` modules and merge their functions and arenas into `program`."""
    if not program.get("imports"):
        return program

    out = copy.deepcopy(program)
    merged_functions: list[dict[str, Any]] = []
    merged_arenas: list[dict[str, Any]] = []
    loaded_cache: dict[Path, str] = {}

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
            sub_file = _resolve_module_file(imp["path"], mod_path.parent, imp["span"])
            sub_prefix = loaded_cache.get(sub_file, "_".join(imp["path"]))
            _load_module(sub_file, sub_prefix, [*stack, mod_path], imp["span"])
            sub_aliases[imp["alias"]] = loaded_cache[sub_file]

        local_arenas: set[str] = set()
        for stmt in mod_ir.get("body", []):
            if stmt.get("node") in ("TableDecl", "BufDecl"):
                local_arenas.add(stmt["name"])
                arena_copy = copy.deepcopy(stmt)
                arena_copy["name"] = f"{prefix}__{stmt['name']}"
                merged_arenas.append(arena_copy)

        mod_fns = mod_ir.get("functions", [])
        local_fn_names = {fn["name"] for fn in mod_fns}
        for fn in mod_fns:
            fn_copy = copy.deepcopy(fn)
            _rewrite_calls(
                fn_copy,
                local_prefix=prefix,
                local_fns=local_fn_names,
                local_arenas=local_arenas,
                imported_aliases=sub_aliases,
            )
            fn_copy["name"] = f"{prefix}__{fn['name']}"
            merged_functions.append(fn_copy)

    top_aliases: dict[str, str] = {}
    for imp in out.pop("imports", []):
        mod_file = _resolve_module_file(imp["path"], base_dir, imp["span"])
        prefix = loaded_cache.get(mod_file, "_".join(imp["path"]))
        _load_module(mod_file, prefix, [], imp["span"])
        top_aliases[imp["alias"]] = loaded_cache[mod_file]

    # Rewrite qualified calls inside main program & its local functions
    _rewrite_calls(
        out,
        local_prefix=None,
        local_fns=set(),
        local_arenas=set(),
        imported_aliases=top_aliases,
    )

    existing_fns = out.get("functions", [])
    out["functions"] = merged_functions + existing_fns
    if merged_arenas:
        out["body"] = merged_arenas + out.get("body", [])
    return out
