"""HireLens-AI visual theme: palette, CSS and small HTML components.

Palette (from the project colour board):
  sand #DFBE8B | mauve #8F5C64 | plum #33091B | deep teal #072D33 | green #3A7564 | sage #9ABCAB
  maroon #7A1F3D (accent for primary buttons and headings)
Derived tints (not on the board): cream #FAF5EC (page), #F3EBDB (inputs), error red #B3412F.
Components return single-line HTML (Markdown treats blank lines / indentation as code blocks).
"""
import html
import re

PALETTE = {
    "sand": "#DFBE8B", "mauve": "#8F5C64", "plum": "#33091B", "deep_teal": "#072D33",
    "green": "#3A7564", "sage": "#9ABCAB", "maroon": "#7A1F3D", "cream": "#FAF5EC", "cream_dark": "#F3EBDB", "error": "#B3412F",
}
AGENTS = {
    "scout": {"name": "Scout-agent1", "role": "Resume scoring & candidate profiles", "accent": "#3A7564", "tint": "#DCEBE3", "n": "1"},
    "echo": {"name": "Echo-agent2", "role": "Screening calls", "accent": "#8F5C64", "tint": "#EFDDE0", "n": "2"},
    "cal": {"name": "Cal-agent3", "role": "Interview scheduling & invitations", "accent": "#DFBE8B", "tint": "#F6E8CC", "n": "3"},
}

STATUS_STYLE = {  # status value -> (background, text colour)
    "resume_received": ("#F1E3C6", "#33091B"),
    "needs_manual_review": ("#F4DCD6", "#B3412F"),
    "scored_hr_review": ("#DCEBE3", "#1F4D40"),
    "approved_for_screening": ("#3A7564", "#FFFFFF"),
    "screening_pending": ("#E9D5D8", "#6E3F48"),
    "screening_completed_hr_review": ("#E9D5D8", "#6E3F48"),
    "approved_for_interview": ("#8F5C64", "#FFFFFF"),
    "interview_proposed": ("#DFBE8B", "#33091B"),
    "interview_scheduled": ("#072D33", "#FFFFFF"),
    "closed": ("#E4DED2", "#6B6358"),
}

CSS = """
/* ---------- page: soft agate-like washes of sage, sand and mauve on cream ---------- */
.stApp{
  background:
    radial-gradient(1100px 560px at 8% -8%, rgba(154,188,171,.42), transparent 62%),
    radial-gradient(900px 520px at 100% 2%, rgba(223,190,139,.30), transparent 58%),
    radial-gradient(900px 640px at 85% 105%, rgba(143,92,100,.13), transparent 62%),
    radial-gradient(700px 500px at 0% 100%, rgba(58,117,100,.14), transparent 60%),
    #FAF5EC;
  background-attachment:fixed}
.block-container{padding-top:2rem;max-width:1180px}
h1,h2,h3{font-family:Georgia,'Times New Roman',serif;color:#33091B;letter-spacing:-.01em}
[data-testid="stHeader"]{background:transparent}

/* ---------- sidebar: deep water ---------- */
[data-testid="stSidebar"]{background:linear-gradient(185deg,#072D33 0%,#0A3C43 55%,#0F4F4D 100%);
  box-shadow:inset -3px 0 0 #DFBE8B, 6px 0 28px rgba(7,45,51,.18)}
[data-testid="stSidebar"] h1,[data-testid="stSidebar"] h2,[data-testid="stSidebar"] h3{color:#FAF5EC}
[data-testid="stSidebar"] .stCaption,[data-testid="stSidebar"] small{color:#9ABCAB}

/* ---------- buttons: one green family, soft glow ---------- */
.stButton>button,.stFormSubmitButton>button,.stDownloadButton>button,.stLinkButton>a{
  border-radius:12px;border:1.5px solid #3A7564;background:rgba(255,255,255,.72);color:#2E6150;font-weight:600;
  padding:.45rem 1.15rem;backdrop-filter:blur(6px);transition:all .18s ease}
.stButton>button:hover,.stFormSubmitButton>button:hover{background:rgba(220,235,227,.9);border-color:#3A7564;color:#072D33;
  box-shadow:0 6px 16px rgba(58,117,100,.18)}
.stButton>button[kind="primary"],.stFormSubmitButton>button[kind="primaryFormSubmit"],
button[data-testid="stBaseButton-primary"],button[data-testid="stBaseButton-primaryFormSubmit"]{
  background:linear-gradient(180deg,#8E2A4A 0%,#5A1230 100%);color:#FFFFFF;border-color:transparent;
  box-shadow:0 10px 22px rgba(90,18,48,.32), inset 0 1px 0 rgba(255,255,255,.22)}
.stButton>button[kind="primary"]:hover,button[data-testid="stBaseButton-primary"]:hover,
button[data-testid="stBaseButton-primaryFormSubmit"]:hover{background:linear-gradient(180deg,#A0325A 0%,#6B1638 100%);
  color:#FFFFFF;box-shadow:0 14px 28px rgba(90,18,48,.42)}
.stButton>button:disabled{opacity:.45;box-shadow:none}
[data-testid="stSidebar"] .stButton>button{background:transparent;color:#FAF5EC;border-color:#DFBE8B;box-shadow:none}
[data-testid="stSidebar"] .stButton>button:hover{background:rgba(223,190,139,.14);color:#DFBE8B}

/* ---------- inputs: clear glass ---------- */
[data-baseweb="input"],[data-baseweb="textarea"],[data-baseweb="select"]>div{
  background:rgba(255,255,255,.66)!important;border:1px solid rgba(154,188,171,.8)!important;border-radius:12px!important}
[data-baseweb="input"]:focus-within,[data-baseweb="textarea"]:focus-within,[data-baseweb="select"]>div:focus-within{
  border-color:#3A7564!important;box-shadow:0 0 0 3px rgba(58,117,100,.16)!important}
[data-baseweb="input"] input,[data-baseweb="textarea"] textarea{background:transparent!important}

/* ---------- dropdowns: prominent ---------- */
div[data-testid="stSelectbox"] label p{font-weight:700;font-size:.98rem;color:#33091B;letter-spacing:.01em}
div[data-testid="stSelectbox"] [data-baseweb="select"]>div{min-height:54px;border:2px solid #3A7564!important;
  background:linear-gradient(135deg,rgba(255,255,255,.95),rgba(228,241,235,.85))!important;
  box-shadow:0 8px 22px rgba(58,117,100,.20);transition:box-shadow .18s ease,transform .18s ease}
div[data-testid="stSelectbox"] [data-baseweb="select"]>div:hover{box-shadow:0 10px 26px rgba(58,117,100,.30);transform:translateY(-1px)}
div[data-testid="stSelectbox"] [data-baseweb="select"] *{font-weight:650;font-size:1.04rem;color:#072D33}
div[data-testid="stSelectbox"] [data-baseweb="select"] svg{fill:#3A7564;width:20px;height:20px}
[data-baseweb="popover"] ul[role="listbox"]{border-radius:14px;border:1px solid rgba(58,117,100,.35);box-shadow:0 16px 40px rgba(7,45,51,.22)}
[data-baseweb="popover"] li{padding:11px 16px;font-weight:550}
[data-baseweb="popover"] li:hover,[data-baseweb="popover"] li[aria-selected="true"]{background:#DCEBE3!important;color:#072D33}

/* ---------- glass surfaces ---------- */
div[class*="st-key-glass"]{position:relative;overflow:hidden;
  background:linear-gradient(135deg,rgba(255,255,255,.86) 0%,rgba(228,241,235,.64) 55%,rgba(246,232,204,.48) 100%);
  border:1px solid rgba(154,188,171,.6);border-radius:22px;padding:1.1rem 1.35rem;margin-bottom:.9rem;
  box-shadow:0 12px 32px rgba(7,45,51,.09),inset 0 1px 0 rgba(255,255,255,.95);backdrop-filter:blur(14px) saturate(1.2)}
div[class*="st-key-glass"]:before{content:"";position:absolute;left:-10%;top:-60%;width:70%;height:120%;pointer-events:none;
  background:radial-gradient(closest-side,rgba(255,255,255,.55),rgba(255,255,255,0));transform:rotate(-12deg)}
div[class*="st-key-glass"]:hover{box-shadow:0 16px 38px rgba(7,45,51,.13),inset 0 1px 0 rgba(255,255,255,.95)}
[data-testid="stExpander"]{border-radius:16px;background:rgba(255,255,255,.62);border:1px solid rgba(154,188,171,.55);
  backdrop-filter:blur(10px)}
[data-testid="stExpander"] details{border:none}
.stTabs [data-baseweb="tab-list"]{gap:6px}
.stTabs [aria-selected="true"]{color:#2E6150}
.stTabs [data-baseweb="tab-highlight"]{background:linear-gradient(90deg,#3A7564,#9ABCAB);height:3px}
div[role="dialog"]{background:linear-gradient(160deg,rgba(255,255,255,.96),rgba(228,241,235,.94) 60%,rgba(246,232,204,.9))!important;
  border-radius:26px!important;border:1px solid rgba(154,188,171,.7);box-shadow:0 30px 80px rgba(7,45,51,.35)}

/* ---------- upload box with a + ---------- */
[data-testid="stFileUploaderDropzone"]{border:2px dashed #3A7564!important;border-radius:24px!important;min-height:190px;
  display:flex!important;flex-direction:column;align-items:center;justify-content:center;gap:.5rem;text-align:center;
  background:radial-gradient(circle at 28% 18%,rgba(154,188,171,.5),rgba(154,188,171,0) 58%),
             linear-gradient(135deg,rgba(255,255,255,.9),rgba(220,235,227,.7))!important;transition:all .2s ease}
[data-testid="stFileUploaderDropzone"]:hover{border-color:#2E6150!important;box-shadow:0 12px 30px rgba(58,117,100,.18)}
[data-testid="stFileUploaderDropzone"]:before{content:"+";display:flex;align-items:center;justify-content:center;
  width:68px;height:68px;border-radius:50%;background:linear-gradient(135deg,#3A7564,#2F8079);color:#fff;
  font-size:2.6rem;font-weight:300;line-height:1;animation:hl-ripple 2.6s ease-out infinite}
[data-testid="stFileUploaderDropzone"] svg{display:none}
@keyframes hl-ripple{0%{box-shadow:0 0 0 0 rgba(58,117,100,.45),0 0 0 0 rgba(154,188,171,.35)}
  70%{box-shadow:0 0 0 18px rgba(58,117,100,0),0 0 0 34px rgba(154,188,171,0)}100%{box-shadow:0 0 0 0 rgba(58,117,100,0)}}
@keyframes hl-spin{to{transform:rotate(360deg)}}

/* ---------- components ---------- */
.hl-hero{position:relative;overflow:hidden;color:#FAF5EC;border-radius:24px;padding:28px 34px 40px;margin-bottom:20px;
  background:linear-gradient(120deg,#072D33 0%,#0C4A52 42%,#2F7F77 78%,#6FA593 112%);
  box-shadow:0 18px 44px rgba(7,45,51,.28)}
.hl-hero:before{content:"";position:absolute;right:-60px;top:-80px;width:300px;height:300px;border-radius:50%;
  background:radial-gradient(circle,rgba(223,190,139,.55),rgba(223,190,139,0) 68%)}
.hl-hero:after{content:"";position:absolute;left:0;right:0;bottom:0;height:46px;
  background:url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1200 120' preserveAspectRatio='none'%3E%3Cpath d='M0,60 C150,105 330,5 600,52 C870,100 1040,18 1200,62 L1200,120 L0,120 Z' fill='rgba(250,245,236,0.16)'/%3E%3Cpath d='M0,84 C200,40 420,118 700,78 C920,48 1060,96 1200,74 L1200,120 L0,120 Z' fill='rgba(250,245,236,0.12)'/%3E%3C/svg%3E") bottom/100% 100% no-repeat}
.hl-hero h1{position:relative;color:#FAF5EC;margin:0 0 4px;font-size:2.1rem}
.hl-hero p{position:relative;color:#D5E6DD;margin:0;font-size:1rem}
.hl-rule{position:relative;height:3px;width:56px;background:#DFBE8B;border-radius:2px;margin:10px 0 12px}
.hl-agent{position:relative;overflow:hidden;display:flex;align-items:center;gap:18px;border-radius:26px;padding:20px 28px;margin-bottom:20px;
  color:#FAF5EC;background:linear-gradient(120deg,var(--a1),var(--a2));border:1px solid rgba(255,255,255,.24);
  box-shadow:0 18px 40px var(--sh), inset 0 1px 0 rgba(255,255,255,.3)}
.hl-agent:before{content:"";position:absolute;right:-40px;top:-70px;width:260px;height:260px;border-radius:50%;
  background:radial-gradient(circle,rgba(255,255,255,.28),rgba(255,255,255,0) 68%)}
.hl-agent .ico{position:relative;min-width:56px;height:56px;border-radius:18px;display:flex;align-items:center;justify-content:center;
  background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.4);backdrop-filter:blur(6px);
  box-shadow:0 8px 18px rgba(0,0,0,.14), inset 0 1px 0 rgba(255,255,255,.35)}
.hl-agent .ov{font-size:.7rem;letter-spacing:.18em;text-transform:uppercase;font-weight:700;color:rgba(255,255,255,.78)}
.hl-agent .t{font-family:Georgia,serif;font-weight:700;color:#FAF5EC;font-size:1.5rem;line-height:1.15}
.hl-agent .s{color:#F6E8CC;font-size:.95rem;margin-top:2px}
.hl-agent .rings{position:absolute;right:22px;top:50%;transform:translateY(-50%);width:120px;height:120px;opacity:.55;pointer-events:none}
.hl-badge{display:inline-block;padding:3px 12px;border-radius:999px;font-size:.78rem;font-weight:600;white-space:nowrap;
  box-shadow:inset 0 1px 0 rgba(255,255,255,.5)}
.hl-chip{display:inline-block;padding:3px 11px;margin:2px 4px 2px 0;border-radius:999px;font-size:.8rem;
  background:rgba(243,235,219,.85);color:#33091B;border:1px solid rgba(223,190,139,.6)}
.hl-chip.ok{background:linear-gradient(135deg,rgba(220,235,227,.95),rgba(190,218,205,.75));border-color:rgba(58,117,100,.45);color:#1F4D40}
.hl-score{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;min-width:66px;padding:7px 11px;
  border-radius:16px;border:1.5px solid;box-shadow:0 6px 16px rgba(7,45,51,.08),inset 0 1px 0 rgba(255,255,255,.7)}
.hl-score b{font-family:Georgia,serif;font-size:1.4rem;line-height:1.1}
.hl-score span{font-size:.62rem;text-transform:uppercase;letter-spacing:.06em;opacity:.8}
.hl-bar{height:9px;background:rgba(7,45,51,.08);border-radius:8px;overflow:hidden;margin:4px 0 3px}
.hl-bar>span{display:block;height:100%;border-radius:8px;box-shadow:inset 0 1px 0 rgba(255,255,255,.4)}
.hl-crit{display:flex;justify-content:space-between;align-items:baseline;gap:8px;font-size:.9rem;color:#33091B}
.hl-crit em{font-style:normal;color:#8F5C64;font-size:.78rem}
.hl-tier{display:flex;align-items:center;gap:10px;margin:14px 0 6px;font-size:.78rem;font-weight:700;letter-spacing:.07em;
  text-transform:uppercase;color:#2E6150}
.hl-tier:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,rgba(58,117,100,.5),rgba(58,117,100,0))}
.hl-quote{border-left:3px solid #DFBE8B;background:linear-gradient(90deg,rgba(255,251,242,.95),rgba(255,251,242,.5));
  padding:5px 12px;margin:3px 0 7px;font-size:.82rem;color:#4a2a36;border-radius:0 12px 12px 0}
.hl-stat{position:relative;overflow:hidden;border:1px solid rgba(154,188,171,.6);border-radius:20px;padding:15px 20px;
  background:linear-gradient(145deg,rgba(255,255,255,.9),rgba(220,235,227,.66));
  box-shadow:0 10px 26px rgba(7,45,51,.08),inset 0 1px 0 rgba(255,255,255,.9);backdrop-filter:blur(12px)}
.hl-stat:after{content:"";position:absolute;right:-26px;bottom:-34px;width:96px;height:96px;border-radius:50%;
  background:radial-gradient(circle,rgba(154,188,171,.5),rgba(154,188,171,0) 70%)}
.hl-stat .n{font-family:Georgia,serif;font-size:2.1rem;line-height:1.1;background:linear-gradient(135deg,#072D33,#3A7564);
  -webkit-background-clip:text;background-clip:text;color:transparent}
.hl-stat .l{color:#8F5C64;font-size:.85rem}
.hl-step{border:1px solid rgba(154,188,171,.6);border-top:5px solid var(--accent);border-radius:20px;padding:15px 18px;
  background:linear-gradient(145deg,rgba(255,255,255,.9),rgba(228,241,235,.6));box-shadow:0 10px 26px rgba(7,45,51,.08)}
.hl-step.off{opacity:.6;border-style:dashed}
.hl-step .h{font-weight:700;color:#33091B}
.hl-step .d{color:#6B4E57;font-size:.86rem}
.hl-step .tag{display:inline-block;margin-top:7px;font-size:.7rem;background:rgba(243,235,219,.9);border-radius:999px;padding:2px 10px;color:#072D33}
.hl-note{border:1px dashed rgba(223,190,139,.9);border-radius:16px;padding:11px 16px;color:#33091B;font-size:.9rem;
  background:linear-gradient(135deg,rgba(255,255,255,.8),rgba(246,232,204,.45))}
.hl-rank{font-family:Georgia,serif;font-size:1.5rem;color:#8F5C64;font-weight:700}
.hl-dlg{color:#33091B;font-size:.92rem;margin:0 0 10px}
.hl-qrow{display:flex;align-items:center;gap:12px;border:1px solid rgba(154,188,171,.6);border-radius:16px;padding:9px 14px;
  background:linear-gradient(135deg,rgba(255,255,255,.9),rgba(228,241,235,.6));box-shadow:0 6px 16px rgba(7,45,51,.06)}
.hl-qrow .ico{min-width:34px;height:34px;border-radius:50%;background:linear-gradient(135deg,#DCEBE3,#BEDACD);display:flex;
  align-items:center;justify-content:center;font-size:1rem}
.hl-qrow .nm{font-weight:600;color:#33091B;font-size:.92rem;word-break:break-all}
.hl-qrow .sz{color:#8F5C64;font-size:.76rem}
.hl-qrow .st{margin-left:auto;white-space:nowrap}
.hl-spin{display:inline-block;width:11px;height:11px;border:2px solid rgba(154,188,171,.9);border-top-color:#3A7564;border-radius:50%;
  animation:hl-spin .8s linear infinite;margin-right:6px;vertical-align:-1px}

/* ---------- page titles ---------- */
[data-testid="stHeading"] h1,[data-testid="stHeadingWithActionElements"] h1{color:#7A1F3D;font-size:2.5rem;position:relative;padding-bottom:.6rem}
[data-testid="stHeading"] h1:after,[data-testid="stHeadingWithActionElements"] h1:after{content:"";position:absolute;left:0;bottom:0;width:64px;
  height:3px;border-radius:3px;background:linear-gradient(90deg,#DFBE8B,#7A1F3D)}

/* ---------- tabs: pill switch ---------- */
[data-baseweb="tab-list"]{gap:8px!important;padding:6px!important;border-radius:999px!important;width:fit-content!important;max-width:100%;
  background:rgba(255,255,255,.62)!important;border:1px solid rgba(154,188,171,.6)!important;border-bottom:1px solid rgba(154,188,171,.6)!important;
  box-shadow:0 8px 22px rgba(7,45,51,.08)!important;backdrop-filter:blur(8px)}
button[data-baseweb="tab"]{height:auto!important;padding:.7rem 1.7rem!important;border-radius:999px!important;color:#6B3D45!important;
  background:transparent!important;border:none!important;margin:0!important;transition:background .2s ease, box-shadow .2s ease, transform .2s ease}
button[data-baseweb="tab"] p{font-size:1rem!important;font-weight:700!important;color:inherit!important}
button[data-baseweb="tab"][aria-selected="false"]:hover{background:rgba(122,31,61,.09)!important;color:#7A1F3D!important}
button[data-baseweb="tab"][aria-selected="true"]{background:linear-gradient(180deg,#8E2A4A,#5A1230)!important;color:#FAF5EC!important;
  box-shadow:0 8px 18px rgba(90,18,48,.35), inset 0 1px 0 rgba(255,255,255,.22)!important}
button[data-baseweb="tab"][aria-selected="true"] p{color:#FAF5EC!important}
[data-baseweb="tab-highlight"],[data-baseweb="tab-border"]{display:none!important}

/* ---------- job cards ---------- */
div[class*="st-key-glass_job"]{border-left:6px solid #7A1F3D}
div[class*="st-key-glass_job"] h3{margin:0 0 .35rem;font-size:1.5rem}
.hl-meta{display:inline-flex;align-items:center;padding:3px 12px;margin:0 6px 4px 0;border-radius:999px;font-size:.8rem;font-weight:600;
  background:rgba(255,255,255,.7);color:#6B3D45;border:1px solid rgba(143,92,100,.35)}
.hl-meta.hot{background:linear-gradient(180deg,#8E2A4A,#5A1230);color:#FAF5EC;border-color:transparent}
div[class*="st-key-glass_job"] [class*="st-key-edit_"] button{border-color:#3A7564;color:#2E6150;background:rgba(255,255,255,.8)}
div[class*="st-key-glass_job"] [class*="st-key-edit_"] button:hover{background:#3A7564;color:#fff;border-color:#3A7564}
div[class*="st-key-glass_job"] [class*="st-key-del_"] button{border-color:rgba(122,31,61,.55);color:#7A1F3D;background:rgba(122,31,61,.05)}
div[class*="st-key-glass_job"] [class*="st-key-del_"] button:hover{background:#7A1F3D;color:#fff;border-color:#7A1F3D;box-shadow:0 8px 18px rgba(122,31,61,.3)}

/* ---------- candidate card: Open profile button ---------- */
div[class*="st-key-glass_"] [class*="st-key-open_"] button{border-color:#3A7564;color:#2E6150;background:rgba(255,255,255,.85);font-weight:700}
div[class*="st-key-glass_"] [class*="st-key-open_"] button:hover{background:linear-gradient(180deg,#3A7564,#2F8079);color:#fff;
  border-color:transparent;box-shadow:0 10px 22px rgba(58,117,100,.35)}

/* ---------- leftover faded copies: if an old copy is still on screen after 3s, drop it (never inside pop-ups) ---------- */
[data-stale="true"]{animation:hl-drop-stale .01s linear 3s forwards}
div[role="dialog"] [data-stale="true"]{animation:none}
@keyframes hl-drop-stale{to{opacity:0;max-height:0;overflow:hidden;margin:0;padding:0;visibility:hidden}}

/* ---------- dashboard: stage boxes with a detail panel that follows the hover ---------- */
.hl-dash .grid{display:grid;grid-template-columns:repeat(5,1fr);gap:14px;margin-bottom:16px}
.hl-dbox{position:relative;overflow:hidden;padding:16px 18px 14px;border-radius:20px;cursor:help;
  background:linear-gradient(135deg,rgba(255,255,255,.9),rgba(228,241,235,.65));border:1px solid rgba(154,188,171,.6);
  box-shadow:0 8px 22px rgba(7,45,51,.08), inset 0 1px 0 rgba(255,255,255,.9);transition:transform .18s ease, box-shadow .18s ease, border-color .18s ease}
.hl-dbox:before{content:"";position:absolute;left:0;top:0;bottom:0;width:6px;background:var(--c)}
.hl-dbox .n{font-family:Georgia,serif;font-size:2rem;line-height:1.1;color:#33091B}
.hl-dbox .l{color:#6B3D45;font-size:.86rem;font-weight:600;margin-top:2px}
.hl-dbox:hover{transform:translateY(-4px);border-color:#7A1F3D;box-shadow:0 16px 30px rgba(90,18,48,.22)}
.hl-dbox.zero{opacity:.62}
.hl-dash .detail{min-height:104px;padding:18px 22px;border-radius:22px;border-left:6px solid #7A1F3D;
  background:linear-gradient(135deg,rgba(255,255,255,.9),rgba(246,232,204,.5));border-top:1px solid rgba(223,190,139,.6);
  border-right:1px solid rgba(223,190,139,.6);border-bottom:1px solid rgba(223,190,139,.6);box-shadow:0 12px 28px rgba(7,45,51,.08)}
.hl-dash .detail>div{display:none}
.hl-dash .detail>.dflt{display:block;color:#8F5C64}
.hl-dash:has(.hl-dbox:hover) .dflt{display:none}
.hl-dash .detail .h{font-family:Georgia,serif;font-size:1.25rem;font-weight:700;color:#7A1F3D;margin-bottom:4px}
.hl-dash .detail .t{color:#33091B;font-size:1rem;line-height:1.5}
.hl-dash .detail .w{color:#6B3D45;font-size:.88rem;margin-top:6px}
.hl-dash:has(.b0:hover) .d0{display:block}
.hl-dash:has(.b1:hover) .d1{display:block}
.hl-dash:has(.b2:hover) .d2{display:block}
.hl-dash:has(.b3:hover) .d3{display:block}
.hl-dash:has(.b4:hover) .d4{display:block}
.hl-dash:has(.b5:hover) .d5{display:block}
.hl-dash:has(.b6:hover) .d6{display:block}
.hl-dash:has(.b7:hover) .d7{display:block}
.hl-dash:has(.b8:hover) .d8{display:block}
.hl-dash:has(.b9:hover) .d9{display:block}

/* ---------- audit log ---------- */
.hl-count{color:#6B3D45;margin:.2rem 0 .6rem;font-size:.92rem}
.hl-count b{color:#7A1F3D}
.hl-day{margin:1.1rem 0 .5rem;font-family:Georgia,serif;font-weight:700;color:#7A1F3D;font-size:1.05rem;
  padding-bottom:.25rem;border-bottom:2px solid rgba(223,190,139,.6)}
.hl-ev{display:flex;gap:14px;align-items:flex-start;padding:10px 14px;margin-bottom:8px;border-radius:16px;
  background:linear-gradient(135deg,rgba(255,255,255,.82),rgba(228,241,235,.55));border:1px solid rgba(154,188,171,.5);
  border-left:5px solid var(--tone);box-shadow:0 6px 16px rgba(7,45,51,.06)}
.hl-ev .tm{min-width:62px;font-variant-numeric:tabular-nums;color:#6B3D45;font-size:.82rem;padding-top:2px}
.hl-ev .top{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.hl-ev .top b{color:#33091B;font-size:.98rem}
.hl-ev .by{font-size:.74rem;font-weight:700;padding:2px 10px;border-radius:999px;background:var(--tone);color:#FAF5EC}
.hl-ev .en{font-size:.78rem;color:#8F5C64}
.hl-ev .ch{margin-top:5px;display:flex;flex-wrap:wrap;gap:5px}
.hl-dchip{font-size:.76rem;padding:2px 10px;border-radius:999px;background:rgba(243,235,219,.9);border:1px solid rgba(223,190,139,.55);color:#33091B}
.hl-dchip i{font-style:normal;color:#8F5C64;margin-right:4px}

/* ---------- confirmation pop-up ---------- */
.hl-pop{text-align:center;padding:.4rem 0 .2rem}
.hl-pop .ring{width:84px;height:84px;margin:0 auto .9rem;border-radius:50%;display:flex;align-items:center;justify-content:center;
  background:linear-gradient(180deg,#8E2A4A,#5A1230);box-shadow:0 14px 30px rgba(90,18,48,.4);animation:hl-pop-pulse 2.2s ease-out infinite}
.hl-pop h3{font-family:Georgia,serif;color:#7A1F3D;font-size:1.7rem;margin:0 0 .3rem}
.hl-pop p{color:#4A2A36;margin:0 0 .6rem;font-size:1rem;line-height:1.5}
@keyframes hl-pop-pulse{0%{box-shadow:0 0 0 0 rgba(122,31,61,.35),0 14px 30px rgba(90,18,48,.4)}
  70%{box-shadow:0 0 0 18px rgba(122,31,61,0),0 14px 30px rgba(90,18,48,.4)}100%{box-shadow:0 0 0 0 rgba(122,31,61,0),0 14px 30px rgba(90,18,48,.4)}}
"""


def _h(s: str) -> str:
    """Collapse whitespace so Markdown never sees blank lines or indented code blocks."""
    return re.sub(r">\s+<", "><", " ".join(s.split()))


def esc(x) -> str:
    return html.escape("" if x is None else str(x), quote=True)


def setup_page(title: str, icon: str = "🔎", wide: bool = True) -> None:
    import streamlit as st

    st.set_page_config(page_title=f"{title} · HireLens-AI", page_icon=icon, layout="wide" if wide else "centered")
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


# ---------------------------------------------------------------- components
def hero(title: str, subtitle: str) -> str:
    return _h(f'<div class="hl-hero"><h1>{esc(title)}</h1><div class="hl-rule"></div><p>{esc(subtitle)}</p></div>')


_BANNER = {  # key -> (gradient start, end, glow shadow, icon svg)
    "scout": ("#2F8079", "#1F5E52", "rgba(47,128,121,.38)",
              '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/><path d="M8 10.5h5M10.5 8v5" opacity=".7"/>'),
    "echo": ("#9A6068", "#6A3A42", "rgba(106,58,66,.36)",
             '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/>'),
    "cal": ("#8E2A4A", "#5A1230", "rgba(90,18,48,.40)",
            '<rect x="3.5" y="5" width="17" height="15" rx="3"/><path d="M8 3v4M16 3v4M3.5 10h17"/><path d="M9 15l2 2 4-4"/>'),
}


def agent_banner(key: str, engine_note: str | None = None, status: str | None = None) -> str:
    """Coloured agent header. engine_note is accepted for older callers but no longer shown."""
    a = AGENTS[key]
    a1, a2, sh, icon = _BANNER[key]
    sub = status or a["role"]
    svg = f'<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#FAF5EC" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{icon}</svg>'
    rings = (
        '<svg class="rings" viewBox="0 0 120 120" fill="none"><circle cx="60" cy="60" r="56" stroke="#FAF5EC" stroke-opacity=".5" stroke-dasharray="3 7"/>'
        '<circle cx="60" cy="60" r="38" stroke="#FAF5EC" stroke-opacity=".5"/><circle cx="60" cy="60" r="20" stroke="#FAF5EC" stroke-opacity=".5" stroke-dasharray="2 5"/></svg>'
    )
    return _h(
        f'<div class="hl-agent" style="--a1:{a1};--a2:{a2};--sh:{sh}"><span class="ico">{svg}</span>'
        f'<div style="position:relative"><div class="ov">Agent {a["n"]}</div><div class="t">{esc(a["name"])}</div>'
        f'<div class="s">{esc(sub)}</div></div>{rings}</div>'
    )


def status_badge(status: str, label: str | None = None) -> str:
    from workflow.states import STATUS_LABELS, CandidateStatus

    bg, fg = STATUS_STYLE.get(status, ("#E4DED2", "#6B6358"))
    valid = {s.value for s in CandidateStatus}
    text = label or (STATUS_LABELS[CandidateStatus(status)] if status in valid else status)
    return f'<span class="hl-badge" style="background:{bg};color:{fg}">{esc(text)}</span>'


def score_band(score: float) -> tuple[str, str, str]:
    """(background, text, border) - green / sand / mauve bands; mauve is 'low', not 'error'."""
    if score >= 75:
        return "#DCEBE3", "#1F4D40", "#3A7564"
    if score >= 50:
        return "#F6E8CC", "#6B4E12", "#DFBE8B"
    return "#EFDDE0", "#6E3F48", "#8F5C64"


def score_pill(score: float | None, label: str = "score") -> str:
    if score is None:
        return '<span class="hl-score" style="background:#F3EBDB;color:#8F5C64;border-color:#E6DCC7"><b>–</b><span>no score</span></span>'
    bg, fg, bd = score_band(score)
    return f'<span class="hl-score" style="background:{bg};color:{fg};border-color:{bd}"><b>{score:.0f}</b><span>{esc(label)}</span></span>'


def criterion_row(label: str, score: float, weight: float | None, status: str) -> str:
    _, _, bd = score_band(score)
    fill = {"uncertain": "#CFC6B3", "not_found": "#8F5C64"}.get(status, bd)
    shown = "not assessed" if status == "uncertain" else f"{score:.0f}/100"
    w = f" · weight {weight:g}%" if weight is not None else ""
    width = 0 if status == "uncertain" else max(2, min(100, score))
    return _h(
        f'<div class="hl-crit"><span>{esc(label)} <em>{esc(status.replace("_", " "))}{w}</em></span><b>{shown}</b></div>'
        f'<div class="hl-bar"><span style="width:{width}%;background:{fill}"></span></div>'
    )


def chips(items: list[str], ok: bool = False) -> str:
    cls = "hl-chip ok" if ok else "hl-chip"
    return "".join(f'<span class="{cls}">{esc(i)}</span>' for i in items) or '<span class="hl-chip">none found</span>'


def quote(text: str) -> str:
    return f'<div class="hl-quote">“{esc(text)}”</div>'


def stat_card(label: str, value) -> str:
    return f'<div class="hl-stat"><div class="n">{esc(value)}</div><div class="l">{esc(label)}</div></div>'


def step_card(key: str, title: str, desc: str, live: bool) -> str:
    a = AGENTS[key]
    tag = "Live" if live else "Coming next"
    return _h(
        f'<div class="hl-step{"" if live else " off"}" style="--accent:{a["accent"]}"><div class="h">{a["n"]}. {esc(title)}</div>'
        f'<div class="d">{esc(desc)}</div><span class="tag">{tag} · {esc(a["name"])}</span></div>'
    )


def note(text: str) -> str:
    return f'<div class="hl-note">{esc(text)}</div>'


def tier_header(label: str) -> str:
    return f'<div class="hl-tier">{esc(label)}</div>'


def queue_row(name: str, size_kb: float, state: str, detail: str = "", score: float | None = None) -> str:
    """One resume in the upload pop-up. state: waiting | scoring | scored | manual_review | duplicate | rejected | error"""
    if state == "scoring":
        chip = '<span class="hl-badge" style="background:#DCEBE3;color:#1F4D40"><span class="hl-spin"></span>Scout is scoring…</span>'
    elif state == "waiting":
        chip = '<span class="hl-badge" style="background:#F1E3C6;color:#33091B">Waiting</span>'
    elif state == "scored":
        bg, fg, bd = score_band(score or 0)
        chip = f'<span class="hl-badge" style="background:{bg};color:{fg};border:1px solid {bd}">Scored · {score:.0f}</span>'
    elif state == "duplicate":
        chip = '<span class="hl-badge" style="background:#E4DED2;color:#6B6358">Already uploaded</span>'
    else:
        text = {"manual_review": "Needs manual review", "rejected": "Rejected", "error": "Error"}.get(state, state)
        chip = f'<span class="hl-badge" style="background:#F4DCD6;color:#B3412F">{esc(text)}</span>'
    sub = f"{size_kb:.0f} KB" + (f" · {detail}" if detail else "")
    return _h(
        f'<div class="hl-qrow"><div class="ico">📄</div><div><div class="nm">{esc(name)}</div><div class="sz">{esc(sub)}</div></div>'
        f'<div class="st">{chip}</div></div>'
    )
