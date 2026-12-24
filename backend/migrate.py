"""Forward-only SQLite revisions. Back up the database before deploying an upgrade."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import os
import shutil
import sys
import tempfile
import time

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

import database
import models  # Registers mapped tables for the schema check.

VERSIONS = tuple(sorted(Path(__file__).with_name("versions").glob("*.sql")))


def validate(connection):
    for table in models.Base.metadata.sorted_tables:
        columns = connection.exec_driver_sql(f'PRAGMA table_info("{table.name}")').all()
        fields = {row[1] for row in columns}
        primary = {row[1] for row in columns if row[5]}
        if (not fields.issuperset(table.columns.keys()) or
                primary != set(table.primary_key.columns.keys())):
            raise RuntimeError(f"Incompatible table: {table.name}")
    indexes = connection.exec_driver_sql("PRAGMA index_list(users)")
    unique_email = any(row[1] == "ix_users_email" and row[2] and not row[4] for row in indexes)
    indexed = connection.exec_driver_sql("PRAGMA index_info(ix_users_email)").all()
    if not unique_email or [row[2] for row in indexed] != ["email"]:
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
    # Create owner-only even if the host uses a permissive umask.
    os.close(os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        with closing(sqlite3.connect(str(source))) as src, closing(sqlite3.connect(str(destination))) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("Backup integrity check failed")
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def restore(stream, destination):
    """Validate an offline snapshot before installing it into an empty volume."""
    if any(Path(str(destination) + suffix).exists() for suffix in ("", "-wal", "-shm", "-journal")):
        raise FileExistsError("Move the old database and sidecars to protected storage first.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / "staged.db"
        with staged.open("xb") as file:
            shutil.copyfileobj(stream, file)
        with closing(sqlite3.connect(str(staged))) as db:
            if (db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or
                    not db.execute("PRAGMA table_info(users)").fetchall()):
                raise RuntimeError("Invalid directory snapshot")
        engine = create_engine(URL.create("sqlite", database=str(staged)))
        try:
            upgrade(engine)
        finally:
            engine.dispose()
        with closing(sqlite3.connect(str(staged))) as db:
            db.execute("DELETE FROM login_sessions")
            db.execute("UPDATE sync_schedule SET lease=NULL, lease_until=NULL, minutes=0, next_run=NULL")
            db.execute("INSERT INTO audit_history(timestamp,actor,action,outcome,detail) VALUES(?,?,?,?,?)",
                       (int(time.time()), "local-cli", "restore", "success", "Sessions cleared, schedule paused"))
            db.commit()
        staged.chmod(0o600)
        # Same filesystem. link() refuses to replace a concurrently created file.
        os.link(staged, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--restore", action="store_true", help="Restore stdin into an empty offline volume")
    mode.add_argument("--backup", type=Path, help="Create a verified snapshot without applying upgrades")
    args = parser.parse_args()
    if args.restore:
        restore(sys.stdin.buffer, database.DB_PATH)
        print("Restore complete. All sessions cleared and automatic sync paused.")
    elif args.backup:
        backup(database.DB_PATH, args.backup)
        print("Backup verified")
    else:
        upgrade(database.engine)
        print(f"Schema at revision {len(VERSIONS)}")
