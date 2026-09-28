"""Shared test fixtures.

Provides a minimal in-memory stand-in for the `oracledb` package so the test
suite does not require a real Oracle client/driver to be installed, and does
not touch a network. Only the surface `oracle_client.py` actually uses is
implemented.
"""
from __future__ import annotations

import sys
import types

import pytest


def _install_oracledb_stub() -> None:
    if "oracledb" in sys.modules:
        return

    try:
        import oracledb  # noqa: F401
        return
    except ImportError:
        pass

    stub = types.ModuleType("oracledb")

    class DatabaseError(Exception):
        pass

    class Cursor:
        pass

    class Connection:
        pass

    def _connect(*args, **kwargs):
        raise RuntimeError(
            "oracledb.connect() is not implemented in the test stub; "
            "tests must monkeypatch oracle_client.connect / .oracledb.connect"
        )

    stub.DatabaseError = DatabaseError
    stub.Cursor = Cursor
    stub.Connection = Connection
    stub.connect = _connect
    stub.DB_TYPE_VARCHAR = "DB_TYPE_VARCHAR"
    stub.DB_TYPE_CLOB = "DB_TYPE_CLOB"

    sys.modules["oracledb"] = stub


_install_oracledb_stub()

from oracle_ddl_sync import oracle_client as _oc  # noqa: E402  (after stub install)


class FakeClob:
    """Mimics the subset of oracledb's LOB object that oracle_client reads."""

    def __init__(self, content: str):
        self._content = content

    def read(self) -> str:
        return self._content


class FakeCursor:
    """Scripted fake cursor: object listings and DDL text are pre-seeded.

    `calls` records every callproc/callfunc/execute invocation so tests can
    assert on exact arguments (e.g. that the correct schema was queried).
    """

    def __init__(self, plan: "FakeSchemaPlan"):
        self._plan = plan
        self.calls: list[tuple] = []
        self._last_rows: list[tuple] = []
        self.closed = False

    def callproc(self, name, args):
        self.calls.append(("callproc", name, tuple(args)))

    def callfunc(self, name, return_type, args):
        self.calls.append(("callfunc", name, tuple(args)))
        if name == "DBMS_METADATA.GET_DDL":
            ddl_type, obj_name, schema = args
            key = (ddl_type, obj_name, schema)
            if key not in self._plan.ddl:
                raise sys.modules["oracledb"].DatabaseError(
                    f"ORA-31603: object {obj_name!r} of type {ddl_type} not found"
                )
            return self._plan.ddl[key]
        if name == "DBMS_METADATA.GET_DEPENDENT_DDL":
            dependent_type, obj_name, schema = args
            store = {"COMMENT": self._plan.comments, "OBJECT_GRANT": self._plan.grants}.get(
                dependent_type
            )
            if store is None:
                raise AssertionError(f"unexpected dependent ddl type: {dependent_type}")
            key = (obj_name, schema)
            if key not in store:
                raise sys.modules["oracledb"].DatabaseError(
                    f"ORA-31608: object {obj_name!r} of type {dependent_type} not found"
                )
            return store[key]
        raise AssertionError(f"unexpected callfunc: {name}")

    def execute(self, query, **params):
        self.calls.append(("execute", query.strip(), params))
        schema = params.get("schema")
        if schema is None:
            raise AssertionError("query executed without a :schema bind")
        # Production code always issues one shape of query here (ALL_OBJECTS
        # restricted to known object types); the fake mirrors the real
        # dictionary view by returning every row registered for the schema,
        # letting oracle_client's own post-fetch filtering do its job.
        self._last_rows = list(self._plan.objects.get(schema, []))

    def fetchall(self):
        return self._last_rows

    def close(self):
        self.closed = True


class FakeSchemaPlan:
    """Builder for the fake dictionary/DDL content one schema will return."""

    def __init__(self):
        self.objects: dict[str, list[tuple[str, str]]] = {}
        self.ddl: dict[tuple[str, str, str], object] = {}
        self.comments: dict[tuple[str, str], object] = {}
        self.grants: dict[tuple[str, str], object] = {}

    def _add_simple(self, schema: str, object_type: str, name: str, ddl: object) -> None:
        ddl_type = _oc._SIMPLE_TYPES[object_type]
        self.objects.setdefault(schema, []).append((object_type, name))
        self.ddl[(ddl_type, name, schema)] = ddl

    def add_table(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "TABLE", name, ddl)

    def add_sequence(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "SEQUENCE", name, ddl)

    def add_view(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "VIEW", name, ddl)

    def add_index(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "INDEX", name, ddl)

    def add_trigger(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "TRIGGER", name, ddl)

    def add_procedure(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "PROCEDURE", name, ddl)

    def add_function(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "FUNCTION", name, ddl)

    def add_synonym(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "SYNONYM", name, ddl)

    def add_materialized_view(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "MATERIALIZED VIEW", name, ddl)

    def add_materialized_view_log(self, schema: str, name: str, ddl: object):
        self._add_simple(schema, "MATERIALIZED VIEW LOG", name, ddl)

    def set_table_comments(self, schema: str, name: str, ddl: object) -> None:
        """Registers COMMENT ON TABLE/COLUMN output for an already-added
        table/view/materialized view. If never called for an object,
        GET_DEPENDENT_DDL raises (ORA-31608), matching zero comments."""
        self.comments[(name, schema)] = ddl

    def set_grants(self, schema: str, name: str, ddl: object) -> None:
        """Registers OBJECT_GRANT dependent DDL for an already-added object.
        If never called, GET_DEPENDENT_DDL raises (ORA-31608), matching an
        object with no privileges granted on it."""
        self.grants[(name, schema)] = ddl

    def _add_paired(
        self, schema: str, object_type: str, name: str, spec_ddl: object, body_ddl: object | None
    ) -> None:
        spec_type, body_type = _oc._PAIRED_TYPES[object_type]
        self.objects.setdefault(schema, []).append((object_type, name))
        self.ddl[(spec_type, name, schema)] = spec_ddl
        if body_ddl is not None:
            self.ddl[(body_type, name, schema)] = body_ddl

    def add_package(self, schema: str, name: str, spec_ddl: object, body_ddl: object | None = None):
        self._add_paired(schema, "PACKAGE", name, spec_ddl, body_ddl)

    def add_type(self, schema: str, name: str, spec_ddl: object, body_ddl: object | None = None):
        self._add_paired(schema, "TYPE", name, spec_ddl, body_ddl)

    def add_raw_object(self, schema: str, object_type: str, name: str) -> None:
        """Registers a dictionary row with no corresponding DDL entry.

        Used for system-generated-name filtering tests: such an object must
        be dropped before GET_DDL is ever attempted, so no `ddl` entry
        should ever be looked up for it.
        """
        self.objects.setdefault(schema, []).append((object_type, name))


class FakeConnection:
    def __init__(self, plan: FakeSchemaPlan):
        self._plan = plan
        self.closed = False
        self.cursors: list[FakeCursor] = []

    def cursor(self):
        c = FakeCursor(self._plan)
        self.cursors.append(c)
        return c

    def close(self):
        self.closed = True


@pytest.fixture
def fake_schema_plan() -> FakeSchemaPlan:
    return FakeSchemaPlan()
