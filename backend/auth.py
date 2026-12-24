import os
import hashlib
import secrets
import time
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, or_, text

import database
from database import get_db
from models import Account, Audit, LoginSession

router = APIRouter()
hasher = PasswordHasher()
DUMMY = hasher.hash(secrets.token_urlsafe(32))
COOKIE = "hub_session"
TTL = 8 * 3600
Role = Literal["viewer", "operator", "admin"]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def record(db, actor, action, outcome="success", detail=""):
    db.add(Audit(timestamp=int(time.time()), actor=actor, action=action,
                 outcome=outcome, detail=detail))


def revoke(db, username):
    db.execute(delete(LoginSession).where(LoginSession.username == username))


def public(account):
    return {"username": account.username, "role": account.role, "enabled": account.enabled}


def current(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with database.SessionLocal() as db:
            session = db.get(LoginSession, digest(token))
            if session and session.expires > time.time():
                user = db.get(Account, session.username)
                if user and user.enabled:
                    return public(user)
    raise HTTPException(401, "Sign in to continue.")


def require(*roles):
    def check(request: Request, user=Depends(current)):
        if user["role"] not in roles:
            with database.SessionLocal() as db:
                record(db, user["username"], "access", "denied", request.scope["route"].path)
                db.commit()
            raise HTTPException(403, "Your role does not allow this action.")
        # Only internal role dependencies carry the session reference. /me stays public fields only.
        return {**user, "session_digest": digest(request.cookies[COOKIE])}
    return check


admin = require("admin")
operator = require("admin", "operator")


def confirm_write(db, user, *roles):
    """Call under the SQLite writer lock, including after any slow network fetch."""
    account = db.get(Account, user["username"], populate_existing=True)
    if not account or not account.enabled or account.role not in roles:
        raise HTTPException(403, "Your access has changed. Nothing saved.")
    session = db.get(LoginSession, user["session_digest"], populate_existing=True)
    if not session or session.username != user["username"] or session.expires <= time.time():
        raise HTTPException(401, "Session expired. Nothing saved.")


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(max_length=256)


class Permissions(BaseModel):
    role: Role
    enabled: bool = True


class NewAccount(Permissions):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,40}$")
    password: SecretStr = Field(min_length=15, max_length=256)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db=Depends(get_db)):
    name = body.username.strip().lower()
    now = int(time.time())
    client = digest(request.client.host if request.client else "unknown")[:16]
    # Count failures across workers without storing raw addresses or unknown usernames.
    key = digest(name)[:16]
    failures = db.query(Audit).filter(
        Audit.action == "login", Audit.outcome == "failed", Audit.timestamp > now - 300)
    if (failures.filter(Audit.actor == "attempt:" + key).count() >= 5 or
            failures.filter(Audit.detail == client).count() >= 30):
        raise HTTPException(429, "Too many sign-in attempts. Try again in five minutes.")
    user = db.get(Account, name)
    encoded = user.password_hash if user else DUMMY
    db.rollback()
    try:
        verified = hasher.verify(encoded, body.password.get_secret_value())
    except VerifyMismatchError:
        verified = False
    db.execute(text("BEGIN IMMEDIATE"))
    user = db.get(Account, name)
    if not verified or not user or not user.enabled or user.password_hash != encoded:
        record(db, "attempt:" + key, "login", "failed", client)
        db.commit()
        raise HTTPException(401, "Invalid username or password.")
    token = secrets.token_urlsafe(32)
    old = request.cookies.get(COOKIE, "")
    db.execute(delete(LoginSession).where(or_(
        LoginSession.expires <= now, LoginSession.digest == digest(old))))
    db.add(LoginSession(digest=digest(token), username=name, expires=now + TTL))
    record(db, name, "login")
    result = public(user)
    db.commit()
    secure = os.getenv("APP_ENV") == "production" or request.url.scheme == "https" or request.url.hostname not in ("localhost", "127.0.0.1")
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, secure=secure, samesite="strict")
    return result


@router.get("/me")
def me(user=Depends(current)):
    return user


@router.post("/logout")
def logout(request: Request, response: Response, db=Depends(get_db)):
    token = digest(request.cookies.get(COOKIE, ""))
    session = db.get(LoginSession, token)
    if session:
        record(db, session.username, "logout")
        db.delete(session)
        db.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/accounts")
def accounts(user=Depends(admin), db=Depends(get_db)):
    return [public(a) for a in db.query(Account).order_by(Account.username)]


@router.post("/accounts")
def create_account(body: NewAccount, user=Depends(admin), db=Depends(get_db)):
    name = body.username.lower()
    encoded = hasher.hash(body.password.get_secret_value())
    db.execute(text("BEGIN IMMEDIATE"))
    confirm_write(db, user, "admin")
    if db.get(Account, name):
        raise HTTPException(409, "Username is already taken.")
    account = Account(username=name, password_hash=encoded, role=body.role, enabled=body.enabled)
    db.add(account)
    record(db, user["username"], "account created", detail=f"{name} · {body.role}")
    db.commit()
    return public(account)


@router.post("/accounts/{name}")
def change_access(name: str, body: Permissions, user=Depends(admin), db=Depends(get_db)):
    if name == user["username"]:
        raise HTTPException(409, "You cannot change your own access.")
    db.execute(text("BEGIN IMMEDIATE"))
    confirm_write(db, user, "admin")
    account = db.get(Account, name)
    if not account:
        raise HTTPException(404, "Unknown account.")
    before = f"{account.role} ({'enabled' if account.enabled else 'disabled'})"
    account.role, account.enabled = body.role, body.enabled
    revoke(db, name)
    after = f"{body.role} ({'enabled' if body.enabled else 'disabled'})"
    record(db, user["username"], "access changed", detail=f"{name} · {before} → {after}")
    db.commit()
    return public(account)


@router.get("/audit")
def history(before: int | None = Query(None, gt=0, lt=2**63), user=Depends(admin), db=Depends(get_db)):
    query = db.query(Audit)
    if before:
        query = query.filter(Audit.id < before)
    events = query.order_by(Audit.id.desc()).limit(51).all()
    return {"events": [dict(id=e.id, timestamp=e.timestamp, actor=e.actor, action=e.action,
                            outcome=e.outcome, detail="" if e.action == "login" else e.detail)
                       for e in events[:50]], "more": len(events) > 50}
