"""Local, interactive account bootstrap and recovery. Run from the backend directory."""
import argparse
from getpass import getpass

from sqlalchemy import text

import database
from auth import NewAccount, hasher, record, revoke
from models import Account


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["bootstrap", "reset"])
    parser.add_argument("username")
    args = parser.parse_args()
    password = getpass("Password (15–256 characters): ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords do not match.")
    try:
        data = NewAccount(username=args.username.lower(), password=password, role="admin")
    except ValueError:
        parser.error("Use 3–40 letters, digits, dots, underscores or hyphens and a 15–256 character password.")
    database.Base.metadata.create_all(database.engine)
    with database.SessionLocal() as db:
        db.execute(text("BEGIN IMMEDIATE"))
        account = db.get(Account, data.username)
        if args.operation == "bootstrap":
            if db.query(Account).count():
                parser.error("Already initialized.")
            account = Account(username=data.username, role="admin")
            db.add(account)
        elif not account:
            parser.error("Unknown account.")
        account.password_hash = hasher.hash(password)
        revoke(db, data.username)
        record(db, "local-cli", args.operation, detail=data.username)
        db.commit()
        print("Account updated.")


if __name__ == "__main__":
    main()
