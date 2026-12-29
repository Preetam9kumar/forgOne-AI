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


def _ensure_schema_upgrades() -> None:
    """Safe, idempotent schema upgrade for existing databases created before
    snapshot versioning added `run_id` columns or `embedding` column."""
    inspector = inspect(engine)
    target_tables = ("requirements", "supplier_facts", "quotations", "evidence_chunks")
    with engine.begin() as conn:
        for table in target_tables:
            if not inspector.has_table(table):
                continue
            cols = {c["name"] for c in inspector.get_columns(table)}
            if "run_id" not in cols:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN run_id VARCHAR"))
        if inspector.has_table("evidence_chunks"):
            ev_cols = {c["name"] for c in inspector.get_columns("evidence_chunks")}
            if "embedding" not in ev_cols:
                col_type = "JSONB" if not _is_sqlite else "JSON"
                conn.execute(text(f"ALTER TABLE evidence_chunks ADD COLUMN embedding {col_type}"))


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_schema_upgrades()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
