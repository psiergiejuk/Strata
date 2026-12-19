"""STRATA doc-comment extractor (`//!`, `///`), Markdown generator, and doctest injector."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DocItem:
    symbol: str
    signature: str
    contracts: list[str] = field(default_factory=list)
    doc_lines: list[str] = field(default_factory=list)
    doctests: list[str] = field(default_factory=list)


def extract_docs(source: str) -> tuple[list[str], list[DocItem]]:
    """Extract module-level `//!` docs and item-level `///` docs + `strata` doctest blocks."""
    module_docs: list[str] = []
    items: list[DocItem] = []
    pending_docs: list[str] = []
    pending_contracts: list[str] = []

    for raw_line in source.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("//!"):
            module_docs.append(stripped[3:].strip())
            continue
        if stripped.startswith("///"):
            pending_docs.append(stripped[3:].lstrip(" "))
            continue
        if stripped.startswith("@") and pending_docs:
            pending_contracts.append(stripped)
            continue
        if pending_docs and (
            stripped.startswith("fn ")
            or stripped.startswith("struct ")
            or stripped.startswith("table ")
            or stripped.startswith("const ")
        ):
            sig = stripped.split("{", 1)[0].strip()
            parts = sig.split()
            sym = parts[1].split("(", 1)[0].split("[", 1)[0] if len(parts) > 1 else sig
            doctests: list[str] = []
            in_code = False
            buf: list[str] = []
            for dl in pending_docs:
                if dl.startswith("```strata"):
                    in_code = True
                    buf = []
                elif dl.startswith("```") and in_code:
                    in_code = False
                    if buf:
                        doctests.append("\n".join(buf))
                elif in_code:
                    buf.append(dl)
            items.append(
                DocItem(
                    symbol=sym,
                    signature=sig,
                    contracts=list(pending_contracts),
                    doc_lines=list(pending_docs),
                    doctests=doctests,
                )
            )
            pending_docs.clear()
            pending_contracts.clear()
            continue
        if stripped and not stripped.startswith("#"):
            pending_docs.clear()
            pending_contracts.clear()

    return module_docs, items


def render_markdown(source: str, filename: str) -> str:
    """Render STRATA doc-comments as clean Markdown documentation."""
    mod_docs, items = extract_docs(source)
    out: list[str] = [f"# `{filename}`", ""]
    if mod_docs:
        out.extend(mod_docs)
        out.append("")
    for it in items:
        out.append(f"## `{it.symbol}`")
        out.append("")
        out.append("```strata")
        for c in it.contracts:
            out.append(c)
        out.append(it.signature)
        out.append("```")
        out.append("")
        out.extend(it.doc_lines)
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def inject_doctests(source: str) -> str:
    """Append hidden `test "doc:<symbol>"` blocks extracted from `/// ```strata` doc-comments."""
    _, items = extract_docs(source)
    extra: list[str] = []
    for it in items:
        for idx, code in enumerate(it.doctests):
            label = f"doc:{it.symbol}" if idx == 0 else f"doc:{it.symbol}_{idx + 1}"
            indented = "\n".join(f"    {line}" for line in code.splitlines())
            extra.append(f'\ntest "{label}" {{\n{indented}\n}}\n')
    if not extra:
        return source
    return source.rstrip() + "\n" + "".join(extra)
