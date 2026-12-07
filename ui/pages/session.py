"""Engine and session factory. Settings come from app.core.config (.env aware)."""
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings

DATABASE_URL = get_settings().database_url

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    import db.models  # noqa: F401  (register all models)
    from db.base import Base

    Base.metadata.create_all(engine)
    _add_missing_columns(Base)


def _add_missing_columns(base, eng=None) -> None:
    """create_all never alters an existing table. When we add a column to a model, add it to an older database
    file too (nullable, so existing rows are fine) instead of making the user delete their data."""
    from sqlalchemy import inspect, text

    eng = eng or engine
    insp = inspect(eng)
    for table in base.metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name not in have:
                ddl = col.type.compile(dialect=eng.dialect)
                with eng.begin() as conn:
                    conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl}'))


@contextmanager
def session_scope():
    """Commit on success, roll back on error."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session():
    """FastAPI dependency (used when the REST API is added)."""
    with session_scope() as session:
        yield session
