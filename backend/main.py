import os
from urllib.parse import urlsplit
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import migrate

from fastapi import Request, FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import engine, get_db
import models
import auth
import schedule
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from logger import get_logger, get_recent_logs
from services import fetch_api_data_with_retry, upsert_users, parse_csv

production = os.getenv("APP_ENV", "development") == "production"
origin = os.getenv("PUBLIC_ORIGIN", "").rstrip("/")
host = urlsplit(origin)
if production and (host.scheme != "https" or not host.hostname or host.username or
                   host.path or host.query or host.fragment or "*" in origin):
    raise RuntimeError("Production requires an exact HTTPS PUBLIC_ORIGIN")
migrate.upgrade(engine)
logger = get_logger("main")
app = FastAPI(title="Multi-System Integration API", lifespan=schedule.lifespan,
              openapi_url=None if production else "/openapi.json")
app.include_router(auth.router)
app.include_router(schedule.router)
DEFAULT_ORIGINS = ",".join(f"http://{host}:{port}" for host in ("localhost", "127.0.0.1")
                           for port in (5173, 4173))
origins = [s.strip() for s in os.getenv("ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",")]
if production:
    origins = [origin]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host.hostname, "127.0.0.1"])
if "*" in origins:
    raise RuntimeError("Specify exact ALLOWED_ORIGINS for credentialed requests.")


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if request.headers.get("x-hub-request") != "1" or (
            origin and origin not in origins and (production or origin != str(request.base_url).rstrip("/"))
        ):
            return JSONResponse({"detail": "Request verification failed."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'; img-src 'self' data:")
    return response


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    # Never echo submitted credentials in validation errors.
    return JSONResponse({"detail": "Check the supplied fields."}, status_code=422)


app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Hub-Request"],
)
MAX_BYTES = 5 * 1024 * 1024


@app.get("/fetch-api-data")
def fetch_api_data_endpoint(user=Depends(auth.operator)):
    return fetch_api_data_with_retry(raw=True)


def summary(source, counts):
    inserted, updated, unchanged = counts
    return {
        "message": f"{source} processed: {inserted} inserted, {updated} updated, {unchanged} unchanged.",
        "records_inserted": inserted, "records_updated": updated, "records_unchanged": unchanged
    }


@app.post("/sync-data")
def sync_data(user=Depends(auth.operator), db: Session = Depends(get_db)):
    return summary("API", schedule.synchronize(db, user["username"], principal=user))


def read_csv(file: UploadFile):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(400, "Expected a .csv file.")
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "CSV exceeds 5 MiB.")
    return parse_csv(content)


def import_csv(file, db, user, preview):
    actor = user["username"]
    action = "CSV preview" if preview else "CSV import"
    try:
        users = read_csv(file)
        counts = upsert_users(db, users, "CSV", preview=preview, actor=actor, action=action, principal=user)
        if not preview:
            return summary("CSV", counts)
        inserted, updated, unchanged = counts
        return {"rows": users[:5], "total": len(users), "inserted": inserted,
                "updated": updated, "unchanged": unchanged}
    except HTTPException as exc:
        db.rollback()
        auth.record(db, actor, action, "failed", f"HTTP {exc.status_code}")
        db.commit()
        raise


@app.post("/preview-csv")
def preview_csv(user=Depends(auth.operator), file: UploadFile = File(...), db=Depends(get_db)):
    return import_csv(file, db, user, True)


@app.post("/upload-csv")
def upload_csv(user=Depends(auth.operator), file: UploadFile = File(...), db=Depends(get_db)):
    return import_csv(file, db, user, False)


@app.get("/logs")
def get_logs(user=Depends(auth.admin)):
    return {"logs": get_recent_logs()}


@app.get("/get-merged-data")
def get_merged_data(user=Depends(auth.current), db: Session = Depends(get_db)):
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


@app.get("/health/live", include_in_schema=False)
def live():
    return {"status": "ok"}


@app.get("/health/ready", include_in_schema=False)
def ready():
    try:
        with engine.connect() as conn:
            if conn.exec_driver_sql("PRAGMA user_version").scalar_one() != len(migrate.VERSIONS):
                raise HTTPException(503, "Schema unavailable")
            migrate.validate(conn)
    except (SQLAlchemyError, RuntimeError):
        raise HTTPException(503, "Storage unavailable") from None
    return {"status": "ready"}


if os.getenv("DIST_DIR"):
    app.mount("/", StaticFiles(directory=os.environ["DIST_DIR"], html=True), name="dashboard")
