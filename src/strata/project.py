"""STRATA Project Manifest (`strata.toml`) loader & scaffold generator (stdlib `tomllib`, zero deps)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class StrataProject:
    root: Path
    name: str
    version: str
    entry: Path
    target: str
    output_dir: Path
    protect: bool
    debug: bool
    min_mutate_score: float

    @property
    def default_output(self) -> Path:
        ext = ".exe" if self.target in ("windows-x86_64", "universal-x86_64") else ""
        return self.output_dir / f"{self.name}{ext}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": str(self.root),
            "name": self.name,
            "version": self.version,
            "entry": str(self.entry),
            "target": self.target,
            "output_dir": str(self.output_dir),
            "protect": self.protect,
            "debug": self.debug,
            "min_mutate_score": self.min_mutate_score,
        }


def find_manifest(start: Path | None = None) -> Path | None:
    cur = (start or Path.cwd()).resolve()
    for directory in (cur, *cur.parents):
        cand = directory / "strata.toml"
        if cand.is_file():
            return cand
    return None


def load_project(start: Path | None = None) -> StrataProject:
    manifest = find_manifest(start)
    if manifest is None:
        raise FileNotFoundError("No strata.toml found in current or parent directories (pass a .core file or run 'strata new <name>')")
    raw = tomllib.loads(manifest.read_text(encoding="utf-8"))
    root = manifest.parent
    proj = raw.get("project", {})
    bld = raw.get("build", {})
    qual = raw.get("quality", {})

    name = str(proj.get("name", root.name))
    version = str(proj.get("version", "0.1.0"))
    entry_rel = str(proj.get("entry", "main.core"))
    entry = (root / entry_rel).resolve()

    target = str(bld.get("target", "linux-x86_64"))
    out_rel = str(bld.get("output_dir", "build"))
    output_dir = (root / out_rel).resolve()
    protect = bool(bld.get("protect", False))
    debug = bool(bld.get("debug", False))
    min_mutate = float(qual.get("min_mutate_score", 0.0))

    return StrataProject(
        root=root,
        name=name,
        version=version,
        entry=entry,
        target=target,
        output_dir=output_dir,
        protect=protect,
        debug=debug,
        min_mutate_score=min_mutate,
    )


def render_default_manifest(name: str) -> str:
    return (
        "[project]\n"
        f'name = "{name}"\n'
        'version = "0.1.0"\n'
        'entry = "main.core"\n'
        "\n"
        "[build]\n"
        'target = "linux-x86_64"  # linux-x86_64 | windows-x86_64 | universal-x86_64 | all\n'
        'output_dir = "build"\n'
        "protect = false\n"
        "debug = false\n"
        "\n"
        "[quality]\n"
        "min_mutate_score = 0\n"
    )
