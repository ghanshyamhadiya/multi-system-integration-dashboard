from sqlalchemy import Column, Integer, String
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
