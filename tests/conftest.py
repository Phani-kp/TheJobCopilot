import os
import sys
import tempfile
from pathlib import Path

# Isolate tests from your real data BEFORE the app modules are imported.
_TMP = tempfile.mkdtemp(prefix="jobpilot-tests-")
os.environ["JOBPILOT_DATA_DIR"] = _TMP
os.environ["JOBPILOT_DATABASE_URL"] = "sqlite:///:memory:"
os.environ["JOBPILOT_ENABLE_SCHEDULER"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402


@pytest.fixture()
def db():
    from app.db import Base
    from app import models  # noqa: F401
    from app.services.seed import seed_defaults

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    seed_defaults(session)
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
