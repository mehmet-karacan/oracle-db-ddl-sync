"""Writes extracted DDL objects to the on-disk layout used by the gpu-db repo.

Layout per schema output_dir:
    <output_dir>/<TABLE|SEQUENCE|VIEW>/<name>.sql
    <output_dir>/packages/<name>.sql            (spec + body combined)
    <output_dir>/package_bodies/<name>.sql       (body only, duplicated)
"""
from __future__ import annotations

from pathlib import Path

from .oracle_client import DdlObject

_FLAT_TYPES = {"TABLE", "SEQUENCE", "VIEW"}


def _safe_filename(name: str) -> str:
    return f"{name}.sql"


def write_objects(root: Path, output_dir: str, objects: list[DdlObject]) -> set[Path]:
    """Write objects under root/output_dir. Returns the set of files written."""
    base = root / output_dir
    written: set[Path] = set()

    specs: dict[str, str] = {}
    bodies: dict[str, str] = {}

    for obj in objects:
        if obj.object_type in _FLAT_TYPES:
            target_dir = base / obj.object_type.lower()
            target_dir.mkdir(parents=True, exist_ok=True)
            path = target_dir / _safe_filename(obj.name)
            path.write_text(obj.ddl, encoding="utf-8", newline="\r\n")
            written.add(path)
        elif obj.object_type == "PACKAGE_SPEC":
            specs[obj.name] = obj.ddl
        elif obj.object_type == "PACKAGE_BODY":
            bodies[obj.name] = obj.ddl
        else:
            raise ValueError(f"unsupported object_type: {obj.object_type}")

    if specs or bodies:
        packages_dir = base / "packages"
        bodies_dir = base / "package_bodies"
        packages_dir.mkdir(parents=True, exist_ok=True)
        bodies_dir.mkdir(parents=True, exist_ok=True)

        for name in sorted(set(specs) | set(bodies)):
            combined_parts = []
            if name in specs:
                combined_parts.append(specs[name])
            if name in bodies:
                combined_parts.append(bodies[name])
            combined_path = packages_dir / _safe_filename(name)
            combined_path.write_text(
                "\n".join(combined_parts), encoding="utf-8", newline="\r\n"
            )
            written.add(combined_path)

            if name in bodies:
                body_path = bodies_dir / _safe_filename(name)
                body_path.write_text(bodies[name], encoding="utf-8", newline="\r\n")
                written.add(body_path)

    return written
