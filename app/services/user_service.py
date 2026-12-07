"""Users and the demo login (demo credentials are documented in the README; change them in .env)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from db.models.user import User
from workflow.states import Role


LEGACY_DEMO_EMAIL = "hr@hirelens.demo"


def ensure_demo_user(session: Session) -> User:
    s = get_settings()
    demo_email = s.demo_hr_email.strip().lower()
    user = session.scalars(select(User).where(User.email == demo_email)).first()
    if user is None:
        # a database made with the old demo login (hr@hirelens.demo): switch that account to the new login, keep all its history
        old = session.scalars(select(User).where(User.email == LEGACY_DEMO_EMAIL)).first()
        if old is not None:
            old.email, old.password_hash = demo_email, hash_password(s.demo_hr_password)
            session.flush()
            return old
    if user is None:
        user = User(
            name="Demo HR Recruiter", email=demo_email, role=Role.RECRUITER.value,
            password_hash=hash_password(s.demo_hr_password),
        )
        session.add(user)
        session.flush()
    return user


def authenticate(session: Session, email: str, password: str) -> User | None:
    user = session.scalars(select(User).where(User.email == email.strip().lower())).first()
    if user and user.is_active and verify_password(password, user.password_hash):
        return user
    return None
