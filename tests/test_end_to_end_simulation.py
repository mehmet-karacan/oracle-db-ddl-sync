"""One realistic schema through the full extract -> write pipeline.

This is the closest thing to "run it and look at the result" without a
real Oracle connection: a single fake GPU_USER schema carrying one of each
supported object type, a system-generated name that must be filtered, a
package with no body, and a table with no comments -- then asserts the
exact resulting file tree.
"""
from __future__ import annotations

from pathlib import Path

from oracle_ddl_sync import oracle_client
from oracle_ddl_sync.writer import write_objects
from tests.conftest import FakeConnection, FakeSchemaPlan


def test_realistic_schema_produces_the_expected_file_tree(tmp_path: Path):
    plan = FakeSchemaPlan()

    plan.add_table("GPU_USER", "ACCOUNTS", "CREATE TABLE ACCOUNTS (ID NUMBER, NAME VARCHAR2(50));\r\n")
    plan.set_table_comments(
        "GPU_USER", "ACCOUNTS",
        "COMMENT ON TABLE ACCOUNTS IS 'Customer accounts';\r\n"
        "COMMENT ON COLUMN ACCOUNTS.NAME IS 'Display name';\r\n",
    )
    plan.add_table("GPU_USER", "AUDIT_LOG", "CREATE TABLE AUDIT_LOG (ID NUMBER);\r\n")
    # AUDIT_LOG intentionally has no comments -> no Comments/AUDIT_LOG.sql.

    plan.add_sequence("GPU_USER", "ACCOUNTS_SEQ", "CREATE SEQUENCE ACCOUNTS_SEQ START WITH 1;\r\n")
    plan.add_view("GPU_USER", "V_ACCOUNTS", "CREATE VIEW V_ACCOUNTS AS SELECT * FROM ACCOUNTS;\r\n")
    plan.add_index("GPU_USER", "IDX_ACCOUNTS_NAME", "CREATE INDEX IDX_ACCOUNTS_NAME ON ACCOUNTS (NAME);\r\n")
    plan.add_trigger("GPU_USER", "TRG_ACCOUNTS_BIU", "CREATE OR REPLACE TRIGGER TRG_ACCOUNTS_BIU ...\r\n")
    plan.add_procedure("GPU_USER", "PRC_REBUILD", "CREATE OR REPLACE PROCEDURE PRC_REBUILD ...\r\n")
    plan.add_function("GPU_USER", "FN_CHECKSUM", "CREATE OR REPLACE FUNCTION FN_CHECKSUM ...\r\n")
    plan.add_synonym("GPU_USER", "SYN_ACCOUNTS", "CREATE SYNONYM SYN_ACCOUNTS FOR ACCOUNTS;\r\n")
    plan.add_materialized_view("GPU_USER", "MV_ACCOUNTS", "CREATE MATERIALIZED VIEW MV_ACCOUNTS AS ...\r\n")

    plan.add_package(
        "GPU_USER", "PKG_UTIL",
        "CREATE OR REPLACE PACKAGE PKG_UTIL AS ... END PKG_UTIL;\r\n",
        "CREATE OR REPLACE PACKAGE BODY PKG_UTIL AS ... END PKG_UTIL;\r\n",
    )
    plan.add_package("GPU_USER", "PKG_SPEC_ONLY", "CREATE OR REPLACE PACKAGE PKG_SPEC_ONLY AS ... END;\r\n")

    plan.add_type(
        "GPU_USER", "TY_ADDRESS",
        "CREATE OR REPLACE TYPE TY_ADDRESS AS OBJECT (...);\r\n",
        "CREATE OR REPLACE TYPE BODY TY_ADDRESS AS ... END;\r\n",
    )

    # Noise that must never produce a file:
    plan.add_raw_object("GPU_USER", "SEQUENCE", "ISEQ$$_918273")
    plan.add_raw_object("GPU_USER", "TABLE", "BIN$abcDEF12345+++==$0")
    # Different schema; must not appear under gpu_user/.
    plan.add_table("INNOVA_ODI", "SOME_OTHER_TABLE", "CREATE TABLE SOME_OTHER_TABLE (X NUMBER);\r\n")

    connection = FakeConnection(plan)
    objects = oracle_client.extract_schema_ddl(connection, "GPU_USER")
    write_objects(tmp_path, "gpu_user", objects)

    produced = {
        str(p.relative_to(tmp_path)).replace("\\", "/")
        for p in tmp_path.rglob("*.sql")
    }

    assert produced == {
        "gpu_user/Tables/ACCOUNTS.sql",
        "gpu_user/Tables/AUDIT_LOG.sql",
        "gpu_user/Comments/ACCOUNTS.sql",
        "gpu_user/Sequences/ACCOUNTS_SEQ.sql",
        "gpu_user/Views/V_ACCOUNTS.sql",
        "gpu_user/Indexes/IDX_ACCOUNTS_NAME.sql",
        "gpu_user/Triggers/TRG_ACCOUNTS_BIU.sql",
        "gpu_user/Procedures/PRC_REBUILD.sql",
        "gpu_user/Functions/FN_CHECKSUM.sql",
        "gpu_user/Synonyms/SYN_ACCOUNTS.sql",
        "gpu_user/MaterializedViews/MV_ACCOUNTS.sql",
        "gpu_user/Packages/PKG_UTIL.sql",
        "gpu_user/Packages/PKG_SPEC_ONLY.sql",
        "gpu_user/Types/TY_ADDRESS.sql",
    }

    # Explicitly confirm the two "must never appear" cases.
    assert not any("ISEQ" in p for p in produced)
    assert not any("BIN$" in p for p in produced) and not any("BIN" == p.split("/")[-1][:3] for p in produced)
    assert not any("innova_odi" in p for p in produced)

    comments_text = (tmp_path / "gpu_user" / "Comments" / "ACCOUNTS.sql").read_text(encoding="utf-8")
    assert "Customer accounts" in comments_text
    assert "Display name" in comments_text
