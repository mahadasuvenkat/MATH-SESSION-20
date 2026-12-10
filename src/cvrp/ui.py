"""Dark "operations console" styling and small HTML components for the Streamlit app.

All dynamic text is HTML-escaped before it is rendered, because instance names and node IDs
come from uploaded files.
"""
from __future__ import annotations

from html import escape
from typing import Iterable, List, Optional, Tuple

import streamlit as st

ACCENT = "#F5D547"      # selection / primary action (yellow)
BG = "#0C0C0E"
PANEL = "#131316"
CARD = "#17171B"
BORDER = "#26262B"
INK = "#E7E7EA"
INK2 = "#9C9CA3"
INK3 = "#6E6E76"
GOOD = "#53C556"
BAD = "#EB6263"
INFO = "#338CED"

CSS = f"""
<style>
:root {{ --accent:{ACCENT}; --panel:{PANEL}; --card:{CARD}; --border:{BORDER}; --ink:{INK}; --ink2:{INK2}; --ink3:{INK3}; }}
html, body, [class*="css"] {{ font-feature-settings: "cv11", "ss01"; }}
.block-container {{ padding-top: 1.1rem !important; padding-bottom: 1rem !important; max-width: 100% !important; }}
header[data-testid="stHeader"] {{ background: transparent; height: 2.2rem; }}
section[data-testid="stSidebar"] {{ border-right: 1px solid var(--border); }}
section[data-testid="stSidebar"] [data-testid="stSidebarNavSeparator"] {{ display:none; }}
[data-testid="stSidebarNav"] a {{ border-radius: 8px; padding: 0.15rem 0.5rem; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: #222227; }}
[data-testid="stSidebarNav"] span {{ font-size: 0.86rem; }}
[data-testid="stNavSectionHeader"], [data-testid="stSidebarNav"] header {{ font-size: 0.70rem !important; color: var(--ink3) !important;
   text-transform: none; letter-spacing: 0.02em; }}
div[data-testid="stVerticalBlockBorderWrapper"] {{ border-color: var(--border) !important; background: var(--panel); border-radius: 12px; }}
[data-testid="stMetric"] {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 0.55rem 0.75rem; }}
[data-testid="stMetricLabel"] p {{ color: var(--ink2) !important; font-size: 0.74rem !important; }}
[data-testid="stMetricValue"] {{ font-size: 1.25rem !important; font-weight: 600; }}
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{ border-radius: 8px; font-weight: 600; font-size: 0.85rem; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{ color: #111 !important; }}
.stTabs [data-baseweb="tab"] {{ font-size: 0.85rem; }}
label, .stMarkdown p {{ font-size: 0.86rem; }}
h1, h2, h3 {{ letter-spacing: -0.01em; }}

.topbar {{ display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid var(--border);
   padding: 0 0 0.6rem 0; margin-bottom: 0.8rem; }}
.crumbs {{ color: var(--ink2); font-size: 0.8rem; }}
.crumbs b {{ color: var(--ink); font-weight: 600; }}
.crumbs .sep {{ color: var(--ink3); margin: 0 0.45rem; }}
.pills {{ display:flex; gap:0.5rem; align-items:center; }}
.pill {{ border:1px solid var(--border); background: var(--card); color: var(--ink2); border-radius: 999px;
   padding: 0.12rem 0.6rem; font-size: 0.74rem; white-space: nowrap; }}
.dot {{ display:inline-block; width:7px; height:7px; border-radius:50%; margin-right:6px; vertical-align: 1px; }}
.badge {{ border:1px solid var(--border); background:#1d1d22; color: var(--ink2); border-radius:6px; padding:0.05rem 0.45rem;
   font-size:0.7rem; font-weight:600; }}
.badge.accent {{ border-color:#6b5f1d; background:#2a2610; color: var(--accent); }}
.badge.good {{ border-color:#245c27; background:#11240f; color:{GOOD}; }}
.badge.bad {{ border-color:#6b2a2a; background:#2a1212; color:{BAD}; }}
.panel-title {{ display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:0.2rem; }}
.panel-title h3 {{ font-size: 1.15rem; margin: 0; padding: 0; font-weight: 650; }}
.sub {{ color: var(--ink3); font-size: 0.75rem; margin: 0.1rem 0 0.4rem 0; }}
.fld-label {{ color: var(--ink); font-size: 0.8rem; font-weight: 600; margin: 0.7rem 0 0.3rem 0; }}
.field {{ border:1px solid var(--border); background: var(--card); border-radius: 8px; padding: 0.42rem 0.65rem;
   font-size: 0.82rem; color: var(--ink); display:flex; align-items:center; gap:0.5rem; }}
.field .muted {{ color: var(--ink3); }}
.grid2 {{ display:grid; grid-template-columns: 1fr 1fr; gap: 0.55rem; }}
.checks {{ display:grid; grid-template-columns: 1fr 1fr; gap: 0.3rem 0.8rem; font-size: 0.8rem; color: var(--ink2); }}
.cb {{ display:inline-block; width:13px; height:13px; border-radius:3px; margin-right:7px; vertical-align:-2px;
   border:1px solid #3a3a40; }}
.cb.on {{ background: var(--accent); border-color: var(--accent); position: relative; }}
.cb.on::after {{ content:""; position:absolute; left:4px; top:1px; width:3px; height:7px; border: solid #111;
   border-width: 0 2px 2px 0; transform: rotate(45deg); }}
.opt-head {{ display:flex; justify-content:space-between; color: var(--ink2); font-size: 0.74rem; margin: 0.8rem 0 0.35rem 0; }}
.rcard {{ border:1px solid var(--border); background: var(--card); border-radius: 10px; padding: 0.6rem 0.75rem;
   margin-bottom: 0.5rem; }}
.rcard.sel {{ border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent) inset; background:#1a1910; }}
.rcard .top {{ display:flex; justify-content:space-between; align-items:center; font-size:0.86rem; font-weight:600; }}
.radio {{ display:inline-block; width:12px; height:12px; border-radius:50%; border:1.5px solid #55555c; margin-right:8px;
   vertical-align:-1px; }}
.rcard.sel .radio {{ border-color: var(--accent); background: radial-gradient(circle, var(--accent) 45%, transparent 50%); }}
.stats {{ display:grid; grid-template-columns: repeat(4, 1fr); gap: 0.3rem; margin-top: 0.45rem; }}
.stats .k {{ color: var(--ink3); font-size: 0.68rem; }}
.stats .v {{ color: var(--ink); font-size: 0.86rem; font-weight: 600; }}
.note {{ font-size: 0.72rem; margin-top: 0.45rem; }}
.note.good {{ color:{GOOD}; }} .note.bad {{ color:{BAD}; }} .note.warn {{ color: var(--accent); }}
.kgrid {{ display:grid; grid-template-columns: repeat(3, 1fr); gap: 0.5rem; margin-top: 0.4rem; }}
.kcell {{ border:1px solid var(--border); background: var(--card); border-radius: 9px; padding: 0.45rem 0.6rem; }}
.kcell .k {{ color: var(--ink3); font-size: 0.68rem; }}
.kcell .v {{ color: var(--ink); font-size: 1.0rem; font-weight: 650; margin-top: 0.05rem; }}
.brand {{ display:flex; align-items:center; gap:0.6rem; padding: 0.2rem 0 0.6rem 0; }}
.brand .logo {{ width:28px; height:28px; border-radius:7px; background: var(--accent); color:#111; display:flex;
   align-items:center; justify-content:center; font-weight:800; font-size:0.9rem; }}
.brand .t1 {{ font-weight:650; font-size:0.9rem; color: var(--ink); line-height:1.1; }}
.brand .t2 {{ font-size:0.72rem; color: var(--ink3); }}
.legend {{ display:flex; gap:1rem; justify-content:flex-end; font-size:0.74rem; color: var(--ink2); margin-top: -0.3rem; }}
.empty {{ border:1px dashed #33333a; border-radius:12px; padding: 2.2rem; text-align:center; color: var(--ink2); }}
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def e(x) -> str:
    return escape(str(x))


def brand(title: str, subtitle: str):
    st.markdown(f'<div class="brand"><div class="logo">R</div><div><div class="t1">{e(title)}</div>'
                f'<div class="t2">{e(subtitle)}</div></div></div>', unsafe_allow_html=True)


def topbar(crumbs: List[str], pills: Iterable[Tuple[str, Optional[str]]] = ()):
    parts = '<span class="sep">›</span>'.join(
        (f"<b>{e(c)}</b>" if i == len(crumbs) - 1 else e(c)) for i, c in enumerate(crumbs))
    pill_html = "".join(
        f'<span class="pill">{f"<span class=dot style=background:{col}></span>" if col else ""}{e(t)}</span>'
        for t, col in pills)
    st.markdown(f'<div class="topbar"><div class="crumbs">{parts}</div><div class="pills">{pill_html}</div></div>',
                unsafe_allow_html=True)


def panel_title(title: str, subtitle: str, badge: str, badge_kind: str = ""):
    st.markdown(f'<div class="panel-title"><h3>{e(title)}</h3><span class="badge {badge_kind}">{e(badge)}</span></div>'
                f'<div class="sub">{e(subtitle)}</div>', unsafe_allow_html=True)


def label(text: str):
    st.markdown(f'<div class="fld-label">{e(text)}</div>', unsafe_allow_html=True)


def field(text: str, icon: str = "", muted: str = ""):
    m = f'<span class="muted">{e(muted)}</span>' if muted else ""
    return f'<div class="field">{e(icon)} <span>{e(text)}</span> {m}</div>'


def fields_grid(cells: List[Tuple[str, str]]):
    """Two-column grid of labelled read-only fields."""
    inner = "".join(f'<div><div class="fld-label">{e(k)}</div>{field(v)}</div>' for k, v in cells)
    st.markdown(f'<div class="grid2">{inner}</div>', unsafe_allow_html=True)


def checks(items: List[Tuple[str, bool]]):
    inner = "".join(f'<div><span class="cb {"on" if on else ""}"></span>{e(t)}</div>' for t, on in items)
    st.markdown(f'<div class="checks">{inner}</div>', unsafe_allow_html=True)


def kpi_grid(cells: List[Tuple[str, str]]):
    inner = "".join(f'<div class="kcell"><div class="k">{e(k)}</div><div class="v">{e(v)}</div></div>'
                    for k, v in cells)
    st.markdown(f'<div class="kgrid">{inner}</div>', unsafe_allow_html=True)


def opt_head(left: str, right: str):
    st.markdown(f'<div class="opt-head"><span>{e(left)}</span><span>{e(right)}</span></div>', unsafe_allow_html=True)


def route_card(title: str, stats: List[Tuple[str, str]], note: str, note_kind: str, badge: str = "",
               badge_kind: str = "", selected: bool = False) -> str:
    b = f'<span class="badge {badge_kind}">{e(badge)}</span>' if badge else ""
    s = "".join(f'<div><div class="k">{e(k)}</div><div class="v">{e(v)}</div></div>' for k, v in stats)
    icon = "✓ " if note_kind == "good" else ("⚠ " if note_kind in ("bad", "warn") else "")
    return (f'<div class="rcard {"sel" if selected else ""}"><div class="top"><span><span class="radio"></span>'
            f'{e(title)}</span>{b}</div><div class="stats">{s}</div>'
            f'<div class="note {note_kind}">{icon}{e(note)}</div></div>')


def legend(items: List[Tuple[str, str]]):
    inner = "".join(f'<span><span class="dot" style="background:{col}"></span>{e(t)}</span>' for t, col in items)
    st.markdown(f'<div class="legend">{inner}</div>', unsafe_allow_html=True)


def empty(text: str):
    st.markdown(f'<div class="empty">{e(text)}</div>', unsafe_allow_html=True)
