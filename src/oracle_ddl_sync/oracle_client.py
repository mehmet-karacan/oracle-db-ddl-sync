"""Oracle DDL extraction via DBMS_METADATA.GET_DDL.

Replaces the old approach of SSH-ing into the DB host and running shell
scripts there: this connects directly to Oracle over the network and asks
the data dictionary for the objects, then asks DBMS_METADATA for their DDL.

Scope is every schema-owned object type meaningful to version-control as
DDL. Deliberately excluded: instance-wide or secret-bearing metadata that
isn't "this schema's DDL" (USER, ROLE, PROFILE, TABLESPACE, DB LINK,
scheduler JOB) -- those need a separate, explicitly-authorized decision,
not a default "grab everything" pass.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import oracledb

# ALL_OBJECTS.object_type -> DBMS_METADATA.GET_DDL type argument, for object
# types that are a single GET_DDL call (no separate spec/body).
_SIMPLE_TYPES: dict[str, str] = {
    "TABLE": "TABLE",
    "SEQUENCE": "SEQUENCE",
    "VIEW": "VIEW",
    "INDEX": "INDEX",
    "TRIGGER": "TRIGGER",
    "PROCEDURE": "PROCEDURE",
    "FUNCTION": "FUNCTION",
    "SYNONYM": "SYNONYM",
    "MATERIALIZED VIEW": "MATERIALIZED_VIEW",
    # Real DDL object (CREATE MATERIALIZED VIEW LOG ON ...), distinct from
    # the MLOG$_<table> storage table filtered out as system-generated
    # below. INNOVA_ODI is an ODI schema; ODI's change-data-capture relies
    # on these, so missing them would be a significant silent gap.
    "MATERIALIZED VIEW LOG": "MATERIALIZED_VIEW_LOG",
}

# ALL_OBJECTS.object_type -> (GET_DDL spec type, GET_DDL body type), for
# object types that come as a spec/body pair. The body may legitimately not
# exist (e.g. a package with a spec only).
_PAIRED_TYPES: dict[str, tuple[str, str]] = {
    "PACKAGE": ("PACKAGE_SPEC", "PACKAGE_BODY"),
    "TYPE": ("TYPE_SPEC", "TYPE_BODY"),
}

# Oracle's own system-generated names, never real application DDL:
_SYSTEM_GENERATED_PATTERNS = (
    re.compile(r"^BIN\$"),          # recycle bin
    re.compile(r"^ISEQ\$\$_"),      # identity-column auto-generated sequences
    re.compile(r"^MLOG\$_"),        # materialized view logs
    re.compile(r"^RUPD\$_"),        # materialized view log update tables
    re.compile(r"^SYS_IOT_OVER_"),  # index-organized table overflow segments
    re.compile(r"^SYS_IL\d"),       # LOB index segments
    re.compile(r"^SYS_FBA_HIST_"),  # flashback data archive history tables
    re.compile(r"^SYS_TEMP_FBT"),   # flashback transaction backout temp tables
)


def _is_system_generated(name: str) -> bool:
    return any(pattern.match(name) for pattern in _SYSTEM_GENERATED_PATTERNS)


@dataclass(frozen=True)
class DdlObject:
    schema: str
    object_type: str
    name: str
    ddl: str


def _set_transform_params(cursor: oracledb.Cursor) -> None:
    # Keep output close to what a human DBA would export: no storage
    # clause noise, but keep constraints/references so the DDL is complete.
    cursor.callproc(
        "DBMS_METADATA.SET_TRANSFORM_PARAM",
        [oracledb.DB_TYPE_VARCHAR, "SQLTERMINATOR", True],
    )
    cursor.callproc(
        "DBMS_METADATA.SET_TRANSFORM_PARAM",
        [oracledb.DB_TYPE_VARCHAR, "SEGMENT_ATTRIBUTES", False],
    )
    cursor.callproc(
        "DBMS_METADATA.SET_TRANSFORM_PARAM",
        [oracledb.DB_TYPE_VARCHAR, "STORAGE", False],
    )


def _get_ddl(cursor: oracledb.Cursor, ddl_type: str, name: str, schema: str) -> str:
    result = cursor.callfunc(
        "DBMS_METADATA.GET_DDL",
        oracledb.DB_TYPE_CLOB,
        [ddl_type, name, schema],
    )
    return result.read() if hasattr(result, "read") else str(result)


def _get_dependent_ddl(
    cursor: oracledb.Cursor, dependent_type: str, name: str, schema: str
) -> str | None:
    """Fetches dependent DDL (COMMENT, OBJECT_GRANT, ...) for one object.

    These are not part of GET_DDL(...) output; they are their own
    DBMS_METADATA type. Returns None when the object has none at all
    (GET_DEPENDENT_DDL raises ORA-31608 in that case), which is a normal,
    common outcome, not an error.
    """
    try:
        result = cursor.callfunc(
            "DBMS_METADATA.GET_DEPENDENT_DDL",
            oracledb.DB_TYPE_CLOB,
            [dependent_type, name, schema],
        )
    except oracledb.DatabaseError:
        return None
    return result.read() if hasattr(result, "read") else str(result)


# Object types that can carry COMMENT ON ... text (share Oracle's table
# namespace and DBA_TAB_COMMENTS/DBA_COL_COMMENTS).
_COMMENTABLE_TYPES = {"TABLE", "VIEW", "MATERIALIZED VIEW"}

# Object types privileges are meaningfully granted on. Deliberately excludes
# INDEX and TRIGGER (not grantable) and SYNONYM (grants target what the
# synonym points to, not the synonym itself).
_GRANTABLE_SIMPLE_TYPES = {"TABLE", "VIEW", "SEQUENCE", "PROCEDURE", "FUNCTION", "MATERIALIZED VIEW"}


def _list_objects(cursor: oracledb.Cursor, schema: str) -> list[tuple[str, str]]:
    """Returns (object_type, object_name) pairs for every non-system object
    in `schema`, restricted to the object types this module knows how to
    GET_DDL. Ordering is deterministic so re-runs produce stable diffs.
    """
    known_types = list(_SIMPLE_TYPES) + list(_PAIRED_TYPES)
    type_binds = {f"t{i}": t for i, t in enumerate(known_types)}
    placeholders = ", ".join(f":{key}" for key in type_binds)
    query = f"""
        SELECT object_type, object_name
        FROM all_objects
        WHERE owner = :schema
          AND object_type IN ({placeholders})
        ORDER BY object_type, object_name
    """
    cursor.execute(query, schema=schema, **type_binds)
    return [
        (object_type, name)
        for object_type, name in cursor.fetchall()
        if not _is_system_generated(name)
    ]


def extract_schema_ddl(connection: oracledb.Connection, schema: str) -> list[DdlObject]:
    """Extract DDL for every known, non-system object type in one schema."""
    objects: list[DdlObject] = []
    cursor = connection.cursor()
    try:
        _set_transform_params(cursor)

        for object_type, name in _list_objects(cursor, schema):
            if object_type in _SIMPLE_TYPES:
                ddl_type = _SIMPLE_TYPES[object_type]
                ddl = _get_ddl(cursor, ddl_type, name, schema)
                objects.append(DdlObject(schema, ddl_type, name, ddl))

                if object_type in _COMMENTABLE_TYPES:
                    comment_ddl = _get_dependent_ddl(cursor, "COMMENT", name, schema)
                    if comment_ddl is not None:
                        objects.append(DdlObject(schema, "COMMENT", name, comment_ddl))

                if object_type in _GRANTABLE_SIMPLE_TYPES:
                    grant_ddl = _get_dependent_ddl(cursor, "OBJECT_GRANT", name, schema)
                    if grant_ddl is not None:
                        objects.append(DdlObject(schema, "GRANT", name, grant_ddl))
            else:
                spec_type, body_type = _PAIRED_TYPES[object_type]
                spec_ddl = _get_ddl(cursor, spec_type, name, schema)
                objects.append(DdlObject(schema, spec_type, name, spec_ddl))
                has_body = True
                try:
                    body_ddl = _get_ddl(cursor, body_type, name, schema)
                except oracledb.DatabaseError:
                    # Spec-only object (e.g. a package/type with no body): valid.
                    has_body = False
                if has_body:
                    objects.append(DdlObject(schema, body_type, name, body_ddl))

                # Grants apply to the package/type as a whole, once, not
                # separately to its spec and body.
                grant_ddl = _get_dependent_ddl(cursor, "OBJECT_GRANT", name, schema)
                if grant_ddl is not None:
                    objects.append(DdlObject(schema, "GRANT", name, grant_ddl))
    finally:
        cursor.close()

    return objects


def connect(dsn: str, user: str, password: str) -> oracledb.Connection:
    return oracledb.connect(dsn=dsn, user=user, password=password)
