"""STRATA Project Manifest (`strata.toml`) loader, scaffold generator & registry-free package fetcher."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DependencySpec:
    name: str
    path: str | None = None
    git: str | None = None
    rev: str | None = None
    sha256: str | None = None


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
    dependencies: dict[str, DependencySpec] = field(default_factory=dict)

    @property
    def default_output(self) -> Path:
        ext = ".exe" if self.target in ("windows-x86_64", "universal-x86_64") else ""
        return self.output_dir / f"{self.name}{ext}"

    @property
    def deps_dir(self) -> Path:
        return self.root / ".strata" / "deps"

    @property
    def lock_path(self) -> Path:
        return self.root / "strata.lock"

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
            "dependencies": sorted(self.dependencies.keys()),
        }


def compute_core_tree_sha256(dep_dir: Path) -> str:
    """Compute a deterministic SHA-256 digest over all `.core` files in `dep_dir`."""
    h = hashlib.sha256()
    core_files = sorted(
        p for p in dep_dir.rglob("*.core") if p.is_file() and ".git" not in p.parts
    )
    for p in core_files:
        rel = p.relative_to(dep_dir).as_posix()
        data = p.read_bytes()
        h.update(rel.encode("utf-8"))
        h.update(b"\x00")
        h.update(str(len(data)).encode("ascii"))
        h.update(b"\x00")
        h.update(data)
    return h.hexdigest()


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
        raise FileNotFoundError(
            "No strata.toml found in current or parent directories (pass a .core file or run 'strata new <name>')"
        )
    raw = tomllib.loads(manifest.read_text(encoding="utf-8"))
    root = manifest.parent
    proj = raw.get("project", {})
    bld = raw.get("build", {})
    qual = raw.get("quality", {})
    raw_deps = raw.get("dependencies", {})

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

    deps: dict[str, DependencySpec] = {}
    if isinstance(raw_deps, dict):
        for dep_name, spec in raw_deps.items():
            if not isinstance(spec, dict):
                raise ValueError(f"Dependency '{dep_name}' in strata.toml must be a table (path or git)")
            path_val = str(spec["path"]) if "path" in spec else None
            git_val = str(spec["git"]) if "git" in spec else None
            rev_val = str(spec["rev"]) if "rev" in spec else None
            sha_val = str(spec["sha256"]) if "sha256" in spec else None
            if (path_val is None) == (git_val is None):
                raise ValueError(f"Dependency '{dep_name}' must specify exactly one of 'path' or 'git'")
            deps[str(dep_name)] = DependencySpec(
                name=str(dep_name),
                path=path_val,
                git=git_val,
                rev=rev_val,
                sha256=sha_val,
            )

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
        dependencies=deps,
    )


def fetch_dependencies(project: StrataProject) -> dict[str, dict[str, Any]]:
    """Fetch and SHA-256-verify all `[dependencies]` declared in `strata.toml`, writing `strata.lock`."""
    lock_entries: dict[str, dict[str, Any]] = {}
    for dep_name, spec in sorted(project.dependencies.items()):
        if spec.path is not None:
            dep_dir = (project.root / spec.path).resolve()
            if not dep_dir.is_dir():
                raise FileNotFoundError(f"Path dependency '{dep_name}' not found: {dep_dir}")
            digest = compute_core_tree_sha256(dep_dir)
            if spec.sha256 is not None and digest != spec.sha256:
                raise ValueError(
                    f"SHA-256 mismatch for dependency '{dep_name}': expected {spec.sha256}, got {digest}"
                )
            lock_entries[dep_name] = {
                "source": "path",
                "path": spec.path,
                "sha256": digest,
            }
        elif spec.git is not None:
            project.deps_dir.mkdir(parents=True, exist_ok=True)
            dest = project.deps_dir / dep_name
            if dest.exists():
                shutil.rmtree(dest)
            cp_clone = subprocess.run(
                ["git", "clone", "--quiet", spec.git, str(dest)],
                capture_output=True,
                text=True,
                check=False,
            )
            if cp_clone.returncode != 0:
                raise RuntimeError(f"git clone failed for '{dep_name}': {cp_clone.stderr.strip()}")
            if spec.rev is not None:
                cp_co = subprocess.run(
                    ["git", "-C", str(dest), "checkout", "--quiet", spec.rev],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if cp_co.returncode != 0:
                    raise RuntimeError(f"git checkout '{spec.rev}' failed for '{dep_name}': {cp_co.stderr.strip()}")
            rev_out = subprocess.run(
                ["git", "-C", str(dest), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            resolved_rev = rev_out.stdout.strip() if rev_out.returncode == 0 else (spec.rev or "")
            digest = compute_core_tree_sha256(dest)
            if spec.sha256 is not None and digest != spec.sha256:
                shutil.rmtree(dest, ignore_errors=True)
                raise ValueError(
                    f"SHA-256 mismatch for git dependency '{dep_name}': expected {spec.sha256}, got {digest}"
                )
            lock_entries[dep_name] = {
                "source": "git",
                "git": spec.git,
                "rev": resolved_rev,
                "sha256": digest,
            }

    lock_doc = {
        "schema_version": "1.0",
        "project": project.name,
        "dependencies": lock_entries,
    }
    project.lock_path.write_text(json.dumps(lock_doc, indent=2) + "\n", encoding="utf-8")
    return lock_entries


def resolve_dependency_dirs(project: StrataProject | None) -> dict[str, Path]:
    """Return resolved local directories for all `[dependencies]` of `project`."""
    if project is None or not project.dependencies:
        return {}
    dirs: dict[str, Path] = {}
    for dep_name, spec in project.dependencies.items():
        if spec.path is not None:
            dep_dir = (project.root / spec.path).resolve()
            if not dep_dir.is_dir():
                raise FileNotFoundError(f"Path dependency '{dep_name}' not found: {dep_dir}")
            if spec.sha256 is not None:
                digest = compute_core_tree_sha256(dep_dir)
                if digest != spec.sha256:
                    raise ValueError(
                        f"SHA-256 mismatch for dependency '{dep_name}': expected {spec.sha256}, got {digest}"
                    )
            dirs[dep_name] = dep_dir
        elif spec.git is not None:
            dest = (project.deps_dir / dep_name).resolve()
            if not dest.is_dir():
                raise FileNotFoundError(
                    f"Git dependency '{dep_name}' is not fetched yet — run 'strata fetch' first"
                )
            if spec.sha256 is not None:
                digest = compute_core_tree_sha256(dest)
                if digest != spec.sha256:
                    raise ValueError(
                        f"SHA-256 mismatch for git dependency '{dep_name}': expected {spec.sha256}, got {digest}"
                    )
            dirs[dep_name] = dest
    return dirs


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
        "\n"
        "# [dependencies]\n"
        '# mylib = { path = "../mylib" }\n'
        '# pkg   = { git = "https://github.com/user/pkg", rev = "<commit>", sha256 = "<sha256>" }\n'
    )
