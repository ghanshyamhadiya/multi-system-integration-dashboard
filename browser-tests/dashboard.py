"""Run the compiled UI against a temporary production-mode HTTPS instance."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def certificate(folder):
    # Used exclusively by the loopback test server.
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
            .sign(key, hashes.SHA256()))
    (folder / "test.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / "test.key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def run(folder, sock):
    origin = f"https://localhost:{sock.getsockname()[1]}"
    os.environ.update(APP_ENV="production", PUBLIC_ORIGIN=origin,
                      DIST_DIR=str(ROOT / "frontend/dist"), DB_PATH=str(folder / "test.db"))
    import main
    import schedule
    import auth
    import database
    import models

    password = secrets.token_urlsafe(24)
    with database.SessionLocal() as db:
        db.add(models.Account(username="owner", role="admin", password_hash=auth.hasher.hash(password)))
        db.commit()

    def fixture():
        if (folder / "offline").exists():
            raise HTTPException(502, "Upstream unavailable")
        return [dict(id=1, name="Ada", email="a@example.org", domain="example.org")]

    main.fetch_api_data_with_retry = schedule.fetch_api_data_with_retry = fixture
    certificate(folder)
    server = uvicorn.Server(uvicorn.Config(
        main.app, ssl_certfile=str(folder / "test.crt"), ssl_keyfile=str(folder / "test.key"),
        log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(.05)
        if not server.started:
            raise RuntimeError("Test server failed to start")
        env = dict(os.environ, TEST_ORIGIN=origin, TEST_PASSWORD=password, TEST_FOLDER=str(folder))
        subprocess.run(["node", "browser-tests/dashboard.cjs"], cwd=ROOT, env=env,
                       check=True, timeout=180)
    finally:
        server.should_exit = True
        thread.join(10)
        main.engine.dispose()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        run(Path(directory), listener)
