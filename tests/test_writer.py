"""Writer tests targeting the things most likely to silently corrupt a DDL
export: line-ending double-translation, package/type spec+body files ending
up in the wrong place or overwriting each other, and folder naming.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from oracle_ddl_sync.oracle_client import DdlObject
from oracle_ddl_sync.writer import UnsafeObjectNameError, write_objects


def test_ddl_already_containing_crlf_is_not_double_translated(tmp_path: Path):
    # Regression case: naive `write_text(..., newline="\r\n")` would turn an
    # existing "\r\n" into "\r\r\n".
    ddl = "CREATE TABLE T (\r\n    ID NUMBER\r\n);\r\n"
    objects = [DdlObject("GPU_USER", "TABLE", "T", ddl)]

    write_objects(tmp_path, "gpu_user", objects)

    raw = (tmp_path / "gpu_user" / "Tables" / "T.sql").read_bytes()
    assert b"\r\r\n" not in raw
    assert raw.count(b"\r\n") == 3


def test_bare_lf_source_is_upgraded_to_crlf(tmp_path: Path):
    ddl = "CREATE SEQUENCE S\nSTART WITH 1;\n"
    objects = [DdlObject("GPU_USER", "SEQUENCE", "S", ddl)]

    write_objects(tmp_path, "gpu_user", objects)

    raw = (tmp_path / "gpu_user" / "Sequences" / "S.sql").read_bytes()
    assert raw == b"CREATE SEQUENCE S\r\nSTART WITH 1;\r\n"


def test_every_flat_type_lands_in_its_own_named_folder(tmp_path: Path):
    objects = [
        DdlObject("GPU_USER", "TABLE", "T", "t"),
        DdlObject("GPU_USER", "SEQUENCE", "SEQ", "seq"),
        DdlObject("GPU_USER", "VIEW", "V", "v"),
        DdlObject("GPU_USER", "INDEX", "IDX", "idx"),
        DdlObject("GPU_USER", "TRIGGER", "TRG", "trg"),
        DdlObject("GPU_USER", "PROCEDURE", "PRC", "prc"),
        DdlObject("GPU_USER", "FUNCTION", "FN", "fn"),
        DdlObject("GPU_USER", "SYNONYM", "SYN", "syn"),
        DdlObject("GPU_USER", "MATERIALIZED_VIEW", "MV", "mv"),
    ]

    write_objects(tmp_path, "gpu_user", objects)

    expected_dirs = {
        "T": "Tables", "SEQ": "Sequences", "V": "Views", "IDX": "Indexes",
        "TRG": "Triggers", "PRC": "Procedures", "FN": "Functions",
        "SYN": "Synonyms", "MV": "MaterializedViews",
    }
    for name, folder in expected_dirs.items():
        path = tmp_path / "gpu_user" / folder / f"{name}.sql"
        assert path.exists(), f"expected {path} to exist"


def test_package_spec_and_body_are_combined_into_a_single_file(tmp_path: Path):
    objects = [
        DdlObject("GPU_USER", "PACKAGE_SPEC", "PKG_A", "CREATE PACKAGE PKG_A ..."),
        DdlObject("GPU_USER", "PACKAGE_BODY", "PKG_A", "CREATE PACKAGE BODY PKG_A ..."),
    ]

    written = write_objects(tmp_path, "gpu_user", objects)

    combined = tmp_path / "gpu_user" / "Packages" / "PKG_A.sql"
    assert combined in written
    assert not (tmp_path / "gpu_user" / "PackageBodies").exists()

    combined_text = combined.read_text(encoding="utf-8")
    assert "CREATE PACKAGE PKG_A" in combined_text
    assert "CREATE PACKAGE BODY PKG_A" in combined_text
    # Spec must come before body in the combined file, matching real
    # DBMS_METADATA output order (spec must exist before body compiles).
    assert combined_text.index("CREATE PACKAGE PKG_A") < combined_text.index("CREATE PACKAGE BODY PKG_A")


def test_type_spec_and_body_use_their_own_folder_not_packages(tmp_path: Path):
    objects = [
        DdlObject("GPU_USER", "TYPE_SPEC", "TY_ADDRESS", "CREATE TYPE TY_ADDRESS ..."),
        DdlObject("GPU_USER", "TYPE_BODY", "TY_ADDRESS", "CREATE TYPE BODY TY_ADDRESS ..."),
    ]

    write_objects(tmp_path, "gpu_user", objects)

    combined_text = (tmp_path / "gpu_user" / "Types" / "TY_ADDRESS.sql").read_text(encoding="utf-8")
    assert "CREATE TYPE TY_ADDRESS" in combined_text
    assert "CREATE TYPE BODY TY_ADDRESS" in combined_text
    assert not (tmp_path / "gpu_user" / "Packages").exists()


def test_package_with_spec_only_produces_one_file_no_crash(tmp_path: Path):
    objects = [DdlObject("GPU_USER", "PACKAGE_SPEC", "PKG_SPEC_ONLY", "CREATE PACKAGE PKG_SPEC_ONLY ...")]

    write_objects(tmp_path, "gpu_user", objects)

    assert (tmp_path / "gpu_user" / "Packages" / "PKG_SPEC_ONLY.sql").exists()


def test_two_object_types_sharing_a_name_concatenate_instead_of_overwriting(tmp_path: Path):
    # TABLE/PROCEDURE live in different Oracle namespaces and can share a
    # name; both can carry a GRANT, and both would map to Grants/<name>.sql.
    objects = [
        DdlObject("GPU_USER", "GRANT", "REPORTING", "GRANT SELECT ON REPORTING TO ANALYST_ROLE;"),
        DdlObject("GPU_USER", "GRANT", "REPORTING", "GRANT EXECUTE ON REPORTING TO BATCH_ROLE;"),
    ]

    write_objects(tmp_path, "gpu_user", objects)

    content = (tmp_path / "gpu_user" / "Grants" / "REPORTING.sql").read_text(encoding="utf-8")
    assert "GRANT SELECT ON REPORTING TO ANALYST_ROLE" in content
    assert "GRANT EXECUTE ON REPORTING TO BATCH_ROLE" in content


def test_two_schemas_written_to_the_same_root_do_not_collide(tmp_path: Path):
    gpu_user_objects = [DdlObject("GPU_USER", "TABLE", "ACCOUNTS", "CREATE TABLE ACCOUNTS (ID NUMBER);")]
    innova_odi_objects = [DdlObject("INNOVA_ODI", "TABLE", "ACCOUNTS", "CREATE TABLE ACCOUNTS (X VARCHAR2(1));")]

    write_objects(tmp_path, "gpu_user", gpu_user_objects)
    write_objects(tmp_path, "innova_odi", innova_odi_objects)

    gpu_ddl = (tmp_path / "gpu_user" / "Tables" / "ACCOUNTS.sql").read_text(encoding="utf-8")
    odi_ddl = (tmp_path / "innova_odi" / "Tables" / "ACCOUNTS.sql").read_text(encoding="utf-8")
    assert "ID NUMBER" in gpu_ddl
    assert "X VARCHAR2" in odi_ddl


def test_rerunning_write_objects_overwrites_stale_content_instead_of_appending(tmp_path: Path):
    first_pass = [DdlObject("GPU_USER", "TABLE", "T", "CREATE TABLE T (ID NUMBER);")]
    write_objects(tmp_path, "gpu_user", first_pass)

    second_pass = [DdlObject("GPU_USER", "TABLE", "T", "CREATE TABLE T (ID NUMBER, NAME VARCHAR2(50));")]
    write_objects(tmp_path, "gpu_user", second_pass)

    content = (tmp_path / "gpu_user" / "Tables" / "T.sql").read_text(encoding="utf-8")
    assert content.count("CREATE TABLE T") == 1
    assert "NAME VARCHAR2" in content


def test_written_set_contains_exactly_the_files_actually_on_disk(tmp_path: Path):
    objects = [
        DdlObject("GPU_USER", "TABLE", "T1", "CREATE TABLE T1 (ID NUMBER);"),
        DdlObject("GPU_USER", "PACKAGE_SPEC", "PKG_A", "spec"),
        DdlObject("GPU_USER", "PACKAGE_BODY", "PKG_A", "body"),
    ]

    written = write_objects(tmp_path, "gpu_user", objects)

    for path in written:
        assert path.exists(), f"{path} reported written but missing on disk"
    on_disk = {p for p in (tmp_path / "gpu_user").rglob("*.sql")}
    assert written == on_disk


def test_schema_root_folder_is_created_even_with_zero_objects(tmp_path: Path):
    write_objects(tmp_path, "gpu_user", [])

    assert (tmp_path / "gpu_user").is_dir()


def test_empty_schema_leaves_a_visible_marker_since_git_ignores_empty_dirs(tmp_path: Path):
    written = write_objects(tmp_path, "gpu_user", [])

    marker = tmp_path / "gpu_user" / "_NO_OBJECTS_EXTRACTED.txt"
    assert marker in written
    assert marker.exists()
    assert marker.stat().st_size > 0


def test_marker_is_removed_once_the_schema_has_real_objects_again(tmp_path: Path):
    write_objects(tmp_path, "gpu_user", [])
    marker = tmp_path / "gpu_user" / "_NO_OBJECTS_EXTRACTED.txt"
    assert marker.exists()

    write_objects(tmp_path, "gpu_user", [DdlObject("GPU_USER", "TABLE", "T", "CREATE TABLE T (ID NUMBER);")])

    assert not marker.exists()
    assert (tmp_path / "gpu_user" / "Tables" / "T.sql").exists()


def test_unknown_object_type_fails_loudly_instead_of_being_silently_dropped(tmp_path: Path):
    objects = [DdlObject("GPU_USER", "DB_LINK", "SOME_LINK", "CREATE DATABASE LINK SOME_LINK ...")]
    with pytest.raises(ValueError, match="DB_LINK"):
        write_objects(tmp_path, "gpu_user", objects)


@pytest.mark.parametrize(
    "malicious_name",
    [
        "../../etc/cron.d/evil",
        "..\\..\\Windows\\System32\\evil",
        "T/../../../evil",
        "..",
        "T\\..\\..\\evil",
    ],
)
def test_object_names_that_could_escape_the_target_directory_are_rejected(
    tmp_path: Path, malicious_name
):
    # A crafted quoted Oracle identifier must never be allowed to steer a
    # write outside Tables/, Packages/, etc. via embedded path separators.
    objects = [DdlObject("GPU_USER", "TABLE", malicious_name, "CREATE TABLE whatever (X NUMBER);")]

    with pytest.raises(UnsafeObjectNameError):
        write_objects(tmp_path, "gpu_user", objects)

    # And nothing must have been written outside the schema root either way.
    escaped_targets = list(tmp_path.parent.glob("evil")) + list(Path("/").glob("etc/cron.d/evil"))
    assert not escaped_targets


def test_no_leftover_temp_files_after_a_normal_write(tmp_path: Path):
    write_objects(tmp_path, "gpu_user", [DdlObject("GPU_USER", "TABLE", "T", "CREATE TABLE T (ID NUMBER);")])

    leftover_temp_files = list((tmp_path / "gpu_user" / "Tables").glob(".*.tmp"))
    assert leftover_temp_files == []


def test_write_failure_leaves_no_partial_file_behind(tmp_path: Path, monkeypatch):
    import oracle_ddl_sync.writer as writer_module

    def failing_fsync(fd):
        raise OSError("simulated disk failure mid-write")

    monkeypatch.setattr(writer_module.os, "fsync", failing_fsync)

    objects = [DdlObject("GPU_USER", "TABLE", "T", "CREATE TABLE T (ID NUMBER);")]
    with pytest.raises(OSError, match="simulated disk failure"):
        write_objects(tmp_path, "gpu_user", objects)

    target_dir = tmp_path / "gpu_user" / "Tables"
    # Neither the real file nor a dangling .tmp file must be left behind.
    assert not (target_dir / "T.sql").exists()
    assert list(target_dir.glob(".*.tmp")) == []
