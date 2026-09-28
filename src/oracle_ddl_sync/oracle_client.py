"""Oracle DDL extraction via DBMS_METADATA.GET_DDL.

Replaces the old approach of SSH-ing into the DB host and running shell
scripts there: this connects directly to Oracle over the network and asks
the data dictionary for the objects, then asks DBMS_METADATA for their DDL.
"""
from __future__ import annotations

from dataclasses import dataclass

import oracledb

# object_type -> (dictionary view, GET_DDL type argument)
_TABLE_LIKE = {
    "TABLE": ("ALL_TABLES", "TABLE"),
    "SEQUENCE": ("ALL_SEQUENCES", "SEQUENCE"),
    "VIEW": ("ALL_VIEWS", "VIEW"),
}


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


def _list_names(cursor: oracledb.Cursor, view: str, schema: str) -> list[str]:
    owner_column = "OWNER" if view.startswith("ALL_") else "SEQUENCE_OWNER"
    if view == "ALL_SEQUENCES":
        query = f"SELECT sequence_name FROM {view} WHERE sequence_owner = :schema ORDER BY sequence_name"
    else:
        name_column = "table_name" if view == "ALL_TABLES" else "view_name"
        query = f"SELECT {name_column} FROM {view} WHERE owner = :schema ORDER BY 1"
    cursor.execute(query, schema=schema)
    return [row[0] for row in cursor.fetchall()]


def _list_package_names(cursor: oracledb.Cursor, schema: str) -> list[str]:
    cursor.execute(
        """
        SELECT object_name
        FROM all_objects
        WHERE owner = :schema
          AND object_type = 'PACKAGE'
        ORDER BY object_name
        """,
        schema=schema,
    )
    return [row[0] for row in cursor.fetchall()]


def extract_schema_ddl(connection: oracledb.Connection, schema: str) -> list[DdlObject]:
    """Extract table/sequence/view DDL and package spec+body DDL for one schema."""
    objects: list[DdlObject] = []
    cursor = connection.cursor()
    try:
        _set_transform_params(cursor)

        for object_type, (view, ddl_type) in _TABLE_LIKE.items():
            for name in _list_names(cursor, view, schema):
                ddl = _get_ddl(cursor, ddl_type, name, schema)
                objects.append(DdlObject(schema, object_type, name, ddl))

        for name in _list_package_names(cursor, schema):
            spec_ddl = _get_ddl(cursor, "PACKAGE_SPEC", name, schema)
            objects.append(DdlObject(schema, "PACKAGE_SPEC", name, spec_ddl))
            try:
                body_ddl = _get_ddl(cursor, "PACKAGE_BODY", name, schema)
            except oracledb.DatabaseError:
                # Package has a spec but no body (valid in PL/SQL).
                continue
            objects.append(DdlObject(schema, "PACKAGE_BODY", name, body_ddl))
    finally:
        cursor.close()

    return objects


def connect(dsn: str, user: str, password: str) -> oracledb.Connection:
    return oracledb.connect(dsn=dsn, user=user, password=password)
