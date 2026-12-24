import os
import csv
import re
import time
from datetime import datetime, timezone
from io import StringIO

import requests
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

import models
from auth import confirm_write, record
from logger import get_logger

logger = get_logger("integration_service")

API_URL = os.getenv("UPSTREAM_USERS_URL", "https://jsonplaceholder.typicode.com/users")
if not API_URL.startswith("https://"):
    raise RuntimeError("UPSTREAM_USERS_URL must use HTTPS")


def fetch_api_data_with_retry(max_retries=3, *, raw=False):
    backoff = 1
    for attempt in range(max_retries):
        try:
            logger.info(f"Fetching API data, attempt {attempt + 1}")
            response = requests.get(API_URL, timeout=10)
            response.raise_for_status()
            payload = response.json()
            users = validate_batch(payload, api=True)
            return payload if raw else users
        except requests.RequestException:
            logger.warning(f"API fetch failed on attempt {attempt + 1}")
            if attempt < max_retries - 1:
                logger.info(f"Retrying in {backoff} seconds...")
                time.sleep(backoff)
                backoff *= 2
            else:
                logger.error("Max retries reached. API is unavailable.")
                raise HTTPException(status_code=502, detail="External API unavailable after retries")


REQUIRED = {"id", "name", "email"}
EMAIL = re.compile(
    r"[a-zA-Z0-9_+%'-]+(?:\.[a-zA-Z0-9_+%'-]+)*@"
    r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}"
)


def validate_batch(rows, api=False):
    def invalid(reason):
        if api:
            raise HTTPException(502, "External API returned invalid user data.")
        raise HTTPException(422, reason)

    if not isinstance(rows, list) or not rows:
        invalid("At least one user is required.")
    users, ids, emails = [], set(), set()
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict) or None in row or not REQUIRED.issubset(row):
            invalid(f"Record {n}: expected id, name and email.")
        raw_id = str(row["id"]).strip()
        if not re.fullmatch(r"[0-9]{1,16}", raw_id) or not 0 < int(raw_id) < 2**53:
            invalid(f"Record {n}: ID must be an integer from 1 to 9007199254740991.")
        uid = int(raw_id)
        name, email = row["name"], row["email"]
        if not isinstance(name, str) or not name.strip() or "\x00" in name:
            invalid(f"Record {n}: name is required.")
        if not isinstance(email, str) or len(email.strip()) > 254 or not EMAIL.fullmatch(email.strip()):
            invalid(f"Record {n}: invalid email.")
        email = email.strip()
        if uid in ids or email.casefold() in emails:
            invalid(f"Record {n}: duplicate ID or email in this batch.")
        ids.add(uid)
        emails.add(email.casefold())
        users.append(dict(id=uid, name=name.strip(), email=email,
                          domain=email.split("@")[1].lower()))
    return users


def parse_csv(content):
    try:
        reader = csv.DictReader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        fields = [field.strip().lower() for field in reader.fieldnames or []]
        if not REQUIRED.issubset(fields) or len(set(fields)) != len(fields) or "" in fields:
            raise HTTPException(422, "Use unique headers including id, name and email.")
        reader.fieldnames = fields
        return validate_batch(list(reader))
    except (UnicodeDecodeError, csv.Error):
        raise HTTPException(422, "Expected a valid UTF-8 CSV file.") from None


def upsert_users(db, users, source, *, actor, action, preview=False, lease=None, principal=None):
    """Serialize SQLite writers so conflict checks and writes see the same state."""
    inserted = updated = 0
    try:
        db.execute(text("BEGIN IMMEDIATE"))
        if principal is not None:
            confirm_write(db, principal, "admin", "operator")
        elif source != "API" or action != "scheduled sync":
            raise HTTPException(403, "Account required.")
        if source == "API":
            slot = db.get(models.Schedule, 1)
            if not slot or not lease or slot.lease != lease:
                raise HTTPException(409, "Sync superseded by another run.")
            slot.lease = slot.lease_until = None
        existing = {u.id: (u, owner) for u, owner in db.execute(
            select(models.User, models.ImportSource.source).outerjoin(
                models.ImportSource, models.User.id == models.ImportSource.user_id
            )
        )}
        emails = {}
        for uid, (user, _) in existing.items():
            key = (user.email or "").strip().casefold()
            if key in emails:
                # Legacy SQLite databases may contain case-only duplicates.
                emails[key] = None
            else:
                emails[key] = uid
        for n, values in enumerate(users, 1):
            uid = values["id"]
            if emails.get(values["email"].casefold(), uid) != uid:
                raise HTTPException(409, f"Record {n}: email belongs to another ID. Nothing saved.")
            if uid not in existing:
                db.add(models.User(**values))
                db.add(models.ImportSource(user_id=uid, source=source))
                inserted += 1
                continue
            user, owner = existing[uid]
            if owner != source:
                if (user.name, user.email) == (values["name"], values["email"]):
                    continue
                raise HTTPException(409, f"Record {n}: ID belongs to another or unknown source. Nothing saved.")
            if all(getattr(user, field) == value for field, value in values.items()):
                continue
            user.name = values["name"]
            user.email = values["email"]
            user.domain = values["domain"]
            updated += 1
        if preview:
            db.rollback()
            return inserted, updated, len(users) - inserted - updated
        if source == "API":
            db.merge(models.SyncState(id=1, completed_at=datetime.now(timezone.utc).isoformat()))
        record(db, actor, action, detail=(
            f"{inserted} inserted, {updated} updated, {len(users)-inserted-updated} unchanged"))
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflicting ID or email. Nothing saved.") from None
    except SQLAlchemyError:
        db.rollback()
        logger.error("Database write failed")
        raise HTTPException(500, "Database operation failed.") from None
    logger.info("Import complete: %d inserted, %d updated", inserted, updated)
    return inserted, updated, len(users) - inserted - updated
