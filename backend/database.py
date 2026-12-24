import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import declarative_base, sessionmaker

DB_PATH = Path(os.environ.get("DB_PATH", "integration_dashboard.db")).resolve()
engine = create_engine(URL.create("sqlite", database=str(DB_PATH)),
                       connect_args={"check_same_thread": False, "timeout": 15})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    with SessionLocal() as db:
        yield db
