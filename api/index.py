import os
import shutil
import sys

# Vercel function bundles are read-only; SQLite needs a writable location.
# Copy the committed demo DB into /tmp once per cold start so forecast
# writes (and any other commits) don't fail with a readonly database.
BUNDLE_DB = os.path.join(os.path.dirname(__file__), "..", "backend", "dharanetra_demo.db")
if os.environ.get("DATABASE_URL", "").startswith("sqlite:///./dharanetra_demo.db") and os.path.exists(BUNDLE_DB):
    tmp_db = "/tmp/dharanetra_demo.db"
    if not os.path.exists(tmp_db):
        shutil.copyfile(BUNDLE_DB, tmp_db)
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_db}"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.main import app  # noqa: E402