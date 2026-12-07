"""Sign-in screen: frosted-glass card over a watery gradient, with a magnifying-glass scene.

No sidebar, no toolbar - those only appear after sign-in. Palette: sand, mauve, plum, deep teal,
green, sage, plus maroon (#7A1F3D family) for the button, heading and handle.
"""
from ui.theme import _h

MAROON = "#7A1F3D"
MAROON_DARK = "#5A1230"

LOGIN_CSS = """
/* ---- no sidebar / toolbar before sign-in ---- */
[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],[data-testid="collapsedControl"],
[data-testid="stSidebarNav"],[data-testid="stToolbar"],[data-testid="stDecoration"]{display:none!important}

/* ---- page: rose and sand water on the left, deep teal on the right ---- */
.stApp{
  background:
    radial-gradient(700px 420px at 12% 18%, rgba(255,255,255,.45), transparent 62%),
    radial-gradient(640px 460px at 40% 100%, rgba(223,190,139,.45), transparent 62%),
    linear-gradient(100deg,#B98791 0%,#E6CDC9 30%,#F4E7D3 50%,#4C7F78 76%,#072D33 100%) !important;
  background-attachment:fixed !important}
.block-container{max-width:1020px!important;padding-top:9vh!important}

/* ---- glass card ---- */
.st-key-login_card{
  position:relative;z-index:3;
  background:linear-gradient(145deg,rgba(255,255,255,.52),rgba(255,255,255,.26));
  backdrop-filter:blur(20px) saturate(150%);-webkit-backdrop-filter:blur(20px) saturate(150%);
  border:1px solid rgba(255,255,255,.65);border-radius:28px;padding:2.3rem 2.3rem 1.5rem;
  box-shadow:0 28px 64px rgba(51,9,27,.24), inset 0 1px 0 rgba(255,255,255,.8)}
.hl-lg-brand{display:flex;align-items:center;gap:10px;margin-bottom:.9rem}
.hl-lg-brand .logo{width:34px;height:34px;border-radius:50%;
  background:linear-gradient(135deg,#7A1F3D,#33091B);display:flex;align-items:center;justify-content:center;
  box-shadow:0 6px 14px rgba(90,18,48,.35)}
.hl-lg-brand b{font-family:Georgia,serif;font-size:1.05rem;color:#33091B;letter-spacing:.01em}
.hl-lg-title{font-family:Georgia,'Times New Roman',serif;font-size:2.15rem;line-height:1.1;color:#7A1F3D;margin:.2rem 0 .35rem;font-weight:700}
.hl-lg-sub{color:#4A2A36;font-size:.93rem;margin:0 0 1.2rem;line-height:1.45}

/* underline-style inputs */
.st-key-login_card [data-testid="stForm"]{border:none!important;padding:0!important;background:transparent!important}
.st-key-login_card [data-baseweb="input"],.st-key-login_card [data-baseweb="base-input"]{
  background:transparent!important;border:none!important;border-radius:0!important;box-shadow:none!important}
.st-key-login_card [data-baseweb="input"]{border-bottom:1.6px solid #33091B!important}
.st-key-login_card [data-baseweb="input"]:focus-within{border-bottom-color:#7A1F3D!important;
  box-shadow:0 8px 14px -10px rgba(122,31,61,.55)!important}
.st-key-login_card input{background:transparent!important;color:#33091B!important;padding-left:2px!important}
.st-key-login_card input::placeholder{color:rgba(51,9,27,.45)}
.st-key-login_card [data-baseweb="input"] button{background:transparent!important;color:#7A1F3D!important}
.st-key-login_card label p{color:#33091B!important;font-weight:600;font-size:.86rem;letter-spacing:.02em}

/* maroon pill button */
.st-key-login_card .stFormSubmitButton>button{
  width:100%;border-radius:999px!important;border:none!important;padding:.72rem 1rem!important;margin-top:.5rem;
  background:linear-gradient(180deg,#8E2A4A 0%,#5A1230 100%)!important;color:#FAF5EC!important;
  font-weight:700;letter-spacing:.03em;box-shadow:0 12px 24px rgba(90,18,48,.38), inset 0 1px 0 rgba(255,255,255,.25)}
.st-key-login_card .stFormSubmitButton>button:hover{
  background:linear-gradient(180deg,#A0325A 0%,#6B1638 100%)!important;color:#fff!important;
  box-shadow:0 16px 30px rgba(90,18,48,.45), inset 0 1px 0 rgba(255,255,255,.3);transform:translateY(-1px)}

/* demo login */
.st-key-login_card [data-testid="stExpander"]{border:1px solid rgba(51,9,27,.18)!important;border-radius:16px!important;
  background:rgba(255,255,255,.35)!important;margin-top:.9rem}
.st-key-login_card [data-testid="stExpander"] summary p{color:#5A1230;font-weight:600;font-size:.86rem}

/* ---- simple illustration panel ---- */
.st-key-login_art{
  margin-left:-40px;
  position:relative;
  z-index:1;
}
.hl-lg-art{
  min-height:480px;
  display:flex;
  flex-direction:column;
  align-items:center;
  justify-content:center;
  padding:2rem;
  border-radius:24px;
  background:#0A353A;
  overflow:hidden;
}
.hl-lg-art svg{
  width:100%;
  max-width:340px;
  height:auto;
  position:relative;
}
.hl-lg-art .cap{
  color:#F6E8CC;
  font-family:Georgia,serif;
  font-size:1rem;
  text-align:center;
  margin-top:1rem;
}
.hl-lg-art .cap small{
  display:block;
  color:#C4D8CF;
  font-family:inherit;
  font-size:.82rem;
  margin-top:5px;
}
@media (max-width:860px){
  .st-key-login_art{display:none}
  .block-container{padding-top:5vh!important}
}
"""

MAGNIFIER_SVG = _h("""
<svg viewBox="0 0 360 340" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Magnifying glass over a resume">
  <!-- Simple resume sheet -->
  <rect x="91" y="55" width="148" height="205" rx="12" fill="#F6E8CC"/>
  <circle cx="124" cy="91" r="13" fill="#9ABCAB"/>
  <path d="M115 96 Q124 84 133 96" fill="#3A7564"/>
  <rect x="148" y="82" width="67" height="7" rx="3.5" fill="#7A1F3D" opacity=".85"/>
  <rect x="148" y="96" width="48" height="6" rx="3" fill="#8F5C64" opacity=".7"/>
  <rect x="111" y="126" width="108" height="6" rx="3" fill="#B9A99A"/>
  <rect x="111" y="143" width="108" height="6" rx="3" fill="#B9A99A"/>
  <rect x="111" y="166" width="108" height="9" rx="4.5" fill="#D5E2D9"/>
  <rect x="111" y="166" width="76" height="9" rx="4.5" fill="#548879"/>
  <rect x="111" y="187" width="108" height="9" rx="4.5" fill="#E8CDD4"/>
  <rect x="111" y="187" width="55" height="9" rx="4.5" fill="#7A1F3D"/>

  <!-- Magnifying glass handle and frame -->
  <line x1="220" y1="220" x2="292" y2="292" stroke="#7A1F3D" stroke-width="25" stroke-linecap="round"/>
  <line x1="220" y1="220" x2="292" y2="292" stroke="#A94B69" stroke-width="7" stroke-linecap="round" opacity=".65"/>
  <circle cx="177" cy="157" r="91" fill="#DCEBE3" fill-opacity=".12" stroke="#DFBE8B" stroke-width="14"/>
  <path d="M119 98 A80 80 0 0 1 173 78" fill="none" stroke="#FFF8E9" stroke-width="5" stroke-linecap="round" opacity=".7"/>
</svg>
""")


def art_html() -> str:
    return (
        f'<div class="hl-lg-art">{MAGNIFIER_SVG}'
        '<div class="cap">Every score comes with evidence<small>A human approves every step</small></div></div>'
    )


def brand_html() -> str:
    logo = (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#F6E8CC" stroke-width="2.4" stroke-linecap="round">'
        '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/></svg>'
    )
    return f'<div class="hl-lg-brand"><span class="logo">{logo}</span><b>HireLens-AI</b></div>'


def render_login() -> None:
    """Draw the sign-in screen. Returns normally on success (caller reruns); the caller stops otherwise."""
    import streamlit as st

    from app.core.config import get_settings
    from ui import state

    st.markdown(f"<style>{LOGIN_CSS}</style>", unsafe_allow_html=True)
    left, right = st.columns([1.1, 1], gap="small", vertical_alignment="center")
    with left:
        with st.container(key="login_card"):
            st.markdown(
                brand_html()
                + '<div class="hl-lg-title">Welcome back</div>'
                + '<div class="hl-lg-sub">Explainable AI hiring support. Sign in to review candidates.</div>',
                unsafe_allow_html=True,
            )
            with st.form("login", border=False):
                email = st.text_input("Username or email", placeholder="admin")
                password = st.text_input("Password", type="password", placeholder="Your password")
                go = st.form_submit_button("Sign in", type="primary")
            if go:
                if state.login(email, password):
                    st.rerun()
                else:
                    st.error("Username or password is not correct.")
            with st.expander("Demo login (prototype only)"):
                s = get_settings()
                st.code(f"Username: {s.demo_hr_email}\nPassword: {s.demo_hr_password}")
                st.caption("Use synthetic resumes only. Change these in .env.")
    with right:
        with st.container(key="login_art"):
            st.markdown(art_html(), unsafe_allow_html=True)
