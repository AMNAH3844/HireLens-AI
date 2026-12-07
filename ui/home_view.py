"""Home page pieces: welcome banner, call-to-action button and the three agent tiles."""
from ui.theme import _h, esc

HOME_CSS = """
/* ---------- welcome banner ---------- */
.hl-wel{position:relative;overflow:hidden;border-radius:30px;padding:2.4rem 2.6rem 2.6rem;margin-bottom:1.3rem;color:#FAF5EC;
  background:
    radial-gradient(420px 260px at 88% 115%, rgba(154,42,76,.62), transparent 70%),
    radial-gradient(380px 240px at 8% -20%, rgba(255,255,255,.20), transparent 70%),
    linear-gradient(120deg,#072D33 0%,#0D4549 42%,#2F7466 100%);
  box-shadow:0 26px 60px rgba(7,45,51,.28), inset 0 1px 0 rgba(255,255,255,.22);border:1px solid rgba(255,255,255,.18)}
.hl-wel .ov{display:inline-flex;align-items:center;gap:8px;padding:5px 14px;border-radius:999px;font-size:.74rem;letter-spacing:.16em;
  text-transform:uppercase;font-weight:700;color:#F6E8CC;background:rgba(255,255,255,.10);border:1px solid rgba(223,190,139,.45);
  backdrop-filter:blur(6px)}
.hl-wel .ov i{width:7px;height:7px;border-radius:50%;background:#DFBE8B;box-shadow:0 0 0 4px rgba(223,190,139,.25)}
.hl-wel h1{font-family:Georgia,'Times New Roman',serif;font-size:2.9rem;line-height:1.05;margin:.9rem 0 .2rem;color:#FAF5EC;letter-spacing:-.015em}
.hl-wel h1 em{font-style:italic;color:#DFBE8B}
.hl-wel .rule{width:64px;height:3px;border-radius:3px;background:linear-gradient(90deg,#DFBE8B,#9A2A4C);margin:.7rem 0 .9rem}
.hl-wel p{max-width:560px;margin:0;color:#DCEBE3;font-size:1.04rem;line-height:1.55}
.hl-wel .rings{position:absolute;right:-70px;top:-60px;width:380px;height:380px;pointer-events:none;opacity:.9}
.hl-wel .rings svg{width:100%;height:100%;animation:hl-spin-slow 60s linear infinite}
@keyframes hl-spin-slow{to{transform:rotate(360deg)}}

/* ---------- call to action ---------- */
.st-key-cta [data-testid="stPageLink"]{display:inline-block}
.st-key-cta a{display:inline-flex!important;align-items:center;gap:.7rem;padding:1rem 2.1rem!important;border-radius:999px!important;
  background:linear-gradient(180deg,#8E2A4A 0%,#5A1230 100%)!important;border:none!important;text-decoration:none!important;
  box-shadow:0 16px 30px rgba(90,18,48,.36), inset 0 1px 0 rgba(255,255,255,.28);transition:transform .18s ease, box-shadow .18s ease}
.st-key-cta a:hover{transform:translateY(-2px);box-shadow:0 22px 38px rgba(90,18,48,.45), inset 0 1px 0 rgba(255,255,255,.3);
  background:linear-gradient(180deg,#A0325A 0%,#6B1638 100%)!important}
.st-key-cta a *{color:#FAF5EC!important;font-weight:700!important;font-size:1.08rem!important;letter-spacing:.015em}
.hl-hint{color:#6B3D45;font-size:.95rem;line-height:1.45;padding-top:.55rem}
.hl-hint b{color:#7A1F3D}

/* ---------- agent tiles (display only) ---------- */
.hl-ag{position:relative;overflow:hidden;border-radius:26px;padding:1.5rem 1.5rem 1.4rem;min-height:236px;color:#FAF5EC;cursor:default;
  background:linear-gradient(150deg,var(--a1),var(--a2));border:1px solid rgba(255,255,255,.22);
  box-shadow:0 18px 38px var(--sh), inset 0 1px 0 rgba(255,255,255,.28)}
.hl-ag:before{content:"";position:absolute;right:-50px;top:-50px;width:190px;height:190px;border-radius:50%;
  background:radial-gradient(circle,rgba(255,255,255,.26),rgba(255,255,255,0) 70%)}
.hl-ag .wm{position:absolute;right:16px;bottom:-26px;font-family:Georgia,serif;font-size:7.5rem;font-weight:700;color:rgba(255,255,255,.10);line-height:1}
.hl-ag .top{display:flex;align-items:center;justify-content:space-between;margin-bottom:.9rem}
.hl-ag .ic{width:50px;height:50px;border-radius:16px;display:flex;align-items:center;justify-content:center;
  background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.35);backdrop-filter:blur(6px)}
.hl-ag .step{font-size:.72rem;letter-spacing:.16em;text-transform:uppercase;font-weight:700;color:rgba(255,255,255,.8)}
.hl-ag h3{font-family:Georgia,serif;color:#FAF5EC!important;font-size:1.45rem;margin:0 0 .1rem;padding:0}
.hl-ag .role{font-weight:700;color:#F6E8CC;font-size:.92rem;margin-bottom:.55rem}
.hl-ag p{position:relative;color:rgba(250,245,236,.92);font-size:.93rem;line-height:1.5;margin:0 0 .9rem;max-width:92%}
.hl-ag .tag{position:relative;display:inline-block;padding:3px 12px;border-radius:999px;font-size:.76rem;font-weight:700;
  background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.34);color:#FAF5EC}
"""

_ICONS = {
    "scout": '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#FAF5EC" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/><path d="M8 10.5h5M10.5 8v5" opacity=".7"/></svg>',
    "echo": '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#FAF5EC" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/></svg>',
    "cal": '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#FAF5EC" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="5" width="17" height="15" rx="3"/><path d="M8 3v4M16 3v4M3.5 10h17"/><path d="M9 15l2 2 4-4"/></svg>',
}
_AGENTS = [
    ("scout", "1", "Scout", "Score resumes", "Write a job description and upload resumes. Scout scores each one with evidence and builds a candidate profile.",
     "Scout-agent1", "#2F8079", "#3A7564", "rgba(47,128,121,.38)"),
    ("echo", "2", "Echo", "Screening calls", "After you finalise a profile, Echo calls the candidate with consent, asks five basic questions and records the answers.",
     "Echo-agent2", "#9A6068", "#6A3A42", "rgba(106,58,66,.36)"),
    ("cal", "3", "Cal", "Interview scheduling", "Cal finds a time that suits the candidate and the interviewers, then sends the invitations when you move someone across.",
     "Cal-agent3", "#8E2A4A", "#5A1230", "rgba(90,18,48,.40)"),
]


def welcome_hero(name: str) -> str:
    rings = (
        '<svg viewBox="0 0 380 380" xmlns="http://www.w3.org/2000/svg" fill="none">'
        '<circle cx="190" cy="190" r="170" stroke="#DFBE8B" stroke-opacity=".35" stroke-width="1.5" stroke-dasharray="4 10"/>'
        '<circle cx="190" cy="190" r="128" stroke="#9ABCAB" stroke-opacity=".45" stroke-width="1.5"/>'
        '<circle cx="190" cy="190" r="86" stroke="#DFBE8B" stroke-opacity=".5" stroke-width="1.5" stroke-dasharray="2 8"/>'
        '<circle cx="190" cy="20" r="6" fill="#DFBE8B"/><circle cx="318" cy="190" r="5" fill="#9ABCAB"/><circle cx="104" cy="190" r="4" fill="#9A2A4C"/>'
        '</svg>'
    )
    return _h(
        f'<div class="hl-wel"><div class="rings">{rings}</div>'
        f'<span class="ov"><i></i>HireLens-AI · {esc(name)}</span>'
        '<h1>Welcome <em>back</em></h1><div class="rule"></div>'
        '<p>Write a job, upload resumes, and let Scout rank candidates. You decide who moves forward.</p></div>'
    )


def agent_tile(key: str) -> str:
    k, n, name, role, desc, tag, a1, a2, sh = next(a for a in _AGENTS if a[0] == key)
    return _h(
        f'<div class="hl-ag" style="--a1:{a1};--a2:{a2};--sh:{sh}"><div class="wm">{n}</div>'
        f'<div class="top"><span class="ic">{_ICONS[k]}</span><span class="step">Agent {n}</span></div>'
        f'<h3>{esc(name)}</h3><div class="role">{esc(role)}</div><p>{esc(desc)}</p><span class="tag">{esc(tag)}</span></div>'
    )
