"""ReportLab PDF report generator with vector allocation ribbon, fan chart, and mandatory disclosures."""

from __future__ import annotations

import datetime as dt
import html
import io
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

DISCLOSURE_TEXT = (
    "Mutual fund investments are subject to market risks. Past performance may or may not be sustained "
    "in the future. Read all scheme-related documents carefully before investing."
)
EDUCATIONAL_NOTE = (
    "Projections come from simulated markets and are not a promise or personalised investment advice. "
    "Bluestock is a research and educational decision-support tool."
)

INK = colors.HexColor("#151B2B")
COBALT = colors.HexColor("#2147B8")
COBALT_2 = colors.HexColor("#4E72D6")
COBALT_3 = colors.HexColor("#8FA8E6")
TINT = colors.HexColor("#E8EDFA")
RULE = colors.HexColor("#DCE1EB")
MUTED = colors.HexColor("#667085")
PAPER = colors.HexColor("#F2F4F8")
GAIN = colors.HexColor("#0D5E52")
LOSS = colors.HexColor("#B5453A")


def _register_fonts() -> tuple[str, str]:
    """Register local serif and sans TTF fonts if available; otherwise fall back to built-in Helvetica."""
    fonts_dir = Path("app/assets/fonts")
    serif_ttf = fonts_dir / "source_serif_4_600.ttf"
    sans_ttf = fonts_dir / "hanken_grotesk_400.ttf"
    sans_bold = fonts_dir / "hanken_grotesk_600.ttf"
    if serif_ttf.exists() and sans_ttf.exists():
        if "BluestockSerif" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("BluestockSerif", str(serif_ttf)))
        if "BluestockSans" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("BluestockSans", str(sans_ttf)))
        if sans_bold.exists() and "BluestockSansBold" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("BluestockSansBold", str(sans_bold)))
        return "BluestockSerif", "BluestockSans"
    return "Times-Bold", "Helvetica"


def format_inr_short(value: float) -> str:
    """Format INR currency using Indian lakh and crore convention."""
    sign = "-" if value < 0 else ""
    v = abs(float(value))
    if v >= 1e7:
        return f"{sign}Rs {v / 1e7:.2f} Cr"
    if v >= 1e5:
        return f"{sign}Rs {v / 1e5:.1f} L"
    return f"{sign}Rs {v:,.0f}"


def _allocation_ribbon_drawing(weights: list[float], width: float = 460, height: float = 26) -> Drawing:
    d = Drawing(width, height)
    palette = [COBALT, COBALT_2, COBALT_3, colors.HexColor("#B6C7EE"), colors.HexColor("#D4DFF6")]
    x = 0.0
    total = sum(weights) or 1.0
    for idx, w in enumerate(weights):
        seg_w = (w / total) * width
        fill = palette[min(idx, len(palette) - 1)]
        d.add(Rect(x, 2, max(seg_w - 1.5, 1.0), height - 4, fillColor=fill, strokeColor=colors.white, strokeWidth=1))
        if seg_w >= 30:
            txt_col = colors.white if idx < 2 else INK
            d.add(String(x + 6, 9, f"{w * 100:.0f}%", fontSize=8.5, fillColor=txt_col))
        x += seg_w
    return d


def _fan_chart_drawing(sim_summary: dict[str, Any], width: float = 460, height: float = 165) -> Drawing:
    d = Drawing(width, height)
    p5 = np.asarray(sim_summary["p5"], dtype=float)
    p25 = np.asarray(sim_summary["p25"], dtype=float)
    p50 = np.asarray(sim_summary["p50"], dtype=float)
    p75 = np.asarray(sim_summary["p75"], dtype=float)
    p95 = np.asarray(sim_summary["p95"], dtype=float)
    inv = np.asarray(sim_summary.get("invested_curve", np.linspace(p50[0], p50[0], len(p50))), dtype=float)

    n = len(p50)
    x0, y0, pw, ph = 42.0, 22.0, width - 80.0, height - 36.0
    y_min = 0.0
    y_max = max(float(p95.max()) * 1.08, 1.0)

    def sx(i: int) -> float:
        return x0 + (i / max(n - 1, 1)) * pw

    def sy(val: float) -> float:
        return y0 + ((val - y_min) / (y_max - y_min)) * ph

    # Grid lines
    for frac in (0.25, 0.5, 0.75, 1.0):
        yv = y_min + frac * (y_max - y_min)
        yy = sy(yv)
        d.add(Rect(x0, yy, pw, 0.4, fillColor=RULE, strokeColor=None))
        d.add(String(2, yy - 3, format_inr_short(yv).replace("Rs ", ""), fontSize=7, fillColor=MUTED))

    # 5-95 band polygon
    pts_outer = []
    for i in range(n):
        pts_outer.extend([sx(i), sy(float(p95[i]))])
    for i in range(n - 1, -1, -1):
        pts_outer.extend([sx(i), sy(float(p5[i]))])
    d.add(Polygon(pts_outer, fillColor=colors.HexColor("#E4EBFB"), strokeColor=None))

    # 25-75 band polygon
    pts_inner = []
    for i in range(n):
        pts_inner.extend([sx(i), sy(float(p75[i]))])
    for i in range(n - 1, -1, -1):
        pts_inner.extend([sx(i), sy(float(p25[i]))])
    d.add(Polygon(pts_inner, fillColor=colors.HexColor("#BCCCEF"), strokeColor=None))

    # Median and invested lines via LinePlot
    lp = LinePlot()
    lp.x = x0
    lp.y = y0
    lp.width = pw
    lp.height = ph
    lp.data = [
        [(i, float(p50[i])) for i in range(n)],
        [(i, float(inv[i])) for i in range(n)],
    ]
    lp.xValueAxis.visible = 0
    lp.yValueAxis.visible = 0
    lp.yValueAxis.valueMin = y_min
    lp.yValueAxis.valueMax = y_max
    lp.xValueAxis.valueMin = 0
    lp.xValueAxis.valueMax = max(n - 1, 1)
    lp.lines[0].strokeColor = COBALT
    lp.lines[0].strokeWidth = 2.0
    lp.lines[1].strokeColor = MUTED
    lp.lines[1].strokeWidth = 1.0
    lp.lines[1].strokeDashArray = [3, 3]
    d.add(lp)

    # End labels
    d.add(String(x0 + pw + 4, sy(float(p95[-1])) - 3, "95th", fontSize=7.5, fillColor=MUTED))
    d.add(String(x0 + pw + 4, sy(float(p50[-1])) - 3, "Median", fontSize=7.5, fillColor=COBALT))
    d.add(String(x0 + pw + 4, sy(float(p5[-1])) - 3, "5th", fontSize=7.5, fillColor=MUTED))
    return d


def generate_portfolio_pdf(
    portfolio_name: str,
    funds_df: pd.DataFrame,
    weights: list[float] | np.ndarray,
    opt_info: dict[str, Any],
    sim_summary: dict[str, Any],
    model_summary: dict[str, Any] | None = None,
    sections: dict[str, bool] | None = None,
    sip_amount: float = 15000.0,
    asof_date: str | None = None,
    is_synthetic_data: bool = False,
) -> bytes:
    """Generate a Bluestock PDF portfolio review; mandatory market-risk disclosures are always included."""
    sec = {
        "summary": True,
        "risk_return": True,
        "outlook": True,
        "fund_details": True,
        "model_method": False,
        "disclosures": True,
    }
    if sections:
        sec.update(sections)

    serif_font, sans_font = _register_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"{portfolio_name}: portfolio review",
    )

    styles = getSampleStyleSheet()
    title_st = ParagraphStyle("BsTitle", parent=styles["Normal"], fontName=serif_font, fontSize=20, leading=24, textColor=INK)
    h2_st = ParagraphStyle("BsH2", parent=styles["Normal"], fontName=sans_font, fontSize=11.5, leading=15, textColor=INK, spaceBefore=8, spaceAfter=4)
    body_st = ParagraphStyle("BsBody", parent=styles["Normal"], fontName=sans_font, fontSize=9.2, leading=13, textColor=INK)
    muted_st = ParagraphStyle("BsMuted", parent=styles["Normal"], fontName=sans_font, fontSize=8.5, leading=12, textColor=MUTED)
    kpi_lbl = ParagraphStyle("BsKpiL", parent=styles["Normal"], fontName=sans_font, fontSize=8, textColor=MUTED)
    kpi_val = ParagraphStyle("BsKpiV", parent=styles["Normal"], fontName=serif_font, fontSize=14, textColor=INK)

    story: list[Any] = []
    date_label = asof_date or dt.date.today().strftime("%d %b %Y")

    # Header bar
    hdr = Table(
        [[Paragraph("<b>Bluestock</b>", body_st), Paragraph(html.escape(date_label, quote=False), muted_st)]],
        colWidths=[130 * mm, 44 * mm],
    )
    hdr.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "RIGHT"), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(hdr)
    story.append(Paragraph(f"{html.escape(str(portfolio_name), quote=False)}: portfolio review", title_st))
    n_funds = len(funds_df)
    months = len(sim_summary["p50"]) - 1
    years_lbl = f"{months // 12}-year" if months % 12 == 0 else f"{months}-month"
    prov_note = " (includes synthetic demo/sample data)" if is_synthetic_data else " (real AMFI/MFAPI data)"
    story.append(
        Paragraph(
            f"{n_funds} funds, monthly SIP of {format_inr_short(sip_amount)}, {years_lbl} outlook{prov_note}",
            muted_st,
        )
    )
    story.append(Spacer(1, 8))

    w_list = [float(x) for x in weights]

    if sec.get("summary", True):
        story.append(Paragraph("Suggested allocation mix", h2_st))
        story.append(_allocation_ribbon_drawing(w_list))
        story.append(Spacer(1, 8))

        kpis = Table(
            [
                [
                    Paragraph("Expected return", kpi_lbl),
                    Paragraph("Annual volatility", kpi_lbl),
                    Paragraph(f"Median in {years_lbl}", kpi_lbl),
                    Paragraph("Sharpe ratio", kpi_lbl),
                ],
                [
                    Paragraph(f"{opt_info.get('ret', 0.0) * 100:.1f}%", kpi_val),
                    Paragraph(f"{opt_info.get('vol', 0.0) * 100:.1f}%", kpi_val),
                    Paragraph(format_inr_short(sim_summary.get("terminal_median", 0.0)), kpi_val),
                    Paragraph(f"{opt_info.get('sharpe', 0.0):.2f}", kpi_val),
                ],
            ],
            colWidths=[43 * mm] * 4,
        )
        kpis.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.6, RULE),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE),
                    ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(kpis)
        story.append(Spacer(1, 8))

    if sec.get("risk_return", True):
        story.append(Paragraph("Risk and return comparison", h2_st))
        eq = opt_info.get("equal_weight", {})
        rr_rows = [
            ["Measure", "Equal-weight mix", "Suggested mix"],
            ["Expected annual return", f"{eq.get('ret', 0.0) * 100:.1f}%", f"{opt_info.get('ret', 0.0) * 100:.1f}%"],
            ["Annual volatility", f"{eq.get('vol', 0.0) * 100:.1f}%", f"{opt_info.get('vol', 0.0) * 100:.1f}%"],
            ["Sharpe ratio", f"{eq.get('sharpe', 0.0):.2f}", f"{opt_info.get('sharpe', 0.0):.2f}"],
            ["95% Value-at-Risk (loss vs invested)", "-", format_inr_short(sim_summary.get("var95", 0.0))],
            ["95% Conditional VaR", "-", format_inr_short(sim_summary.get("cvar95", 0.0))],
            ["Median max drawdown", "-", f"{sim_summary.get('max_dd_median', 0.0) * 100:.1f}%"],
        ]
        rr_tbl = Table(rr_rows, colWidths=[74 * mm, 50 * mm, 50 * mm])
        rr_tbl.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), sans_font),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(rr_tbl)
        story.append(Spacer(1, 8))

    if sec.get("outlook", True):
        story.append(Paragraph(f"{years_lbl.capitalize()} simulated wealth outlook", h2_st))
        story.append(_fan_chart_drawing(sim_summary))
        p_rows = [
            ["Scenario", "Projected terminal value"],
            ["Good market (95th percentile)", format_inr_short(float(sim_summary["p95"][-1]))],
            ["Above average (75th percentile)", format_inr_short(float(sim_summary["p75"][-1]))],
            ["Typical (median)", format_inr_short(float(sim_summary["p50"][-1]))],
            ["Below average (25th percentile)", format_inr_short(float(sim_summary["p25"][-1]))],
            ["Poor market (5th percentile)", format_inr_short(float(sim_summary["p5"][-1]))],
        ]
        p_tbl = Table(p_rows, colWidths=[104 * mm, 70 * mm])
        p_tbl.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), sans_font),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                    ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ]
            )
        )
        story.append(p_tbl)
        story.append(Spacer(1, 8))

    if sec.get("fund_details", True) and not funds_df.empty:
        story.append(Paragraph("Fund-by-fund details", h2_st))
        f_rows = [["Scheme", "Category", "Suggested weight", "Model score", "Expense ratio"]]
        for idx, row in funds_df.reset_index(drop=True).iterrows():
            wt = w_list[idx] if idx < len(w_list) else 0.0
            prob = row.get("prob_outperform")
            prob_txt = f"{float(prob) * 100:.0f}%" if pd.notna(prob) else "N/A"
            er = row.get("expense_ratio")
            er_txt = f"{float(er):.2f}%" if pd.notna(er) else "-"
            f_rows.append(
                [
                    Paragraph(html.escape(str(row.get("scheme_name", ""))[:45], quote=False), body_st),
                    str(row.get("category", "-")),
                    f"{wt * 100:.1f}%",
                    prob_txt,
                    er_txt,
                ]
            )
        f_tbl = Table(f_rows, colWidths=[72 * mm, 32 * mm, 28 * mm, 22 * mm, 20 * mm])
        f_tbl.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), sans_font),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                    ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                    ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(f_tbl)
        story.append(Spacer(1, 8))

    if sec.get("model_method", False):
        story.append(Paragraph("How the model was tested", h2_st))
        m_info = model_summary or {}
        metrics = m_info.get("metrics", {})
        bal_acc = metrics.get("balanced_acc")
        base_acc = metrics.get("baseline_acc")
        auc_val = metrics.get("auc")
        acc_str = f"{bal_acc * 100:.1f}%" if bal_acc is not None else "Measured on walk-forward folds"
        base_str = f"{base_acc * 100:.1f}%" if base_acc is not None else "50.0%"
        auc_str = f"{auc_val:.3f}" if auc_val is not None else "N/A"
        story.append(
            Paragraph(
                f"Selection scores come from a balanced Random Forest evaluated using expanding walk-forward folds "
                f"with an embargo equal to the label horizon ({m_info.get('horizon', 36)} months). "
                f"Cross-validated balanced accuracy: {acc_str} (majority-class baseline: {base_str}, ROC-AUC: {auc_str}). "
                f"Optimisation shrinks expected returns halfway toward the cross-sectional mean and uses Ledoit-Wolf shrinkage covariance.",
                body_st,
            )
        )
        story.append(Spacer(1, 8))

    # Mandatory non-removable disclosure block (FR-22 / FR-23)
    story.append(Spacer(1, 6))
    disc_box = Table(
        [[Paragraph(f"<b>Important disclosures</b><br/>{EDUCATIONAL_NOTE}<br/>{DISCLOSURE_TEXT}", muted_st)]],
        colWidths=[174 * mm],
    )
    disc_box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.7, RULE),
                ("BACKGROUND", (0, 0), (-1, -1), PAPER),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(disc_box)

    doc.build(story)
    return buf.getvalue()
