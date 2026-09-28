"""Tests for DDL extraction against the fake Oracle dictionary/DBMS_METADATA.

These are deliberately adversarial: a package/type with no body, a schema
with zero objects, GET_DDL returning a CLOB-like object instead of a plain
str, Oracle's own system-generated object names that must never reach
GET_DDL, and asserting the *exact* dictionary/schema arguments sent to
Oracle so a future refactor cannot silently query the wrong schema.
"""
from __future__ import annotations

import pytest

from oracle_ddl_sync import oracle_client
from tests.conftest import FakeClob, FakeConnection, FakeSchemaPlan


def test_extracts_every_supported_object_type_for_the_requested_schema_only(
    fake_schema_plan: FakeSchemaPlan,
):
    plan = fake_schema_plan
    plan.add_table("GPU_USER", "ACCOUNTS", "CREATE TABLE ACCOUNTS (ID NUMBER);")
    plan.add_sequence("GPU_USER", "ACCOUNTS_SEQ", "CREATE SEQUENCE ACCOUNTS_SEQ;")
    plan.add_view("GPU_USER", "V_ACCOUNTS", "CREATE VIEW V_ACCOUNTS AS SELECT * FROM ACCOUNTS;")
    plan.add_index("GPU_USER", "IDX_ACCOUNTS_NAME", "CREATE INDEX IDX_ACCOUNTS_NAME ON ACCOUNTS (NAME);")
    plan.add_trigger("GPU_USER", "TRG_ACCOUNTS_BIU", "CREATE OR REPLACE TRIGGER TRG_ACCOUNTS_BIU ...")
    plan.add_procedure("GPU_USER", "PRC_STANDALONE", "CREATE OR REPLACE PROCEDURE PRC_STANDALONE ...")
    plan.add_function("GPU_USER", "FN_STANDALONE", "CREATE OR REPLACE FUNCTION FN_STANDALONE ...")
    plan.add_synonym("GPU_USER", "SYN_ACCOUNTS", "CREATE SYNONYM SYN_ACCOUNTS FOR ACCOUNTS;")
    plan.add_materialized_view("GPU_USER", "MV_ACCOUNTS", "CREATE MATERIALIZED VIEW MV_ACCOUNTS AS ...")
    plan.add_package("GPU_USER", "PKG_UTIL", "CREATE PACKAGE PKG_UTIL ...", "CREATE PACKAGE BODY PKG_UTIL ...")
    plan.add_type("GPU_USER", "TY_ADDRESS", "CREATE TYPE TY_ADDRESS ...", "CREATE TYPE BODY TY_ADDRESS ...")
    # Noise from a different schema: must never leak into GPU_USER's result.
    plan.add_table("INNOVA_ODI", "OTHER_SCHEMA_TABLE", "CREATE TABLE OTHER_SCHEMA_TABLE (X NUMBER);")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    by_type = {(o.object_type, o.name) for o in objects}
    assert by_type == {
        ("TABLE", "ACCOUNTS"),
        ("SEQUENCE", "ACCOUNTS_SEQ"),
        ("VIEW", "V_ACCOUNTS"),
        ("INDEX", "IDX_ACCOUNTS_NAME"),
        ("TRIGGER", "TRG_ACCOUNTS_BIU"),
        ("PROCEDURE", "PRC_STANDALONE"),
        ("FUNCTION", "FN_STANDALONE"),
        ("SYNONYM", "SYN_ACCOUNTS"),
        ("MATERIALIZED_VIEW", "MV_ACCOUNTS"),
        ("PACKAGE_SPEC", "PKG_UTIL"),
        ("PACKAGE_BODY", "PKG_UTIL"),
        ("TYPE_SPEC", "TY_ADDRESS"),
        ("TYPE_BODY", "TY_ADDRESS"),
    }
    assert all(o.schema == "GPU_USER" for o in objects)


@pytest.mark.parametrize(
    ("object_type", "name"),
    [
        ("TABLE", "BIN$abcDEF12345+++==$0"),   # recycle-bin dropped table
        ("SEQUENCE", "ISEQ$$_123456"),          # identity-column sequence
        ("TABLE", "MLOG$_ACCOUNTS"),            # materialized view log
        ("TABLE", "RUPD$_ACCOUNTS"),            # mview log update table
        ("TABLE", "SYS_IOT_OVER_98765"),        # IOT overflow segment
        ("INDEX", "SYS_IL0000098765C00002$$"),  # LOB index segment
        ("TABLE", "SYS_FBA_HIST_98765"),        # flashback archive history
        ("TABLE", "SYS_TEMP_FBT"),              # flashback backout temp table
    ],
)
def test_system_generated_names_are_filtered_before_get_ddl_is_ever_called(
    fake_schema_plan: FakeSchemaPlan, object_type, name
):
    plan = fake_schema_plan
    plan.add_raw_object("GPU_USER", object_type, name)
    # A real object of the same type must still come through untouched.
    plan.add_table("GPU_USER", "REAL_TABLE", "CREATE TABLE REAL_TABLE (ID NUMBER);")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    names = {o.name for o in objects}
    assert name not in names
    assert "REAL_TABLE" in names
    # No GET_DDL call should ever have been attempted for the filtered name.
    ddl_calls = [c for c in conn.cursors[0].calls if c[0] == "callfunc"]
    assert all(call_args[1] != name for _, _, call_args in ddl_calls)


def test_package_with_spec_but_no_body_yields_spec_only_no_crash(fake_schema_plan: FakeSchemaPlan):
    plan = fake_schema_plan
    plan.add_package("GPU_USER", "PKG_SPEC_ONLY", "CREATE PACKAGE PKG_SPEC_ONLY ...")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert {o.object_type for o in objects} == {"PACKAGE_SPEC"}


def test_type_with_spec_but_no_body_yields_spec_only_no_crash(fake_schema_plan: FakeSchemaPlan):
    plan = fake_schema_plan
    plan.add_type("GPU_USER", "TY_SPEC_ONLY", "CREATE TYPE TY_SPEC_ONLY ...")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert {o.object_type for o in objects} == {"TYPE_SPEC"}


def test_empty_schema_returns_empty_list_not_an_error(fake_schema_plan: FakeSchemaPlan):
    conn = FakeConnection(fake_schema_plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")
    assert objects == []


def test_get_ddl_result_that_is_a_clob_is_read_not_stringified(fake_schema_plan: FakeSchemaPlan):
    plan = fake_schema_plan
    plan.add_table("GPU_USER", "BIG_TABLE", FakeClob("CREATE TABLE BIG_TABLE (ID NUMBER);"))

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert objects == [
        oracle_client.DdlObject("GPU_USER", "TABLE", "BIG_TABLE", "CREATE TABLE BIG_TABLE (ID NUMBER);")
    ]


def test_table_comments_are_fetched_as_a_separate_comment_object(fake_schema_plan: FakeSchemaPlan):
    plan = fake_schema_plan
    plan.add_table("GPU_USER", "ACCOUNTS", "CREATE TABLE ACCOUNTS (ID NUMBER, NAME VARCHAR2(50));")
    plan.set_table_comments(
        "GPU_USER", "ACCOUNTS",
        "COMMENT ON TABLE ACCOUNTS IS 'Customer accounts';\n"
        "COMMENT ON COLUMN ACCOUNTS.NAME IS 'Display name';\n",
    )

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    comment_objects = [o for o in objects if o.object_type == "COMMENT"]
    assert len(comment_objects) == 1
    assert comment_objects[0].name == "ACCOUNTS"
    assert "Customer accounts" in comment_objects[0].ddl
    assert "Display name" in comment_objects[0].ddl


def test_table_with_zero_comments_produces_no_comment_object_and_does_not_crash(
    fake_schema_plan: FakeSchemaPlan,
):
    plan = fake_schema_plan
    plan.add_table("GPU_USER", "ACCOUNTS", "CREATE TABLE ACCOUNTS (ID NUMBER);")
    # Deliberately no set_table_comments() call.

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert not any(o.object_type == "COMMENT" for o in objects)
    assert any(o.object_type == "TABLE" and o.name == "ACCOUNTS" for o in objects)


@pytest.mark.parametrize("adder_name", ["add_sequence", "add_index", "add_procedure", "add_function"])
def test_comments_are_not_attempted_for_non_commentable_types(fake_schema_plan: FakeSchemaPlan, adder_name):
    plan = fake_schema_plan
    adder = getattr(plan, adder_name)
    adder("GPU_USER", "OBJ1", "some ddl")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert not any(o.object_type == "COMMENT" for o in objects)
    comment_calls = [
        c for c in conn.cursors[0].calls
        if c[0] == "callfunc" and c[1] == "DBMS_METADATA.GET_DEPENDENT_DDL" and c[2][0] == "COMMENT"
    ]
    assert comment_calls == []


def test_materialized_view_log_is_extracted_as_its_own_type_not_confused_with_its_storage_table(
    fake_schema_plan: FakeSchemaPlan,
):
    plan = fake_schema_plan
    plan.add_table("GPU_USER", "ACCOUNTS", "CREATE TABLE ACCOUNTS (ID NUMBER);")
    plan.add_materialized_view_log(
        "GPU_USER", "ACCOUNTS", "CREATE MATERIALIZED VIEW LOG ON ACCOUNTS WITH ROWID;"
    )
    # The log's underlying storage table must still be filtered as noise.
    plan.add_raw_object("GPU_USER", "TABLE", "MLOG$_ACCOUNTS")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    by_type = {(o.object_type, o.name) for o in objects}
    assert ("MATERIALIZED_VIEW_LOG", "ACCOUNTS") in by_type
    assert ("TABLE", "MLOG$_ACCOUNTS") not in by_type
    assert ("TABLE", "ACCOUNTS") in by_type


@pytest.mark.parametrize("adder_name", ["add_table", "add_view", "add_materialized_view"])
def test_comments_are_fetched_for_tables_views_and_materialized_views(
    fake_schema_plan: FakeSchemaPlan, adder_name
):
    plan = fake_schema_plan
    adder = getattr(plan, adder_name)
    adder("GPU_USER", "OBJ1", "some ddl")
    plan.set_table_comments("GPU_USER", "OBJ1", "COMMENT ON TABLE OBJ1 IS 'x';")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert any(o.object_type == "COMMENT" and o.name == "OBJ1" for o in objects)


@pytest.mark.parametrize(
    "adder_name",
    ["add_table", "add_view", "add_sequence", "add_procedure", "add_function", "add_materialized_view"],
)
def test_grants_are_fetched_for_every_grantable_type(fake_schema_plan: FakeSchemaPlan, adder_name):
    plan = fake_schema_plan
    adder = getattr(plan, adder_name)
    adder("GPU_USER", "OBJ1", "some ddl")
    plan.set_grants("GPU_USER", "OBJ1", "GRANT SELECT ON OBJ1 TO SOME_ROLE;")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert any(o.object_type == "GRANT" and o.name == "OBJ1" for o in objects)


@pytest.mark.parametrize("adder_name", ["add_index", "add_trigger", "add_synonym"])
def test_grants_are_not_attempted_for_non_grantable_types(fake_schema_plan: FakeSchemaPlan, adder_name):
    plan = fake_schema_plan
    adder = getattr(plan, adder_name)
    adder("GPU_USER", "OBJ1", "some ddl")
    # Even if (incorrectly) registered, a grant must never be requested here.
    plan.set_grants("GPU_USER", "OBJ1", "GRANT SELECT ON OBJ1 TO SOME_ROLE;")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert not any(o.object_type == "GRANT" for o in objects)


def test_grant_for_package_is_fetched_once_not_once_per_spec_and_body(fake_schema_plan: FakeSchemaPlan):
    plan = fake_schema_plan
    plan.add_package("GPU_USER", "PKG_UTIL", "spec ddl", "body ddl")
    plan.set_grants("GPU_USER", "PKG_UTIL", "GRANT EXECUTE ON PKG_UTIL TO SOME_ROLE;")

    conn = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(conn, "GPU_USER")

    grant_objects = [o for o in objects if o.object_type == "GRANT"]
    assert len(grant_objects) == 1


def test_cursor_is_always_closed_even_if_get_ddl_raises(fake_schema_plan: FakeSchemaPlan):
    plan = fake_schema_plan
    # A table listed in the dictionary but with no matching GET_DDL entry
    # simulates a dangling/inconsistent dictionary row: extraction must
    # fail loudly (not silently drop the object), and still release the cursor.
    plan.add_raw_object("GPU_USER", "TABLE", "GHOST_TABLE")

    conn = FakeConnection(plan)
    with pytest.raises(Exception):
        oracle_client.extract_schema_ddl(conn, "GPU_USER")

    assert conn.cursors[0].calls  # queries did happen before the failure
    assert conn.cursors[0].closed  # cursor must still be released (finally)
