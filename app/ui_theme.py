"""Design system tokens, local typography, Indian formatting, and signature Plotly/HTML components."""

from __future__ import annotations

import base64
import html
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

TOKENS = {
    "ink": "#151B2B",
    "cobalt": "#2147B8",
    "cobalt_2": "#4E72D6",
    "cobalt_3": "#8FA8E6",
    "tint": "#E8EDFA",
    "paper": "#F2F4F8",
    "sidebar": "#E7EBF3",
    "sheet": "#FFFFFF",
    "rule": "#DCE1EB",
    "muted": "#667085",
    "gain": "#12806F",
    "gain_chip_bg": "#E4F3F0",
    "gain_chip_fg": "#0D5E52",  # >= 4.5:1 contrast on pale green
    "loss": "#B5453A",
    "loss_chip_bg": "#FCECEB",
    "loss_chip_fg": "#962D23",
    "amber": "#B7791F",
    "amber_chip_bg": "#FDF3E7",
    "amber_chip_fg": "#8A530D",
}

DISCLOSURE_TEXT = (
    "Mutual fund investments are subject to market risks. Past performance may or may not be sustained "
    "in the future. Read all scheme-related documents carefully before investing."
)


def format_indian_int(n: float) -> str:
    """Format an integer with Indian comma grouping (e.g., 2,00,00,000)."""
    neg = n < 0
    s = str(abs(round(n)))
    if len(s) <= 3:
        res = s
    else:
        last3 = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        res = ",".join(reversed(groups)) + "," + last3
    return f"-{res}" if neg else res


def format_currency(amount: float | None, style: str = "lakh_crore", short: bool = True, signed: bool = False) -> str:
    """Format INR amounts in Indian lakh/crore or millions convention."""
    if amount is None or (isinstance(amount, float) and np.isnan(amount)):
        return "-"
    val = float(amount)
    prefix = "+" if signed and val > 0 else ("-" if val < 0 else "")
    av = abs(val)
    if not short:
        return f"{prefix}₹{format_indian_int(av)}"
    if style == "millions":
        if av >= 1e6:
            return f"{prefix}₹{av / 1e6:.2f} M"
        return f"{prefix}₹{format_indian_int(av)}"
    if av >= 1e7:
        return f"{prefix}₹{av / 1e7:.2f} Cr"
    if av >= 1e5:
        return f"{prefix}₹{av / 1e5:.1f} L"
    return f"{prefix}₹{format_indian_int(av)}"


def format_pct(val: float | None, decimals: int = 1, signed: bool = False) -> str:
    """Format a decimal fraction as percentage string with optional explicit sign."""
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return "-"
    pct = float(val) * 100.0
    if signed:
        if pct > 0:
            return f"+{pct:.{decimals}f}%"
        if pct < 0:
            return f"-{abs(pct):.{decimals}f}%"
    return f"{pct:.{decimals}f}%"


@st.cache_resource
def _font_face_css() -> str:
    """Load local TTF font files as base64 @font-face declarations."""
    fonts_dir = Path("app/assets/fonts")
    mapping = [
        ("Source Serif Pro", "source_serif_4_600.ttf", 600),
        ("Source Serif 4", "source_serif_4_600.ttf", 600),
        ("Source Serif Pro", "source_serif_4_700.ttf", 700),
        ("Hanken Grotesk", "hanken_grotesk_400.ttf", 400),
        ("Hanken Grotesk", "hanken_grotesk_500.ttf", 500),
        ("Hanken Grotesk", "hanken_grotesk_600.ttf", 600),
        ("Source Sans Pro", "source_sans_3_400.ttf", 400),
        ("Source Sans 3", "source_sans_3_400.ttf", 400),
        ("Source Sans Pro", "source_sans_3_600.ttf", 600),
    ]
    blocks = []
    for family, filename, weight in mapping:
        fp = fonts_dir / filename
        if fp.exists():
            b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
            blocks.append(
                f"@font-face {{ font-family: '{family}'; font-weight: {weight}; font-style: normal; "
                f"font-display: swap; src: url(data:font/ttf;base64,{b64}) format('truetype'); }}"
            )
    return "\n".join(blocks)


def inject_theme_css() -> None:
    """Inject design system CSS, local fonts, flat panel cards, sidebar geometry, and accessibility rules."""
    fonts_css = _font_face_css()
    css = f"""
    <style>
    {fonts_css}
    :root {{
      --bs-ink: {TOKENS['ink']};
      --bs-cobalt: {TOKENS['cobalt']};
      --bs-cobalt-2: {TOKENS['cobalt_2']};
      --bs-cobalt-3: {TOKENS['cobalt_3']};
      --bs-tint: {TOKENS['tint']};
      --bs-paper: {TOKENS['paper']};
      --bs-sidebar: {TOKENS['sidebar']};
      --bs-sheet: {TOKENS['sheet']};
      --bs-rule: {TOKENS['rule']};
      --bs-muted: {TOKENS['muted']};
      --bs-gain: {TOKENS['gain']};
      --bs-loss: {TOKENS['loss']};
      --bs-amber: {TOKENS['amber']};
    }}
    html, body, [class*="stApp"] {{
      background-color: var(--bs-paper) !important;
      color: var(--bs-ink) !important;
      font-family: 'Hanken Grotesk', -apple-system, BlinkMacSystemFont, sans-serif !important;
    }}
    @media (min-width: 1101px) {{
      header[data-testid="stHeader"], div[data-testid="stToolbar"] {{
        background: transparent !important;
        height: 0 !important;
        min-height: 0 !important;
      }}
      .st-key-bs_mobile_topbar {{
        display: none !important;
      }}
      section[data-testid="stSidebar"] {{
        min-width: 236px !important;
        max-width: 236px !important;
        width: 236px !important;
      }}
    }}
    @media (max-width: 1100px) {{
      header[data-testid="stHeader"] {{
        background: var(--bs-paper) !important;
        height: 2.75rem !important;
        min-height: 2.75rem !important;
      }}
      div[data-testid="stToolbar"] {{
        display: none !important;
      }}
      .block-container {{
        padding: 16px 20px 24px 20px !important;
      }}
      .bs-table {{
        display: block;
        width: 100%;
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
      }}
    }}
    section[data-testid="stSidebar"] {{
      background-color: var(--bs-sidebar) !important;
      border-right: 1px solid var(--bs-rule) !important;
    }}
    section[data-testid="stSidebar"] > div {{
      padding: 12px 12px 10px 12px !important;
    }}
    section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{
      gap: 0.10rem !important;
    }}
    section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {{
      margin-bottom: 0 !important;
    }}
    .block-container {{
      padding-top: 24px !important;
      padding-left: 40px !important;
      padding-right: 40px !important;
      padding-bottom: 24px !important;
      max-width: 1204px !important;
    }}
    div[data-testid="stVerticalBlockBorderWrapper"] {{
      background-color: var(--bs-sheet) !important;
      border: 1px solid var(--bs-rule) !important;
      border-radius: 3px !important;
      box-shadow: none !important;
      padding: 18px 20px !important;
    }}
    /* Disabled checked switch (mandatory report disclosure toggle) stays visibly active in Cobalt */
    div[data-testid="stCheckbox"]:has(input:checked:disabled) label > div:first-of-type {{
      background-color: var(--bs-cobalt) !important;
      opacity: 0.72 !important;
    }}
    div[data-testid="stCheckbox"]:has(input:checked:disabled) label > div:first-of-type > div {{
      background-color: #FFFFFF !important;
    }}
    /* Primary and secondary buttons */
    button[kind="primary"], div[data-testid="stDownloadButton"] button {{
      background-color: var(--bs-cobalt) !important;
      border: 1px solid var(--bs-cobalt) !important;
      color: #FFFFFF !important;
      border-radius: 3px !important;
      font-weight: 500 !important;
      font-size: 13px !important;
      box-shadow: none !important;
    }}
    button[kind="secondary"] {{
      background-color: var(--bs-sheet) !important;
      border: 1px solid var(--bs-rule) !important;
      color: var(--bs-ink) !important;
      border-radius: 3px !important;
      font-weight: 500 !important;
      font-size: 13px !important;
      box-shadow: none !important;
    }}
    /* Sidebar navigation button styling via st.container(key=...) */
    section[data-testid="stSidebar"] [class*="st-key-bs_nav_"] button {{
      width: 100%;
      min-height: 25px !important;
      height: auto !important;
      justify-content: flex-start !important;
      text-align: left !important;
      border: none !important;
      border-radius: 3px !important;
      padding: 3px 10px !important;
      font-size: 13px !important;
      margin: 0 !important;
      box-shadow: none !important;
    }}
    section[data-testid="stSidebar"] [class*="st-key-bs_nav_"] button > div,
    section[data-testid="stSidebar"] [class*="st-key-bs_nav_"] button [data-testid="stMarkdownContainer"],
    section[data-testid="stSidebar"] [class*="st-key-bs_nav_"] button p {{
      width: 100% !important;
      text-align: left !important;
      justify-content: flex-start !important;
      margin: 0 !important;
    }}
    section[data-testid="stSidebar"] [class*="st-key-bs_nav_btn"] button {{
      background: transparent !important;
      border-left: 2.5px solid transparent !important;
      font-weight: 400 !important;
      color: var(--bs-ink) !important;
    }}
    section[data-testid="stSidebar"] [class*="st-key-bs_nav_btn"] button:hover {{
      background-color: rgba(33, 71, 184, 0.08) !important;
    }}
    section[data-testid="stSidebar"] [class*="st-key-bs_nav_btn"] button:focus:not(:focus-visible) {{
      background: transparent !important;
    }}
    section[data-testid="stSidebar"] [class*="st-key-bs_nav_active"] button {{
      background-color: #DCE3F5 !important;
      border-left: 2.5px solid var(--bs-cobalt) !important;
      font-weight: 600 !important;
      color: var(--bs-cobalt) !important;
    }}
    .bs-page-title {{
      font-family: 'Source Serif Pro', 'Source Serif 4', Georgia, serif;
      font-weight: 600;
      font-size: 31px;
      line-height: 1.15;
      color: var(--bs-ink);
      margin: 0 0 4px 0;
    }}
    .bs-page-sub {{
      font-family: 'Hanken Grotesk', sans-serif;
      font-size: 13.5px;
      color: var(--bs-muted);
      margin: 0 0 18px 0;
    }}
    .bs-panel-title {{
      font-family: 'Hanken Grotesk', sans-serif;
      font-weight: 600;
      font-size: 14.5px;
      color: var(--bs-ink);
      margin: 0 0 2px 0;
    }}
    .bs-panel-sub {{
      font-family: 'Hanken Grotesk', sans-serif;
      font-size: 12.5px;
      color: var(--bs-muted);
      margin: 0 0 12px 0;
    }}
    .bs-kpi-label {{
      font-size: 12px;
      color: var(--bs-muted);
      margin-bottom: 2px;
    }}
    .bs-kpi-value {{
      font-family: 'Source Serif Pro', 'Source Serif 4', Georgia, serif;
      font-weight: 600;
      font-size: 30px;
      line-height: 1.1;
      font-variant-numeric: tabular-nums;
      color: var(--bs-ink);
    }}
    .bs-kpi-hero {{
      font-family: 'Source Serif Pro', 'Source Serif 4', Georgia, serif;
      font-weight: 600;
      font-size: 42px;
      line-height: 1.05;
      font-variant-numeric: tabular-nums;
      color: var(--bs-cobalt);
    }}
    .bs-table {{
      width: 100%;
      border-collapse: collapse;
      font-family: 'Source Sans Pro', 'Source Sans 3', sans-serif;
      font-variant-numeric: tabular-nums;
      font-size: 12.5px;
    }}
    .bs-table th {{
      text-align: left;
      font-weight: 500;
      color: var(--bs-muted);
      font-size: 11.5px;
      padding: 6px 8px 8px 8px;
      border-bottom: 1px solid var(--bs-rule);
    }}
    .bs-table td {{
      padding: 9px 8px;
      border-bottom: 1px solid var(--bs-rule);
      vertical-align: middle;
      color: var(--bs-ink);
    }}
    .bs-table tr:last-child td {{
      border-bottom: none;
    }}
    .bs-chip {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 3px;
      font-size: 11.5px;
      font-weight: 600;
      line-height: 1.4;
      white-space: nowrap;
    }}
    .bs-chip-gain {{ background: {TOKENS['gain_chip_bg']}; color: {TOKENS['gain_chip_fg']}; }}
    .bs-chip-amber {{ background: {TOKENS['amber_chip_bg']}; color: {TOKENS['amber_chip_fg']}; }}
    .bs-chip-loss {{ background: {TOKENS['loss_chip_bg']}; color: {TOKENS['loss_chip_fg']}; }}
    .bs-chip-tint {{ background: {TOKENS['tint']}; color: {TOKENS['cobalt']}; }}
    .bs-chip-muted {{ background: #EEF1F6; color: {TOKENS['ink']}; }}
    .bs-stale-banner {{
      background: {TOKENS['amber_chip_bg']};
      border: 1px solid #E8CFA8;
      color: {TOKENS['amber_chip_fg']};
      border-radius: 3px;
      padding: 8px 14px;
      font-size: 13px;
      margin-bottom: 14px;
    }}
    .bs-disclosure-footer {{
      border-top: 1px solid var(--bs-rule);
      margin-top: 20px;
      padding-top: 10px;
      font-size: 12px;
      color: var(--bs-muted);
    }}
    @media (max-width: 700px) {{
      .block-container {{
        padding: 10px 12px 18px 12px !important;
      }}
      div[data-testid="stVerticalBlockBorderWrapper"] {{
        padding: 14px 14px !important;
      }}
      div[data-testid="stHorizontalBlock"] {{
        flex-direction: column !important;
        gap: 12px !important;
      }}
      div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {{
        width: 100% !important;
        min-width: 100% !important;
        flex: 1 1 100% !important;
      }}
      .bs-page-title {{ font-size: 24px !important; }}
      .bs-kpi-hero {{ font-size: 32px !important; }}
      .bs-kpi-value {{ font-size: 22px !important; }}
      .bs-table {{
        display: block;
        width: 100%;
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
        white-space: nowrap;
      }}
    }}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)


def esc(val: Any) -> str:
    """Escape dynamic text cleanly before embedding into HTML snippets."""
    return html.escape("" if val is None else str(val), quote=True)


def format_scheme_name(
    name: str | None,
    plan: str | None = None,
    max_len: int = 38,
    include_plan: bool = False,
) -> str:
    """Shorten noisy AMFI scheme names at word boundaries without mid-word clipping."""
    txt = re.sub(r"\s*\(erstwhile[^)]*\)", "", str(name or ""), flags=re.IGNORECASE).strip()
    txt = re.sub(r"\s{2,}", " ", txt)
    suffix = ""
    if include_plan and plan and str(plan).strip().lower() not in txt.lower():
        suffix = f" · {str(plan).strip()}"
    budget = max(12, max_len - len(suffix))
    if len(txt) > budget:
        cut = txt[: max(1, budget - 1)]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        txt = cut.rstrip(" -–,") + "…"
    return f"{txt}{suffix}"


def chip_html(text: str, tone: str = "tint") -> str:
    """Render an accessible status/category chip."""
    cls = {
        "gain": "bs-chip-gain",
        "amber": "bs-chip-amber",
        "loss": "bs-chip-loss",
        "tint": "bs-chip-tint",
        "muted": "bs-chip-muted",
    }.get(tone, "bs-chip-tint")
    return f"<span class='bs-chip {cls}'>{esc(text)}</span>"


def probability_bar_html(prob: float | None) -> str:
    """Render inline probability bar with tabular percentage label."""
    if prob is None or (isinstance(prob, float) and np.isnan(prob)):
        return chip_html("Under 3y · Not scored", "muted")
    pct = max(0.0, min(100.0, float(prob) * 100.0))
    return (
        "<div style='display:flex;align-items:center;gap:8px;'>"
        "<div style='flex:1;min-width:64px;height:6px;background:#EEF1F7;border-radius:2px;overflow:hidden;'>"
        f"<div style='width:{pct:.1f}%;height:100%;background:{TOKENS['cobalt']};'></div>"
        "</div>"
        f"<span style='font-weight:600;min-width:34px;text-align:right;'>{pct:.0f}%</span>"
        "</div>"
    )


def peer_range_bar_html(val: float | None, q25: float | None, q75: float | None, vmin: float | None, vmax: float | None) -> str:
    """Render peer interquartile band with vertical tick for the fund."""
    if val is None or q25 is None or q75 is None or vmin is None or vmax is None or vmax <= vmin:
        return "<span style='color:#667085;'>-</span>"
    span = vmax - vmin
    left_band = max(0.0, min(100.0, (q25 - vmin) / span * 100.0))
    right_band = max(left_band, min(100.0, (q75 - vmin) / span * 100.0))
    tick = max(2.0, min(98.0, (val - vmin) / span * 100.0))
    return (
        "<div style='position:relative;width:100%;min-width:96px;height:14px;'>"
        "<div style='position:absolute;top:5px;left:0;right:0;height:4px;background:#EEF1F7;border-radius:1px;'></div>"
        f"<div style='position:absolute;top:4px;left:{left_band:.1f}%;width:{max(2.0, right_band - left_band):.1f}%;height:6px;background:#B5C7F2;border-radius:1px;'></div>"
        f"<div style='position:absolute;top:1px;left:{tick:.1f}%;width:2px;height:12px;background:{TOKENS['ink']};'></div>"
        "</div>"
    )


def allocation_ribbon_html(weights: list[float], names: list[str] | None = None) -> str:
    """Render a single stacked horizontal allocation ribbon sorted largest to smallest."""
    palette = [TOKENS["cobalt"], TOKENS["cobalt_2"], TOKENS["cobalt_3"], "#B6C7EE", "#CEDAF5", "#DCE5F8", "#E6ECF9", "#EFF3FC"]
    items = list(zip(weights, names or [f"Fund {i + 1}" for i in range(len(weights))]))
    items.sort(key=lambda x: -x[0])
    total = sum(w for w, _ in items) or 1.0
    segs = []
    for idx, (w, nm) in enumerate(items):
        pct = (w / total) * 100.0
        bg = palette[min(idx, len(palette) - 1)]
        fg = "#FFFFFF" if idx < 2 else TOKENS["ink"]
        lbl = f"{pct:.0f}%" if pct >= 8 else ""
        segs.append(
            f"<div title='{esc(nm)}: {pct:.1f}%' style='width:{pct:.2f}%;background:{bg};color:{fg};"
            "height:28px;display:flex;align-items:center;padding-left:8px;font-size:12px;font-weight:600;"
            "border-right:1.5px solid #FFFFFF;box-sizing:border-box;overflow:hidden;'>"
            f"{lbl}</div>"
        )
    return "<div style='display:flex;width:100%;border-radius:2px;overflow:hidden;margin:6px 0 12px 0;'>" + "".join(segs) + "</div>"


def render_page_header(title: str, subtitle: str, right_text: str | None = None) -> None:
    """Render standard screen title, subtitle, and optional right-aligned date/metadata."""
    col1, col2 = st.columns([4, 1.5])
    with col1:
        st.markdown(f"<h1 class='bs-page-title'>{esc(title)}</h1><div class='bs-page-sub'>{esc(subtitle)}</div>", unsafe_allow_html=True)
    with col2:
        if right_text:
            st.markdown(
                f"<div style='text-align:right;font-size:12.5px;color:{TOKENS['muted']};padding-top:12px;'>{esc(right_text)}</div>",
                unsafe_allow_html=True,
            )


def render_stale_banner(days_stale: int | None, max_nav_date: str | None) -> None:
    """Show stale-data warning banner above page title when latest NAV is > 2 days old."""
    if days_stale is not None and days_stale > 2:
        st.markdown(
            f"<div class='bs-stale-banner'>Prices were last updated {int(days_stale)} days ago ({esc(max_nav_date)}). "
            "Results may be out of date. Check <b>Data Quality Monitor</b> for the latest run.</div>",
            unsafe_allow_html=True,
        )


def render_disclosure_footer(is_synthetic_funds: bool = False, has_synthetic_sips: bool = True) -> None:
    """Render mandatory market-risk disclosure and data-provenance note on every analytical screen."""
    notes = []
    if is_synthetic_funds:
        notes.append("Synthetic demo NAV data active (not real fund performance).")
    else:
        notes.append("Historical NAVs sourced from AMFI / MFAPI, benchmarks from NSE/Yahoo, and industry SIP series from AMFI.")
    if has_synthetic_sips:
        notes.append("Sample SIP purchase rows are synthetic illustrations aligned to historical NAV dates.")
    notes.append("Educational and research tool only — not investment advice.")
    st.markdown(
        f"<div class='bs-disclosure-footer'><b>Market-risk disclosure:</b> {DISCLOSURE_TEXT} "
        f"<span style='color:{TOKENS['ink']};'>{' '.join(notes)}</span></div>",
        unsafe_allow_html=True,
    )


def plot_fan_chart(sim_summary: dict[str, Any], currency_style: str = "lakh_crore", height: int = 310) -> go.Figure:
    """Build signature Bluestock percentile fan chart with dashed invested trajectory."""
    months = len(sim_summary["p50"]) - 1
    x = np.arange(months + 1) / 12.0
    p5, p25, p50, p75, p95 = (
        sim_summary["p5"],
        sim_summary["p25"],
        sim_summary["p50"],
        sim_summary["p75"],
        sim_summary["p95"],
    )
    inv = sim_summary.get("invested_curve", np.full_like(p50, p50[0]))

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=p95, mode="lines", line={"width": 0}, showlegend=False, hoverinfo="skip"))
    fig.add_trace(
        go.Scatter(
            x=x, y=p5, mode="lines", line={"width": 0}, fill="tonexty",
            fillcolor="rgba(143, 168, 230, 0.25)", name="5th to 95th",
            hovertemplate="Year %{x:.1f}<br>5th: %{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(go.Scatter(x=x, y=p75, mode="lines", line={"width": 0}, showlegend=False, hoverinfo="skip"))
    fig.add_trace(
        go.Scatter(
            x=x, y=p25, mode="lines", line={"width": 0}, fill="tonexty",
            fillcolor="rgba(78, 114, 214, 0.35)", name="25th to 75th",
            hovertemplate="Year %{x:.1f}<br>25th: %{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x, y=inv, mode="lines",
            line={"color": TOKENS["muted"], "width": 1.4, "dash": "dot"},
            name="Money put in",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x, y=p50, mode="lines",
            line={"color": TOKENS["cobalt"], "width": 2.4},
            name="Median",
        )
    )

    years = months / 12.0
    fig.add_annotation(x=years, y=float(p95[-1]), text="95th", showarrow=False, xanchor="left", xshift=6, font={"size": 11, "color": TOKENS["muted"]})
    fig.add_annotation(x=years, y=float(p50[-1]), text="Median", showarrow=False, xanchor="left", xshift=6, font={"size": 11, "color": TOKENS["ink"]})
    fig.add_annotation(x=years, y=float(p5[-1]), text="5th", showarrow=False, xanchor="left", xshift=6, font={"size": 11, "color": TOKENS["muted"]})
    fig.add_annotation(x=years * 0.55, y=float(inv[int(months * 0.55)]), text="Money put in", showarrow=False, yshift=-14, font={"size": 11, "color": TOKENS["muted"]})

    max_y = max(float(p95.max()), 1.0)
    ticks = np.linspace(0, max_y, 5)
    tick_text = [format_currency(t, style=currency_style, short=True).replace("₹", "") for t in ticks]
    fig.update_layout(
        height=height,
        margin={"l": 48, "r": 56, "t": 12, "b": 34},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        showlegend=False,
        font={"family": "Source Sans Pro, Hanken Grotesk, sans-serif", "size": 11.5, "color": TOKENS["muted"]},
        xaxis={
            "tickmode": "array",
            "tickvals": list(range(round(years) + 1)),
            "ticktext": ["Now" if y == 0 else f"Year {y}" for y in range(round(years) + 1)],
            "showgrid": False,
            "zeroline": False,
            "linecolor": TOKENS["rule"],
            "fixedrange": True,
        },
        yaxis={
            "tickmode": "array",
            "tickvals": ticks,
            "ticktext": tick_text,
            "gridcolor": "#EDF1F7",
            "zeroline": False,
            "range": [0, max_y * 1.08],
            "fixedrange": True,
        },
    )
    return fig


def plot_rebased_comparison(fund_series: pd.Series, bm_series: pd.Series | None, fund_name: str, bm_name: str, height: int = 230) -> go.Figure:
    """Plot fund vs benchmark rebased to 100 at start of window."""
    fig = go.Figure()
    if not fund_series.empty:
        f_re = fund_series / float(fund_series.iloc[0]) * 100.0
        fig.add_trace(
            go.Scatter(
                x=f_re.index, y=f_re.values, mode="lines",
                line={"color": TOKENS["cobalt"], "width": 2.0},
                fill="tozeroy", fillcolor="rgba(33, 71, 184, 0.06)",
                name=fund_name,
            )
        )
    if bm_series is not None and not bm_series.empty:
        b_aligned = bm_series.reindex(fund_series.index).ffill().dropna()
        if not b_aligned.empty:
            b_re = b_aligned / float(b_aligned.iloc[0]) * 100.0
            fig.add_trace(
                go.Scatter(
                    x=b_re.index, y=b_re.values, mode="lines",
                    line={"color": "#7A869A", "width": 1.4, "dash": "dot"},
                    name=bm_name,
                )
            )
    fig.update_layout(
        height=height,
        margin={"l": 40, "r": 14, "t": 10, "b": 28},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        showlegend=False,
        font={"family": "Source Sans Pro, sans-serif", "size": 11, "color": TOKENS["muted"]},
        xaxis={"showgrid": False, "linecolor": TOKENS["rule"], "fixedrange": True},
        yaxis={"gridcolor": "#EDF1F7", "zeroline": False, "fixedrange": True},
    )
    return fig
