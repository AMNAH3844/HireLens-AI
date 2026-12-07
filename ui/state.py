"""Session, login and shared sidebar for all Streamlit pages."""
import streamlit as st

from app.services.engine import get_scout
from app.services.user_service import authenticate, ensure_demo_user
from db.models.user import User
from db.session import init_db, session_scope


@st.cache_resource
def bootstrap() -> bool:
    """Create tables and the demo HR user once per server process."""
    init_db()
    with session_scope() as s:
        ensure_demo_user(s)
    return True


def login(email: str, password: str) -> bool:
    with session_scope() as s:
        user = authenticate(s, email, password)
        if user:
            st.session_state["user"] = {"user_id": user.user_id, "name": user.name, "email": user.email, "role": user.role}
            return True
    return False


def current_user() -> dict | None:
    return st.session_state.get("user")


def db_user(session) -> User:
    return session.get(User, current_user()["user_id"])


def engine_note() -> str:
    return get_scout()[1]


def require_login() -> dict:
    bootstrap()
    user = current_user()
    if not user:
        st.switch_page("Home.py")  # sign-in screen (no sidebar until signed in)
        st.stop()
    if goto := st.session_state.pop("_goto", None):  # a page change asked for from inside a pop-up (see go())
        st.switch_page(goto)
    return user


def go(page: str) -> None:
    """Open another page from inside a pop-up. Switching pages straight from a pop-up leaves the old page's cards
    stuck on screen, so we first close the pop-up with a normal rerun and switch on the next run."""
    st.session_state["_goto"] = page
    st.rerun()


def sidebar(user: dict) -> None:
    """Navigation: the half-circle wheel (see ui/wheel.py). Kept under this name so pages need no change."""
    import sys

    from ui.wheel import render_wheel

    render_wheel(sys._getframe(1).f_code.co_filename)


def flash(message: str, kind: str = "success") -> None:
    """Show a message after the next rerun."""
    st.session_state["_flash"] = (kind, message)


def show_flash() -> None:
    item = st.session_state.pop("_flash", None)
    if item:
        kind, message = item
        {"success": st.success, "error": st.error, "warning": st.warning, "info": st.info}.get(kind, st.info)(message)
