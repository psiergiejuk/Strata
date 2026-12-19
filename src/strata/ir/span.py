from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Span:
    file: str
    line: int
    col: int

    def to_dict(self) -> dict[str, Any]:
        return {"file": self.file, "line": self.line, "col": self.col}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Span:
        return cls(file=str(data["file"]), line=int(data["line"]), col=int(data["col"]))

    def format_short(self) -> str:
        return f"{self.file}:{self.line}:{self.col}"


class StrataError(Exception):
    def __init__(self, message: str, *, span: Span | None = None, layer: str | None = None) -> None:
        self.span = span
        self.layer = layer
        prefix = ""
        if layer:
            prefix += f"[{layer}] "
        if span:
            prefix += f"{span.format_short()}: "
        super().__init__(f"{prefix}{message}")


class LexError(StrataError):
    pass


class ParseError(StrataError):
    pass


class TypeCheckError(StrataError):
    pass


class ContractError(StrataError):
    pass


class ModuleError(StrataError):
    pass


class IRValidationError(StrataError):
    pass


class LayerBoundaryError(IRValidationError):
    pass
