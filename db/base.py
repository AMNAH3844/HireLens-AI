"""SQLAlchemy declarative base and shared helpers."""
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def new_id(prefix: str) -> str:
    """Readable unique id, e.g. cand_3f2a9c1b7d4e."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
