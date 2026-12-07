"""Half-circle wheel navigation (replaces the native sidebar once signed in).

A sea-green ring with a maroon rim sits on the left edge of the screen. Each page is a round icon on
the ring; on hover the icon grows into a pill showing its name (and the agent that owns the page).
Links are real st.page_link elements, so the session (login) is kept when you move between pages.
Below 900px wide the normal Streamlit sidebar is used instead.
"""
import math
import sys
from urllib.parse import quote

R_OUT = 230      # outer radius of the ring
R_IN = 112       # inner hole
R_ICON = 177     # icons sit on this radius
BUB = 42         # icon bubble size
STEP = 15        # degrees between icons

# (page file, hover label, material icon)
ITEMS = [
    ("Home.py", "Home", ":material/home:"),
    ("pages/1_Requisitions.py", "Job descriptions · Scout", ":material/edit_note:"),
    ("pages/2_Resume_Review.py", "Resume review · Scout", ":material/person_search:"),
    ("pages/3_Screening_Questions.py", "Screening questions · Echo", ":material/quiz:"),
    ("pages/3_Screening_Review.py", "Calling agent · Echo", ":material/call:"),
    ("pages/4_Scheduling.py", "Scheduling · Cal", ":material/event_available:"),
    ("pages/5_Replies.py", "Email replies", ":material/mark_email_unread:"),
    ("pages/5_Dashboard.py", "Dashboard", ":material/monitoring:"),
    ("pages/6_Audit_Log.py", "Audit log", ":material/history:"),
]


def _angles(n: int) -> list[float]:
    half = STEP * (n - 1) / 2
    return [-half + STEP * i for i in range(n)]


def _hole_svg() -> str:
    """Logo shown in the middle of the wheel (only its right half is on screen)."""
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' width='224' height='224' viewBox='0 0 224 224'>"
        "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='#9A2A4C'/>"
        "<stop offset='1' stop-color='#4A0E26'/></linearGradient></defs>"
        "<circle cx='158' cy='92' r='25' fill='url(#g)'/>"
        "<g fill='none' stroke='#F6E8CC' stroke-width='3.2' stroke-linecap='round'>"
        "<circle cx='154' cy='88' r='9'/><path d='M161 95 L170 104'/></g>"
        "<text x='158' y='142' text-anchor='middle' font-family='Georgia,serif' font-size='16' font-weight='700' fill='#33091B'>HireLens</text>"
        "<text x='158' y='160' text-anchor='middle' font-family='Georgia,serif' font-size='11' letter-spacing='4' fill='#7A1F3D'>AI</text>"
        "</svg>"
    )
    return "url(\"data:image/svg+xml;utf8," + quote(svg, safe="/:=' ") + "\")"


def _wave_svg() -> str:
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' width='1440' height='240' viewBox='0 0 1440 240' preserveAspectRatio='none'>"
        "<path d='M0 150 C 220 90 420 210 700 150 C 980 90 1180 200 1440 130 L1440 240 L0 240Z' fill='%239ABCAB' fill-opacity='.20'/>"
        "<path d='M0 190 C 260 140 480 240 760 190 C 1040 140 1220 230 1440 180 L1440 240 L0 240Z' fill='%233A7564' fill-opacity='.10'/>"
        "<path d='M0 218 C 300 190 520 244 820 214 C 1100 186 1260 236 1440 208 L1440 240 L0 240Z' fill='%237A1F3D' fill-opacity='.07'/>"
        "</svg>"
    )
    return f'url("data:image/svg+xml;utf8,{svg}")'


def wheel_css(active_index: int | None) -> str:
    angles = _angles(len(ITEMS) + 1)
    pos = []
    for i, a in enumerate(angles, start=1):
        x = R_ICON * math.cos(math.radians(a)) - BUB / 2
        y = R_ICON * math.sin(math.radians(a)) - BUB / 2
        pos.append(f".st-key-wheel>div:nth-child({i}){{left:{x:.1f}px;top:{y:.1f}px}}")
    active = ""
    if active_index:
        active = (
            f".st-key-wheel>div:nth-child({active_index}) a{{background:linear-gradient(145deg,#9A2A4C,#5A1230)!important;"
            f"color:#FAF5EC!important;border-color:#DFBE8B!important;box-shadow:0 6px 16px rgba(90,18,48,.5)!important}}"
            f".st-key-wheel>div:nth-child({active_index}) a p{{color:#FAF5EC!important}}"
        )
    return f"""
/* ---------- hide the normal sidebar on large screens; the wheel replaces it ---------- */
@media (min-width:901px){{
  [data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],[data-testid="collapsedControl"]{{display:none!important}}
  [data-testid="stMain"],section.main{{padding-left:{R_OUT + 14}px}}
}}
@media (max-width:900px){{.st-key-wheel{{display:none!important}}}}
.block-container{{max-width:1180px;margin-left:auto;margin-right:auto}}

/* ---------- less empty background: sonar ripples from the wheel, soft water at the bottom ---------- */
.stApp{{
  background:
    {_wave_svg()} bottom/100% 240px no-repeat,
    repeating-radial-gradient(circle at 0% 50%, transparent 0, transparent 118px, rgba(58,117,100,.085) 119px, transparent 121px),
    radial-gradient(1000px 520px at 8% -8%, rgba(154,188,171,.42), transparent 62%),
    radial-gradient(900px 520px at 100% 2%, rgba(223,190,139,.30), transparent 58%),
    radial-gradient(800px 560px at 92% 100%, rgba(122,31,61,.13), transparent 62%),
    radial-gradient(700px 500px at 0% 100%, rgba(58,117,100,.14), transparent 60%),
    #FAF5EC !important;
  background-attachment:fixed !important}}

/* ---------- the wheel ---------- */
.st-key-wheel{{position:fixed!important;left:0;top:50%;width:0;height:0;display:block!important;z-index:100}}
.st-key-wheel:before{{content:"";position:absolute;left:-{R_OUT}px;top:-{R_OUT}px;width:{2 * R_OUT}px;height:{2 * R_OUT}px;border-radius:50%;
  background:
    conic-gradient(from 200deg at 50% 50%, rgba(255,255,255,.14), rgba(255,255,255,0) 22%, rgba(255,255,255,.10) 55%, rgba(255,255,255,0) 80%),
    radial-gradient(circle at 50% 50%, #0F4F4D 0, #2C6E5F 52%, #3A7564 100%);
  box-shadow:0 0 0 7px #7A1F3D, 0 0 0 10px rgba(223,190,139,.6), 0 24px 60px rgba(7,45,51,.38);z-index:0}}
.st-key-wheel:after{{content:"";position:absolute;left:-{R_IN}px;top:-{R_IN}px;width:{2 * R_IN}px;height:{2 * R_IN}px;border-radius:50%;
  background:{_hole_svg()} center/{R_IN * 2}px no-repeat, linear-gradient(160deg,#FFFDF7,#F3EBDB);
  box-shadow:0 0 0 4px #DFBE8B, 0 0 0 6px rgba(122,31,61,.55), inset 0 6px 18px rgba(7,45,51,.18);z-index:1}}
.st-key-wheel>div{{position:absolute!important;width:auto!important;height:{BUB}px;z-index:3}}
.st-key-wheel>div:hover{{z-index:30}}
{chr(10).join(pos)}

/* icon bubble -> pill on hover */
.st-key-wheel a,.st-key-wheel .stButton>button{{
  display:flex!important;align-items:center;justify-content:flex-start;gap:0!important;
  width:{BUB}px;height:{BUB}px;min-height:{BUB}px;padding:0!important;overflow:hidden;border-radius:999px!important;
  background:rgba(250,245,236,.16)!important;border:1.5px solid rgba(223,190,139,.55)!important;color:#F6E8CC!important;
  text-decoration:none!important;box-shadow:none;backdrop-filter:blur(4px);
  transition:width .30s cubic-bezier(.2,.8,.2,1), background .2s ease, color .2s ease, box-shadow .2s ease}}
.st-key-wheel a>*:first-child,.st-key-wheel .stButton>button [data-testid="stIconMaterial"]{{
  flex:0 0 {BUB - 3}px;width:{BUB - 3}px;height:{BUB - 3}px;display:flex;align-items:center;justify-content:center;margin:0!important;
  font-size:21px!important}}
.st-key-wheel .stButton>button>div{{display:flex;align-items:center;gap:0!important;margin:0!important;width:max-content}}
/* icons: always white */
.st-key-wheel a>*:first-child,.st-key-wheel a>*:first-child *,.st-key-wheel [data-testid="stIconMaterial"]{{
  color:#FFFFFF!important;fill:#FFFFFF!important}}
.st-key-wheel a p,.st-key-wheel .stButton>button p{{margin:0!important;white-space:nowrap;padding:0 20px 0 4px;
  font-weight:700;font-size:.9rem;color:#33091B!important;opacity:0;transition:opacity .2s ease .06s}}
.st-key-wheel a:hover,.st-key-wheel .stButton>button:hover{{width:272px;background:#FAF5EC!important;color:#7A1F3D!important;
  border-color:#FAF5EC!important;box-shadow:0 10px 26px rgba(7,45,51,.4)!important}}
.st-key-wheel a:hover p,.st-key-wheel .stButton>button:hover p{{opacity:1}}
.st-key-wheel a:hover>*:first-child,.st-key-wheel .stButton>button:hover [data-testid="stIconMaterial"]{{
  background:linear-gradient(145deg,#9A2A4C,#5A1230);border-radius:50%}}
{active}
"""


def render_wheel(caller_file: str | None = None) -> None:
    import streamlit as st

    page = (caller_file or sys._getframe(1).f_code.co_filename).replace("\\", "/").split("/")[-1]
    active = next((i for i, (path, _, _) in enumerate(ITEMS, start=1) if path.endswith(page)), None)
    st.markdown(f"<style>{wheel_css(active)}</style>", unsafe_allow_html=True)
    with st.container(key="wheel"):
        for path, label, icon in ITEMS:
            st.page_link(path, label=label, icon=icon)
        if st.button("Sign out", icon=":material/logout:", key="signout"):
            st.session_state.clear()
            st.rerun()
