from sqlalchemy import Boolean, Column, Integer, String
from database import Base

class User(Base):
    # user model
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    email = Column(String, unique=True, index=True)
    domain = Column(String, index=True)



class ImportSource(Base):
    """Separate table keeps pre-existing users intact during upgrades."""
    __tablename__ = "import_sources"

    user_id = Column(Integer, primary_key=True)
    source = Column(String, nullable=False)


class SyncState(Base):
    __tablename__ = "sync_state"

    id = Column(Integer, primary_key=True)
    completed_at = Column(String, nullable=False)


class Account(Base):
    __tablename__ = "accounts"

    username = Column(String, primary_key=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)


class LoginSession(Base):
    __tablename__ = "login_sessions"

    digest = Column(String, primary_key=True)
    username = Column(String, nullable=False, index=True)
    expires = Column(Integer, nullable=False, index=True)


class Audit(Base):
    __tablename__ = "audit_history"

    id = Column(Integer, primary_key=True)
    timestamp = Column(Integer, nullable=False, index=True)
    actor = Column(String, nullable=False)
    action = Column(String, nullable=False)
    outcome = Column(String, nullable=False)
    detail = Column(String, nullable=False)


class Schedule(Base):
    __tablename__ = "sync_schedule"

    id = Column(Integer, primary_key=True)
    minutes = Column(Integer, default=0, nullable=False)
    next_run = Column(Integer)
    lease = Column(String)
    lease_until = Column(Integer)
