import os

from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import engine, get_db
import models
from logger import get_logger, get_recent_logs
from services import fetch_api_data_with_retry, upsert_users, parse_csv

models.Base.metadata.create_all(bind=engine)
logger = get_logger("main")
app = FastAPI(title="Multi-System Integration API")
DEFAULT_ORIGINS = ",".join(f"http://{host}:{port}" for host in ("localhost", "127.0.0.1")
                           for port in (5173, 4173))
app.add_middleware(
    CORSMiddleware,
    allow_origins=[s.strip() for s in os.getenv("ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",")],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
MAX_BYTES = 5 * 1024 * 1024


@app.get("/fetch-api-data")
def fetch_api_data_endpoint():
    return fetch_api_data_with_retry(raw=True)


def save(db, users, source):
    inserted, updated = upsert_users(db, users, source)
    unchanged = len(users) - inserted - updated
    return {
        "message": f"{source} processed: {inserted} inserted, {updated} updated, {unchanged} unchanged.",
        "records_inserted": inserted, "records_updated": updated, "records_unchanged": unchanged
    }


@app.post("/sync-data")
def sync_data(db: Session = Depends(get_db)):
    return save(db, fetch_api_data_with_retry(), "API")


def read_csv(file: UploadFile):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(400, "Expected a .csv file.")
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "CSV exceeds 5 MiB.")
    return parse_csv(content)


@app.post("/preview-csv")
def preview_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    users = read_csv(file)
    inserted, updated = upsert_users(db, users, "CSV", preview=True)
    return {"rows": users[:5], "total": len(users), "inserted": inserted,
            "updated": updated, "unchanged": len(users) - inserted - updated}


@app.post("/upload-csv")
def upload_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    return save(db, read_csv(file), "CSV")


@app.get("/logs")
def get_logs():
    return {"logs": get_recent_logs()}


@app.get("/get-merged-data")
def get_merged_data(db: Session = Depends(get_db)):
    warning = None
    try:
        live = fetch_api_data_with_retry()
    except HTTPException as exc:
        if exc.status_code != 502:
            raise
        live = []
        warning = "Live API unavailable. Showing saved records only."
    merged = {u["id"]: dict(u, source="API") for u in live}
    try:
        sync = db.get(models.SyncState, 1)
        for user in db.query(models.User).all():
            remote = merged.get(user.id)
            source = "Database"
            if remote:
                source = "Both"
                if (user.name, user.email) != (remote["name"], remote["email"]):
                    warning = "Some API records differ from saved values. Showing saved values for matching IDs."
            merged[user.id] = dict(id=user.id, name=user.name, email=user.email,
                                   domain=user.domain, source=source)
    except SQLAlchemyError:
        logger.error("Database read failed")
        raise HTTPException(500, "Error reading from database.") from None
    return {"data": [merged[key] for key in sorted(merged)], "warning": warning,
            "last_sync": sync.completed_at if sync else None, "api_available": bool(live)}
