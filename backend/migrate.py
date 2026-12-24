"""Forward-only SQLite revisions. Back up the database before deploying an upgrade."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

import database
import models  # Registers mapped tables for the schema check.

VERSIONS = tuple(sorted(Path(__file__).with_name("versions").glob("*.sql")))


def validate(connection):
    for table in models.Base.metadata.sorted_tables:
        fields = {row[1] for row in connection.exec_driver_sql(f'PRAGMA table_info("{table.name}")')}
        if not fields.issuperset(table.columns.keys()):
            raise RuntimeError(f"Incompatible table: {table.name}")
    indexes = connection.exec_driver_sql("PRAGMA index_list(users)")
    if not any(row[1] == "ix_users_email" and row[2] for row in indexes):
        raise RuntimeError("Missing unique email index")


def upgrade(engine):
    with engine.connect() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        version = conn.exec_driver_sql("PRAGMA user_version").scalar_one()
        if not VERSIONS or not 0 <= version <= len(VERSIONS):
            raise RuntimeError("Unknown schema version or missing migrations")
        for number, path in enumerate(VERSIONS, start=1):
            if not path.name.startswith(f"{number:03d}_"):
                raise RuntimeError("Non-consecutive migration files")
            if number <= version:
                continue
            # executescript would commit the transaction before running the DDL.
            statement = ""
            for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    conn.exec_driver_sql(statement)
                    statement = ""
            if statement.strip():
                raise RuntimeError(f"Incomplete SQL in {path.name}")
            conn.exec_driver_sql(f"PRAGMA user_version = {number}")
        validate(conn)
        conn.commit()


def backup(source, destination):
    if not source.is_file():
        raise FileNotFoundError(source)
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(str(source))) as src, closing(sqlite3.connect(str(destination))) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("Backup integrity check failed")
    except Exception:
        destination.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup", type=Path, help="Create a verified snapshot without applying upgrades")
    args = parser.parse_args()
    if args.backup:
        backup(database.DB_PATH, args.backup)
        print("Backup verified")
    else:
        upgrade(database.engine)
        print(f"Schema at revision {len(VERSIONS)}")
