"""Writes extracted DDL objects to the on-disk layout used by the gpu-db repo.

Layout per schema output_dir:
    <output_dir>/Tables/<name>.sql
    <output_dir>/Sequences/<name>.sql
    <output_dir>/Views/<name>.sql
    <output_dir>/Indexes/<name>.sql
    <output_dir>/Triggers/<name>.sql
    <output_dir>/Procedures/<name>.sql
    <output_dir>/Functions/<name>.sql
    <output_dir>/Synonyms/<name>.sql
    <output_dir>/MaterializedViews/<name>.sql
    <output_dir>/MaterializedViewLogs/<name>.sql
    <output_dir>/Comments/<name>.sql        (COMMENT ON TABLE/COLUMN, VIEW, or MVIEW)
    <output_dir>/Grants/<name>.sql          (OBJECT_GRANT dependent DDL)
    <output_dir>/Packages/<name>.sql        (spec + body combined, single file)
    <output_dir>/Types/<name>.sql           (spec + body combined, single file)

Note on Grants/: Oracle's TABLE/VIEW/SEQUENCE/SYNONYM namespace and its
PROCEDURE/FUNCTION/PACKAGE/TYPE namespace are separate, so a table and a
procedure can legally share the same name. Both would map to the same
Grants/<name>.sql path -- write_objects accumulates and concatenates such
collisions instead of letting the second write silently overwrite the first.
"""
from __future__ import annotations

from pathlib import Path

from .oracle_client import DdlObject

# object_type -> folder name, for object types written as one file each.
_FLAT_TYPE_DIRS: dict[str, str] = {
    "TABLE": "Tables",
    "SEQUENCE": "Sequences",
    "VIEW": "Views",
    "INDEX": "Indexes",
    "TRIGGER": "Triggers",
    "PROCEDURE": "Procedures",
    "FUNCTION": "Functions",
    "SYNONYM": "Synonyms",
    "MATERIALIZED_VIEW": "MaterializedViews",
    "MATERIALIZED_VIEW_LOG": "MaterializedViewLogs",
    "COMMENT": "Comments",
    "GRANT": "Grants",
}

# spec object_type -> (body object_type, combined_dir)
_PAIRED_GROUPS: dict[str, tuple[str, str]] = {
    "PACKAGE_SPEC": ("PACKAGE_BODY", "Packages"),
    "TYPE_SPEC": ("TYPE_BODY", "Types"),
}
_BODY_TYPE_TO_SPEC_TYPE = {body: spec for spec, (body, _dir) in _PAIRED_GROUPS.items()}


def _safe_filename(name: str) -> str:
    return f"{name}.sql"


def _to_crlf_bytes(text: str) -> bytes:
    """Normalize to CRLF regardless of what line endings the source already has.

    DBMS_METADATA output line endings are not guaranteed. Using
    `Path.write_text(..., newline="\\r\\n")` on text that already contains
    "\\r\\n" would double-translate it into "\\r\\r\\n"; normalizing to "\\n"
    first avoids that.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return normalized.replace("\n", "\r\n").encode("utf-8")


def write_objects(root: Path, output_dir: str, objects: list[DdlObject]) -> set[Path]:
    """Write objects under root/output_dir. Returns the set of files written.

    The schema root folder (root/output_dir) is always created, even when
    `objects` is empty. Otherwise a schema that genuinely has zero
    extractable objects would leave no trace on disk at all, indistinguishable
    from the job never having run for that schema in the first place.
    """
    base = root / output_dir
    base.mkdir(parents=True, exist_ok=True)
    written: set[Path] = set()

    marker = base / "_NO_OBJECTS_EXTRACTED.txt"
    if not objects:
        # Git does not track empty directories, so with zero objects the
        # mkdir above alone would leave no trace in the repo -- an empty
        # schema and a job that silently never ran for it would look
        # identical. This marker makes "ran, found nothing" visible.
        marker.write_text(
            "No extractable DDL objects were found for this schema on this "
            "run. This file exists only so that fact is visible in git "
            "history instead of the schema folder simply not appearing.\n",
            encoding="utf-8",
        )
        return {marker}
    marker.unlink(missing_ok=True)  # schema is no longer empty; drop our own marker

    specs_by_group: dict[str, dict[str, str]] = {group: {} for group in _PAIRED_GROUPS}
    bodies_by_group: dict[str, dict[str, str]] = {group: {} for group in _PAIRED_GROUPS}
    # (folder_name, filename) -> ordered list of ddl fragments destined for
    # it. A list, not a single string: two different object types/namespaces
    # can legitimately share the same target path (see module docstring).
    flat_writes: dict[tuple[str, str], list[str]] = {}

    for obj in objects:
        if obj.object_type in _FLAT_TYPE_DIRS:
            folder = _FLAT_TYPE_DIRS[obj.object_type]
            key = (folder, _safe_filename(obj.name))
            flat_writes.setdefault(key, []).append(obj.ddl)
        elif obj.object_type in _PAIRED_GROUPS:
            specs_by_group[obj.object_type][obj.name] = obj.ddl
        elif obj.object_type in _BODY_TYPE_TO_SPEC_TYPE:
            spec_key = _BODY_TYPE_TO_SPEC_TYPE[obj.object_type]
            bodies_by_group[spec_key][obj.name] = obj.ddl
        else:
            raise ValueError(f"unsupported object_type: {obj.object_type}")

    for (folder, filename), ddl_fragments in flat_writes.items():
        target_dir = base / folder
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename
        path.write_bytes(_to_crlf_bytes("\n".join(ddl_fragments)))
        written.add(path)

    for spec_key, (_body_type, combined_dir_name) in _PAIRED_GROUPS.items():
        specs = specs_by_group[spec_key]
        bodies = bodies_by_group[spec_key]
        if not specs and not bodies:
            continue

        combined_dir = base / combined_dir_name
        combined_dir.mkdir(parents=True, exist_ok=True)

        for name in sorted(set(specs) | set(bodies)):
            combined_parts = []
            if name in specs:
                combined_parts.append(specs[name])
            if name in bodies:
                combined_parts.append(bodies[name])
            combined_path = combined_dir / _safe_filename(name)
            combined_path.write_bytes(_to_crlf_bytes("\n".join(combined_parts)))
            written.add(combined_path)

    return written
