from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.models import Base

_db_url = settings.database_url
if _db_url.startswith("postgres://"):
    _db_url = _db_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif _db_url.startswith("postgresql://"):
    _db_url = _db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

_is_sqlite = _db_url.startswith("sqlite")
connect_args = {"check_same_thread": False} if _is_sqlite else {}
engine_kwargs = {"connect_args": connect_args}
if not _is_sqlite:
    engine_kwargs["pool_pre_ping"] = True

engine = create_engine(_db_url, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _ensure_run_id_columns() -> None:
    """Safe, idempotent schema upgrade for existing databases created before
    snapshot versioning added `run_id` columns."""
    inspector = inspect(engine)
    target_tables = ("requirements", "supplier_facts", "quotations", "evidence_chunks")
    with engine.begin() as conn:
        for table in target_tables:
            if not inspector.has_table(table):
                continue
            cols = {c["name"] for c in inspector.get_columns(table)}
            if "run_id" not in cols:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN run_id VARCHAR"))


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_run_id_columns()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
