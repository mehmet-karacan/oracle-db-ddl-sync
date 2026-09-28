from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import git_sync, oracle_client, writer
from .config import load_config


def run(config_path: str, repo_root: str) -> int:
    config = load_config(config_path)
    root = Path(repo_root)

    scoped_dirs: list[str] = []
    for schema in config.oracle.schemas:
        print(f"Extracting DDL for schema {schema.name} -> {schema.output_dir}")
        connection = oracle_client.connect(config.oracle.dsn, schema.user, schema.password)
        try:
            objects = oracle_client.extract_schema_ddl(connection, schema.name)
        finally:
            connection.close()
        written = writer.write_objects(root, schema.output_dir, objects)
        print(f"  wrote {len(written)} file(s)")
        scoped_dirs.append(schema.output_dir)

    if not config.git.enabled:
        print("git sync not configured (repo_url/username/password missing); "
              "files written locally only.")
        return 0

    status = git_sync.sync(root, config.git, scoped_dirs)
    print(f"git sync result: {status}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oracle-db-ddl-sync")
    parser.add_argument("--config", required=True, help="path to TOML config file")
    parser.add_argument(
        "--repo-root", required=True,
        help="path to the local gpu-db checkout to write DDL files into",
    )
    args = parser.parse_args(argv)
    try:
        return run(args.config, args.repo_root)
    except Exception as exc:  # surfaced as a clean CLI error, not a traceback dump
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
