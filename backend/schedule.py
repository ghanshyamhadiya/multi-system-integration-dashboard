import secrets
import threading
import time
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

import database
from auth import admin, confirm_write, record
from logger import get_logger
from models import Schedule
from services import fetch_api_data_with_retry, upsert_users

router = APIRouter()
logger = get_logger("schedule")


class Interval(BaseModel):
    minutes: int = Field(ge=0, le=10080, strict=True)


def state(db):
    return db.get(Schedule, 1) or Schedule(id=1, minutes=0)


def info(row):
    return dict(minutes=row.minutes, next_run=row.next_run,
                running=bool(row.lease_until and row.lease_until > time.time()))


@router.get("/schedule")
def settings(user=Depends(admin), db=Depends(database.get_db)):
    return info(state(db))


@router.post("/schedule")
def configure(body: Interval, user=Depends(admin), db=Depends(database.get_db)):
    db.execute(text("BEGIN IMMEDIATE"))
    confirm_write(db, user, "admin")
    row = state(db)
    row.minutes = body.minutes
    row.next_run = int(time.time()) + 60 * row.minutes if row.minutes else None
    db.add(row)
    record(db, user["username"], "schedule changed",
           detail=f"Every {row.minutes} min" if row.minutes else "Disabled")
    db.commit()
    return info(row)


def claim(db, scheduled, actor):
    now = int(time.time())
    if scheduled:
        row = state(db)
        if not row.next_run or row.next_run > now:
            return None
        db.rollback()
    # Recheck inside the SQLite write lock, then release it before the network call.
    db.execute(text("BEGIN IMMEDIATE"))
    row = state(db)
    if scheduled and (not row.next_run or row.next_run > now):
        db.rollback()
        return None
    if row.lease_until and row.lease_until > now:
        db.rollback()
        if scheduled:
            return None
        raise HTTPException(409, "A sync is already running.")
    if row.lease:
        record(db, "scheduler", "sync lease", "expired")
    if scheduled:
        row.next_run = now + row.minutes * 60
    token = secrets.token_hex(16)
    row.lease, row.lease_until = token, now + 180
    db.add(row)
    record(db, actor, "scheduled sync" if scheduled else "manual sync", "started")
    db.commit()
    return token


def synchronize(db, actor, *, scheduled=False, principal=None):
    token = claim(db, scheduled, actor)
    if not token:
        return
    action = "scheduled sync" if scheduled else "manual sync"
    try:
        users = fetch_api_data_with_retry()
        return upsert_users(db, users, "API", actor=actor, action=action,
                            lease=token, principal=principal)
    except Exception as exc:
        db.rollback()
        db.execute(text("BEGIN IMMEDIATE"))
        row = state(db)
        if row.lease == token:
            row.lease = row.lease_until = None
        record(db, actor, action, "failed", f"HTTP {getattr(exc, 'status_code', 500)}")
        db.commit()
        raise


def worker(stop):
    while not stop.is_set():
        try:
            with database.SessionLocal() as db:
                synchronize(db, "scheduler", scheduled=True)
        except Exception:
            logger.error("Scheduled sync failed")
        stop.wait(15)


@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    thread = threading.Thread(target=worker, args=(stop,), daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=40)
