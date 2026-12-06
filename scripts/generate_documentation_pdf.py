"""Generate the updated v2.0 Bluestock Project Technical Documentation PDF cleanly via ReportLab."""

from __future__ import annotations

import os
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parent.parent
OUT_PDF = ROOT / "docs" / "Bluestock_Project_Documentation.pdf"
SCREENSHOTS_DIR = ROOT / "docs" / "screenshots"
SCHEMA_PATH = ROOT / "bluestock" / "schema.sql"

INK = colors.HexColor("#0F172A")
NAVY = colors.HexColor("#071129")
COBALT = colors.HexColor("#2147B8")
COBALT_LIGHT = colors.HexColor("#E8EDFA")
TEAL = colors.HexColor("#0D826F")
TEAL_LIGHT = colors.HexColor("#E3F5F1")
MUTED = colors.HexColor("#475569")
RULE = colors.HexColor("#CBD5E1")
PAPER = colors.HexColor("#F8FAFC")
AMBER = colors.HexColor("#9A5B13")
AMBER_LIGHT = colors.HexColor("#FFF8EB")


class BluestockDocTemplate(BaseDocTemplate):
    """Multi-pass ReportLab template capturing headings for an exact TOC."""

    def afterFlowable(self, flowable) -> None:
        if isinstance(flowable, Paragraph):
            style_name = flowable.style.name
            text = flowable.getPlainText()
            if style_name == "SectionHeading":
                key = f"sec_{len(text)}_{abs(hash(text))}"
                self.canv.bookmarkPage(key)
                self.notify("TOCEntry", (0, text, self.page, key))
            elif style_name == "SubHeading":
                key = f"sub_{len(text)}_{abs(hash(text))}"
                self.canv.bookmarkPage(key)
                self.notify("TOCEntry", (1, text, self.page, key))


def _on_cover(canvas, _doc) -> None:
    canvas.saveState()
    w, h = A4
    canvas.setFillColor(NAVY)
    canvas.rect(0, h - 78 * mm, w, 78 * mm, stroke=0, fill=1)
    canvas.setFillColor(COBALT)
    canvas.rect(0, h - 81 * mm, w, 3 * mm, stroke=0, fill=1)
    canvas.setFont("Helvetica", 8.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 12 * mm, "Bluestock Quantitative Analytics & Portfolio Intelligence · Technical Monograph v2.0")
    canvas.drawRightString(w - 18 * mm, 12 * mm, "github.com/Raghunath2604/BLUESTOCK")
    canvas.restoreState()


def _on_body(canvas, doc) -> None:
    canvas.saveState()
    w, h = A4
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.6)
    canvas.line(18 * mm, h - 16 * mm, w - 18 * mm, h - 16 * mm)
    canvas.line(18 * mm, 14 * mm, w - 18 * mm, 14 * mm)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, h - 13 * mm, "Bluestock v2.0 — Mutual Fund Predictive Analytics & Portfolio Intelligence Platform")
    canvas.drawRightString(w - 18 * mm, h - 13 * mm, "REVA University · Capstone & Production Reference")
    canvas.drawString(18 * mm, 9 * mm, "SEBI-Mindful Research System · Historical facts strictly separated from model signals and simulations")
    canvas.drawRightString(w - 18 * mm, 9 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "CoverEyebrow": ParagraphStyle("CoverEyebrow", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9.5, textColor=colors.HexColor("#93C5FD"), leading=13),
        "CoverTitle": ParagraphStyle("CoverTitle", parent=base["Title"], fontName="Helvetica-Bold", fontSize=20, leading=25, textColor=colors.white, alignment=0, spaceAfter=6),
        "CoverSub": ParagraphStyle("CoverSub", parent=base["Normal"], fontName="Helvetica", fontSize=11, leading=15, textColor=colors.HexColor("#E2E8F0")),
        "Author": ParagraphStyle("Author", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=11, leading=15, textColor=INK, spaceBefore=6),
        "Meta": ParagraphStyle("Meta", parent=base["Normal"], fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=MUTED),
        "TOCHeading": ParagraphStyle("TOCHeading", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=NAVY, spaceAfter=8),
        "SectionHeading": ParagraphStyle("SectionHeading", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=COBALT, spaceBefore=10, spaceAfter=5, keepWithNext=1),
        "SubHeading": ParagraphStyle("SubHeading", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14.5, textColor=NAVY, spaceBefore=7, spaceAfter=3, keepWithNext=1),
        "Body": ParagraphStyle("Body", parent=base["Normal"], fontName="Helvetica", fontSize=9.4, leading=13.8, textColor=INK, spaceAfter=5),
        "Bullet": ParagraphStyle("Bullet", parent=base["Normal"], fontName="Helvetica", fontSize=9.2, leading=13.2, textColor=INK, leftIndent=12, firstLineIndent=-8, spaceAfter=3),
        "Callout": ParagraphStyle("Callout", parent=base["Normal"], fontName="Helvetica", fontSize=9.0, leading=13.0, textColor=NAVY),
        "Caption": ParagraphStyle("Caption", parent=base["Normal"], fontName="Helvetica-Oblique", fontSize=8.3, leading=11.5, textColor=MUTED, alignment=1, spaceBefore=3, spaceAfter=8),
        "TableCell": ParagraphStyle("TableCell", parent=base["Normal"], fontName="Helvetica", fontSize=8.0, leading=10.8, textColor=INK),
        "TableHead": ParagraphStyle("TableHead", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.1, leading=10.8, textColor=colors.white),
        "Code": ParagraphStyle("Code", parent=base["Code"], fontName="Courier", fontSize=7.3, leading=9.8, textColor=NAVY, backColor=PAPER),
        "Eq": ParagraphStyle("Eq", parent=base["Normal"], fontName="Courier-Bold", fontSize=8.8, leading=12.5, textColor=NAVY, alignment=1, backColor=COBALT_LIGHT, borderPadding=5),
    }


def _callout(text: str, styles: dict[str, ParagraphStyle], bg=COBALT_LIGHT, border=COBALT) -> Table:
    tbl = Table([[Paragraph(text, styles["Callout"])]], colWidths=[174 * mm])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("BOX", (0, 0), (-1, -1), 0.75, border),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return tbl


def _styled_table(headers: list[str], rows: list[list[str]], col_widths_mm: list[float], styles: dict[str, ParagraphStyle]) -> Table:
    data = [[Paragraph(h, styles["TableHead"]) for h in headers]]
    for row in rows:
        data.append([Paragraph(c, styles["TableCell"]) for c in row])
    tbl = Table(data, colWidths=[w * mm for w in col_widths_mm], repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PAPER]),
                ("GRID", (0, 0), (-1, -1), 0.45, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


def _architecture_drawing() -> Drawing:
    d = Drawing(492, 165)
    d.add(Rect(0, 0, 492, 165, fillColor=PAPER, strokeColor=RULE, strokeWidth=0.8, rx=6, ry=6))
    boxes = [
        (12, 92, 108, 56, NAVY, "1. Public Data Feeds", "AMFI NAVAll · Scheme Master", "MFAPI · NSE TRI · Macro SIP"),
        (134, 92, 108, 56, COBALT, "2. Q1-Q11 Audit & DB", "Transactional Firewall", "SQLite WAL · 14 Tables"),
        (256, 92, 108, 56, TEAL, "3. Core Quant Engine", "17 Causal Features · RF/HGB", "SLSQP / ERC · 2.5k-10k MC"),
        (378, 92, 102, 56, NAVY, "4. Multi-Surface UI", "React 18 + Three.js", "FastAPI · Vercel · 16-Screen UI"),
        (134, 18, 108, 48, colors.HexColor("#1E3A8A"), "MLflow + Champion", "Nested Search & >1 SE", "12m/24m/36m/60m Registry"),
        (256, 18, 108, 48, colors.HexColor("#0F766E"), "Vercel Edge Bundle", "export_vercel_snapshot.py", "api/snapshot.json.gz (1.06 MB)"),
        (378, 18, 102, 48, colors.HexColor("#334155"), "Bluestock AI + PDF", "Deterministic Intent Router", "Gemini Flash · ReportLab A4"),
    ]
    for x, y, bw, bh, col, t1, t2, t3 in boxes:
        d.add(Rect(x, y, bw, bh, fillColor=col, strokeColor=colors.white, strokeWidth=0.8, rx=5, ry=5))
        d.add(String(x + 7, y + bh - 15, t1, fontName="Helvetica-Bold", fontSize=7.8, fillColor=colors.white))
        d.add(String(x + 7, y + bh - 28, t2, fontName="Helvetica", fontSize=6.8, fillColor=colors.HexColor("#E2E8F0")))
        d.add(String(x + 7, y + bh - 40, t3, fontName="Helvetica", fontSize=6.5, fillColor=colors.HexColor("#CBD5E1")))

    arrows = [(120, 120, 134, 120), (242, 120, 256, 120), (364, 120, 378, 120), (310, 92, 310, 66), (429, 92, 429, 66), (188, 92, 188, 66)]
    for x1, y1, x2, y2 in arrows:
        d.add(Line(x1, y1, x2, y2, strokeColor=COBALT, strokeWidth=1.3))
    return d


def _walk_forward_drawing() -> Drawing:
    d = Drawing(492, 126)
    d.add(Rect(0, 0, 492, 126, fillColor=PAPER, strokeColor=RULE, strokeWidth=0.8, rx=6, ry=6))
    d.add(String(12, 110, "Expanding Walk-Forward Validation with Horizon-Matched Embargo H (Zero Overlapping Labels)", fontName="Helvetica-Bold", fontSize=8.5, fillColor=NAVY))
    for fold in range(5):
        y = 88 - fold * 16
        train_w = 100 + fold * 36
        embargo_x = 56 + train_w
        test_x = embargo_x + 54
        d.add(String(12, y + 3, f"Fold {fold + 1}", fontName="Helvetica-Bold", fontSize=7.5, fillColor=INK))
        d.add(Rect(56, y, train_w, 10, fillColor=COBALT, strokeColor=None, rx=2, ry=2))
        d.add(Rect(embargo_x, y, 50, 10, fillColor=AMBER_LIGHT, strokeColor=AMBER, strokeWidth=0.6, rx=2, ry=2))
        d.add(Rect(test_x, y, 38, 10, fillColor=TEAL, strokeColor=None, rx=2, ry=2))
        d.add(String(embargo_x + 5, y + 2.5, "Embargo H", fontName="Helvetica", fontSize=6.2, fillColor=AMBER))
        tag = "Dev Tuning" if fold < 4 else "Untouched Holdout"
        d.add(String(test_x + 44, y + 2.5, tag, fontName="Helvetica-Bold", fontSize=6.8, fillColor=MUTED))
    d.add(Polygon([56, 12, 476, 12, 476, 14, 56, 14], fillColor=RULE, strokeColor=None))
    d.add(String(56, 3, "Chronological Time Axis (as-of month-ends; Splits[:-1] used for hyperparameter search; final fold held strictly out-of-sample)", fontName="Helvetica", fontSize=6.8, fillColor=MUTED))
    return d


def _image_block(filename: str, caption: str, styles: dict[str, ParagraphStyle], max_w_mm: float = 166, max_h_mm: float = 95) -> list:
    path = SCREENSHOTS_DIR / filename
    if not path.is_file():
        return []
    im = Image(str(path))
    iw, ih = float(im.imageWidth), float(im.imageHeight)
    scale = min((max_w_mm * mm) / max(iw, 1.0), (max_h_mm * mm) / max(ih, 1.0))
    im.drawWidth = iw * scale
    im.drawHeight = ih * scale
    im.hAlign = "CENTER"
    return [KeepTogether([im, Paragraph(caption, styles["Caption"])])]


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style)


def _b(text: str, styles: dict[str, ParagraphStyle]) -> Paragraph:
    return Paragraph(f"&bull;&nbsp;{text}", styles["Bullet"])


def build_pdf(out_path: Path = OUT_PDF) -> Path:
    """Compile complete Bluestock v2.0 project monograph PDF and return its path."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    styles = _build_styles()
    w, h = A4

    doc = BluestockDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=20 * mm,
        bottomMargin=18 * mm,
        title="Bluestock Technical Monograph & Engineering Reference (v2.0)",
        author="Raghunathareddy GR & Bluestock Contributors",
    )
    cover_frame = Frame(18 * mm, 18 * mm, w - 36 * mm, h - 32 * mm, id="cover")
    body_frame = Frame(18 * mm, 18 * mm, w - 36 * mm, h - 38 * mm, id="body")
    doc.addPageTemplates(
        [
            PageTemplate(id="Cover", frames=[cover_frame], onPage=_on_cover),
            PageTemplate(id="Body", frames=[body_frame], onPage=_on_body),
        ]
    )

    toc = TableOfContents()
    toc.dotsMinLevel = 0
    toc.levelStyles = [
        ParagraphStyle(fontName="Helvetica-Bold", fontSize=9.2, name="TOCL0", leftIndent=0, firstLineIndent=0, spaceBefore=3, leading=12, textColor=NAVY),
        ParagraphStyle(fontName="Helvetica", fontSize=8.5, name="TOCL1", leftIndent=14, firstLineIndent=0, spaceBefore=1, leading=11, textColor=MUTED),
    ]

    story: list = []

    # ---- COVER PAGE ----
    story.append(Spacer(1, 3 * mm))
    story.append(_p("PROJECT TECHNICAL MONOGRAPH · VERSION 2.0 (2026-12 PRODUCTION EDITION)", styles["CoverEyebrow"]))
    story.append(Spacer(1, 2 * mm))
    story.append(
        _p(
            "Bluestock: End-to-End Mutual Fund Predictive Analytics, Leakage-Safe Walk-Forward ML, Portfolio Optimization &amp; Serverless Intelligence Platform",
            styles["CoverTitle"],
        )
    )
    story.append(
        _p(
            "Full-stack architecture across Python 3.12, SQLite WAL, Scikit-Learn Ensembles, SciPy SLSQP / Risk Parity, 2,500–10,000-Path Block-Bootstrap Stress Testing, FastAPI, Vercel Edge Runtime, React 18 + Three.js, Grounded Gemini AI Copilot, and 16-Screen Streamlit Terminal.",
            styles["CoverSub"],
        )
    )
    story.append(Spacer(1, 14 * mm))
    story.append(_p("Raghunathareddy GR", styles["Author"]))
    story.append(
        _p(
            "Department of Artificial Intelligence and Machine Learning, REVA University, Bengaluru, India<br/>"
            "Source Repository: <b>github.com/Raghunath2604/BLUESTOCK</b> · License: MIT",
            styles["Meta"],
        )
    )
    story.append(Spacer(1, 5 * mm))
    story.append(_p("Abstract", styles["SubHeading"]))
    story.append(
        _p(
            "Retail investors selecting among Indian mutual fund schemes commonly rely on trailing-window star ratings and ad-hoc heuristics that fail to capture expense-ratio drag, category risk rotation, or portfolio correlation structure. Bluestock solves three interconnected quantitative decision tasks inside a single leakage-audited platform: (1) causal outperformance screening across <b>12m, 24m, 36m, and 60m</b> horizons using expanding-window walk-forward validation with strict label embargo <i>H</i>, (2) constrained Ledoit-Wolf shrinkage portfolio allocation (Max Sharpe, Min Variance, Equal-Risk-Contribution Risk Parity, and Inverse Volatility) with category caps, and (3) multi-regime block-bootstrap Monte Carlo wealth projections alongside inflation-adjusted Step-Up SIP solving and real historical AMFI NAV XIRR backtesting.",
            styles["Body"],
        )
    )
    story.append(
        _p(
            "Grounded strictly in live public Indian market records rather than synthetic fund placeholders, the production SQLite WAL database (<b>data/bluestock.db</b>) holds <b>166 active AMFI Growth schemes</b> (56 Direct Plans and 110 Regular Plans across 10 SEBI categories), <b>654,683 historical daily NAV observations</b> (2006-04-02 through 2026-12-04), <b>16,716 NSE Total Return Index benchmark records</b> (2011-11-28 through 2026-12-04), and <b>127 official AMFI monthly macro SIP inflow disclosures</b> (2016-04 through 2026-10). Reconciled out-of-sample walk-forward results demonstrate practical top-decile ranking precision (<b>62.3% at 12m</b> and <b>64.5% at 24m</b> vs ~50% category base rates), while transparently reporting that structural fee drag (<b>rank_expense_ratio</b> 63.3%–66.7%) and linear models compete closely with non-linear trees at 36m–60m.",
            styles["Body"],
        )
    )
    story.append(
        _callout(
            "<b>Reconciled Edition Disclosure (v2.0):</b> This second-edition technical monograph completely supersedes initial draft specifications. Every schema table (14 tables in <b>bluestock/schema.sql</b>), all 17 causal features, Q1–Q11 ingestion firewall checks, live React 18 + Three.js interactive web views, Vercel Serverless API contracts (<b>api/index.py</b> &amp; <b>api/snapshot.json.gz</b>), Plan-aware Gemini Flash / Deterministic AI Copilot, 16-screen Streamlit workstation, and all 37 verified automated tests have been audited against the live repository as of 2026-12-05.",
            styles,
            bg=COBALT_LIGHT,
            border=COBALT,
        )
    )
    story.append(Spacer(1, 4 * mm))
    story.append(_p("<b>Index Terms:</b> Indian Mutual Funds, AMFI NAVAll, Walk-Forward Embargo Validation, Random Forest, HistGradientBoosting, Ledoit-Wolf Shrinkage, SLSQP, Risk Parity, Block-Bootstrap Monte Carlo, Step-Up SIP XIRR, FastAPI, Vercel Serverless, React 18, Three.js, Streamlit, MLflow, Gemini Copilot.", styles["Meta"]))

    story.append(NextPageTemplate("Body"))
    story.append(PageBreak())

    # ---- TOC ----
    story.append(_p("TABLE OF CONTENTS", styles["TOCHeading"]))
    story.append(toc)
    story.append(PageBreak())

    # ---- SECTION I ----
    story.append(_p("I. Introduction &amp; Executive Overview", styles["SectionHeading"]))
    story.append(_p("A. Problem Landscape in Indian Retail Mutual Funds", styles["SubHeading"]))
    story.append(
        _p(
            "Systematic Investment Plans (SIPs) serve as the primary equity wealth-building vehicle for Indian retail investors, with official AMFI industry inflows exceeding INR 29,000+ Crore monthly in 2026. Yet investor decision tools remain fragmented: public portals display backward-looking trailing returns across conflicting Direct and Regular plans without portfolio-level correlation analytics, shrinkage covariance stabilization, or calibrated tail-risk cones.",
            styles["Body"],
        )
    )
    story.append(_p("B. Core Engineering Contributions in Bluestock v2.0", styles["SubHeading"]))
    for pt in [
        "<b>Real Public Market Data &amp; Zero-False-Closure Ingestion:</b> Fetches official AMFI NAVAll, AMFI Scheme Master, MFAPI historical daily series, NSE/Yahoo TRI indices, and AMFI Macro SIP disclosures while safeguarding live open-ended funds from historical NFO closure-date false positives.",
        "<b>Q1–Q11 Validation &amp; Audit Firewall:</b> Transactional SQLite WAL ingestion with quarantine rejects, outlier jump flags (&gt;20% daily move checked against corporate actions), survivorship-aware closed-fund retention, and completeness scoring.",
        "<b>Anti-Leakage Multi-Horizon ML Pipeline:</b> Computes 17 strictly causal month-end features, drops incomplete forward horizons cleanly, tunes hyperparameters solely on development splits (<b>Splits[:-1]</b>) leaving final holdout folds untouched, compares 6 model families, and gates champion promotion at &gt; 1 standard error.",
        "<b>Multi-Surface Quantitative Platform:</b> Unified core engine (<b>bluestock/</b>) serving a local FastAPI + React 18 / Three.js interactive web application, a zero-SQL Vercel Python serverless mirror (<b>api/index.py</b>), a grounded Gemini-enhanced AI analyst (<b>bluestock/copilot.py</b>), a 16-screen Streamlit workstation (<b>app/</b>), and ReportLab A4 vector PDFs.",
    ]:
        story.append(_b(pt, styles))

    # ---- SECTION II ----
    story.append(_p("II. Problem Formulation &amp; Quantitative Scope", styles["SectionHeading"]))
    story.append(_p("A. Formal Three-Stage Formulation", styles["SubHeading"]))
    story.append(
        _p(
            "Let <i>F</i> denote the universe of SEBI-categorized equity and hybrid mutual fund schemes and <i>t</i> an as-of month-end trading date. For each scheme <i>i &isin; F</i> with category <i>c(i)</i> and prediction horizon <i>H &isin; {12, 24, 36, 60}</i> months, Bluestock solves three coupled stages:",
            styles["Body"],
        )
    )
    story.append(Spacer(1, 2 * mm))
    story.append(_p("Stage 1 Label:   y(i, t, H) = 1[ R_fwd(i, t, H) > median_{j in c(i)} R_fwd(j, t, H) ]   -> estimate p(i, t, H | x_t)", styles["Eq"]))
    story.append(Spacer(1, 2 * mm))
    story.append(_p("Stage 2 Allocation:  min_w w^T Sigma_LW w  (Min Var)  OR  max_w (w^T mu_shrunk - r_f) / sqrt(w^T Sigma_LW w)  s.t. 1^T w = 1, w_min <= w_k <= w_max", styles["Eq"]))
    story.append(Spacer(1, 2 * mm))
    story.append(_p("Stage 3 Projection:  V_{m+1} = (V_m + c_m) * (1 + w^T r*_{m+1}),   c_m = c_0 * (1 + g)^{floor(m/12)}", styles["Eq"]))
    story.append(Spacer(1, 3 * mm))
    story.append(
        _p(
            "<b>Scope Boundaries:</b> Historical TER is already netted inside daily AMFI NAV realizations (never double-subtracted). Switching exit-load proxies are reported diagnostically; Indian STCG/LTCG taxation, STT, and stamp duty are excluded. Order execution, brokerage APIs, and individualized SEBI RIA advice remain intentionally outside scope.",
            styles["Body"],
        )
    )

    # ---- SECTION III ----
    story.append(_p("III. Academic Foundations &amp; Methodology Justification", styles["SectionHeading"]))
    story.append(
        _styled_table(
            ["Author / Work", "Core Concept", "Concrete Implementation in Bluestock"],
            [
                ["Markowitz [1]", "Mean-variance efficient frontier", "SLSQP constrained allocation objectives & frontier curve"],
                ["Sharpe [2], [3]", "Excess reward-to-variability ratio", "Sample annualized Sharpe & Max Sharpe objective (rf = 6.5%)"],
                ["Elton, Gruber &amp; Blake [4]", "Survivorship bias distortion", "Retains closed funds; live AMFI NAVAll reactivation check"],
                ["Carhart [5]; Fama &amp; French [6]", "Fee drag vs limited alpha persistence", "TER modeled explicitly; modest probabilistic UI wording"],
                ["Breiman [7]; Ke et al.", "Ensembles on noisy tabular data", "RandomForest & HistGradientBoosting benchmarked vs Linear/TER"],
                ["Ledoit &amp; Wolf [8]", "Shrinkage covariance stabilization", "LedoitWolf() annualized covariance + 1e-8*I PD guard"],
                ["DeMiguel et al. [9]", "Estimation error vs 1/N heuristic", "50% return mean shrinkage, box caps & mandatory 1/N comparison"],
                ["Lopez de Prado [10]", "Purged / embargoed financial CV", "Expanding walk-forward CV with embargo = H months"],
                ["Rockafellar &amp; Uryasev [19]", "Tail loss Var &amp; Expected Shortfall", "95% VaR &amp; CVaR loss/surplus on terminal SIP distribution"],
                ["Bergstra &amp; Bengio [20]", "Efficiency of random search", "Nested random search strictly on dev folds Splits[:-1]"],
            ],
            [36, 48, 90],
            styles,
        )
    )

    # ---- SECTION IV ----
    story.append(_p("IV. System Architecture &amp; Technology Stack", styles["SectionHeading"]))
    story.append(_p("A. End-to-End Multi-Surface Pipeline", styles["SubHeading"]))
    story.append(
        _p(
            "Bluestock enforces strict separation between ingestion, core quantitative math, web serving, and interactive presentation. Automated boundary verification (<b>tests/test_core.py::test_config_env_overrides_and_architecture_boundaries</b>) asserts that <b>app/</b> contains zero raw SQL queries and zero CLI/script imports.",
            styles["Body"],
        )
    )
    story.append(_architecture_drawing())
    story.append(_p("Fig. 1. Bluestock v2.0 multi-surface architecture: AMFI/NSE ingestion -> SQLite WAL -> Core Quant &amp; ML Engine -> Local FastAPI / Vercel Serverless + React 18 Web App + 16-Screen Streamlit Terminal.", styles["Caption"]))

    story.append(_p("B. Verified Software Stack &amp; Pinned Versions", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Layer", "Component &amp; Exact Version", "Role &amp; Architectural Rationale"],
            [
                ["Core Language", "Python 3.12.10", "Unified scientific runtime across ingestion, ML training, API, and UI"],
                ["Storage &amp; Migrations", "SQLite 3 (WAL mode, FK ON)", "14 normalized tables, PRAGMA cache_size=-65536, temp_store=MEMORY"],
                ["Data Engineering", "pandas 3.1.1 · numpy 2.5.5", "Vectorized NAV wide matrices, calendar slicing & rolling features"],
                ["Machine Learning", "scikit-learn 1.9.1 · joblib 1.6.0 · skops 0.16.0", "RF (n_jobs=1), HistGB, LogisticRegression, permutation importance"],
                ["Experiment Registry", "MLflow 3.18.0 (SQLite backend)", "Tracks parameters, metrics, artifacts & champion model aliases"],
                ["Portfolio &amp; MC Math", "scipy 1.18.1 (SLSQP) · NumPy", "Constrained nonlinear optimization & 2,500–10,000-path simulation"],
                ["API &amp; Cloud Edge", "FastAPI 0.165.0 / Vercel Runtime (0.115.12)", "Parity /api/* REST JSON endpoints + 1.06 MB snapshot.json.gz"],
                ["AI Copilot", "bluestock/copilot.py + Gemini Flash", "Deterministic intent router + bounded Gemini synthesis (optional key)"],
                ["Web Frontend", "React 18.3.1 · TS 5.6.3 · Vite 5.4.11 · Three.js 0.170.0 · Framer Motion 11.15.0", "Interactive desktop/tablet/mobile app with scrubbable SVG/WebGL charts"],
                ["Research Workstation", "Streamlit 1.67.0 · Plotly 7.2.0", "16 modular views across 4 navigation groups routed via app/state.py"],
                ["PDF &amp; Quality", "ReportLab 5.1.2 · pytest 9.2.0 · ruff 0.17.6", "Vector A4 client/research PDFs, 37 automated tests, two-job GitHub CI"],
            ],
            [32, 62, 80],
            styles,
        )
    )

    # ---- SECTION V ----
    story.append(_p("V. Product &amp; Technical Requirements (PRD / TRD)", styles["SectionHeading"]))
    story.append(_p("A. Representative Personas &amp; Decision Workflows", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Persona", "Primary Decision Goal", "Bluestock Capability Used"],
            [
                ["Asha (First-Time SIP Investor)", "Filter Direct Equity schemes &amp; estimate monthly SIP required for INR 1 Cr real corpus", "Hero Ranking -> Scheme Explorer (Direct filter) -> SIP Goal Solver -> AI Copilot"],
                ["Rohan (DIY Portfolio Builder)", "Reduce scheme overlap across Flexi/Large/Mid funds and audit crash downside", "Multi-Fund Peer Comparator -> SLSQP / Risk Parity Optimizer -> Crash Fan Chart"],
                ["Dr. Meera (Quant Researcher)", "Inspect out-of-sample leakage protection, calibration ECE & Q1-Q11 data audit", "Clear Math Bento -> Model Performance Audit -> Data Quality Monitor -> PDF Export"],
            ],
            [44, 64, 66],
            styles,
        )
    )
    story.append(_p("B. Core Functional Requirements Summary (FR-01 to FR-28)", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["ID Range", "Domain", "Verified Requirement &amp; Acceptance Contract"],
            [
                ["FR-01 – FR-04", "Data Ingestion", "Fetch AMFI/MFAPI/NSE/Macro SIP feeds; prevent NFO closure false-inactives; composite-key idempotent loads"],
                ["FR-05 – FR-06", "Audit Firewall", "Enforce all 11 quality rules (Q1–Q11), quarantine rejects, log quality_flags, compute DQ scorecard"],
                ["FR-07 – FR-12", "Causal ML &amp; XAI", "Compute 17 point-in-time features, drop incomplete H labels, embargoed CV, 6-family audit, CI bands &amp; drift trigger"],
                ["FR-13 – FR-18", "Allocation &amp; MC", "Ledoit-Wolf SLSQP/Risk Parity/ERC with category caps, 2,500–10,000-path block bootstrap, VaR95/CVaR95, Crash stress"],
                ["FR-19 – FR-22", "SIP &amp; Exports", "Annuity-due Step-Up CPI solver, real historical NAV XIRR backtest, CSV exports, ReportLab A4 vector PDF"],
                ["FR-23 – FR-28", "Web, Cloud &amp; AI", "React 18 + Three.js UI parity across FastAPI &amp; Vercel edge, scrubbable charts, plan-aware Gemini AI &amp; 16-screen Streamlit"],
            ],
            [28, 30, 116],
            styles,
        )
    )

    # ---- SECTION VI ----
    story.append(_p("VI. Real Market Data Engineering &amp; Database Schema", styles["SectionHeading"]))
    story.append(_p("A. Public Data Acquisition &amp; Active Scheme Integrity", styles["SubHeading"]))
    story.append(
        _p(
            "Data acquisition in <b>scripts/fetch_real_data.py</b> pulls: (1) daily AMFI NAVs (<b>NAVAll.txt</b>), (2) AMFI scheme master CSV, (3) deep daily NAV histories via MFAPI JSON with exponential-backoff retry and cached fallback, (4) NSE TRI equity benchmark indices, and (5) official AMFI HTML monthly macro SIP disclosures. A critical production fix healed 61 open-ended funds that AMFI's legacy <i>Closure Date</i> column (recording historical NFO window end dates) had marked inactive: schemes are marked <b>is_active = 0</b> only when <i>Close</i> appears in Scheme Type, <i>closure_dt &lt; today</i>, and the code is absent from live <b>NAVAll.txt</b>; active upserts explicitly reset <i>closure_date</i> to <b>NULL</b>.",
            styles["Body"],
        )
    )
    story.append(_p("B. Complete Q1–Q11 Quality Firewall Rules (All Implemented &amp; Tested)", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Rule", "Validation Predicate", "Enforcement Action", "Verified Test Coverage"],
            [
                ["Q1", "nav &gt; 0 and finite float", "Quarantine to rejects; exclude from nav_history", "test_ingest.py (Q1-Q9 audit)"],
                ["Q2", "nav_date &lt;= ingestion reference today", "Reject future-dated NAV entries", "test_ingest.py (Q1-Q9 audit)"],
                ["Q3", "Unique (fund_id, nav_date) primary key", "INSERT OR IGNORE idempotency; log duplicate", "test_core.py (idempotent reload)"],
                ["Q4", "Day-on-day |NAV change| &gt; 20%", "Flag in quality_flags; honor corporate_actions splits", "test_ingest.py (Q1-Q9 audit)"],
                ["Q5", "Non-missing fund category &amp; expense_ratio", "Set hold_out = 1 excluding scheme from ML scoring", "test_ingest.py (Q1-Q9 audit)"],
                ["Q6", "Gap &gt; 7 calendar days or unordered timestamps", "Log high-severity date anomaly; sort monotonically", "test_ingest.py (rollback &amp; gaps)"],
                ["Q7", "Batch count within 5% of prior load", "Warn in ingestion_runs checks JSON and continue", "load_nav run audit trail"],
                ["Q8", "Foreign-key scheme_code exists in master", "Reject orphan NAV rows when require_master=True", "test_ingest.py (DQ &amp; retry guards)"],
                ["Q9", "Corporate action split/merger date alignment", "Flag sharp NAV discontinuity for analyst review", "test_ingest.py (Q1-Q9 audit)"],
                ["Q10", "SIP installment amount &gt; 0", "Reject invalid SIP transaction rows", "test_ingest.py (Q10-Q11 SIP audit)"],
                ["Q11", "Allotted units match amount / NAV within 0.5%", "Flag discrepancy row in sip_records.flag_reason", "test_ingest.py (Q10-Q11 SIP audit)"],
            ],
            [14, 58, 56, 46],
            styles,
        )
    )

    story.append(_p("C. Live Production Dataset Inventory (Verified 2026-12-04)", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Dataset Component", "Live Count", "Coverage Window / Granularity", "Verification Status"],
            [
                ["AMFI Growth Schemes (funds)", "166 active (100%)", "56 Direct + 110 Regular across 10 SEBI categories", "Zero FK violations; closure healing verified"],
                ["Daily Fund NAVs (nav_history)", "654,683 rows", "2006-04-02 to 2026-12-04 (~20.7 years)", "100% freshness within 5 days; vectorized matrix"],
                ["TRI Benchmarks (benchmarks)", "16,716 rows", "NIFTY 50/100/500, NEXT 50, MIDCAP 150 (2011–2026)", "Aligned on every fund detail &amp; optimizer view"],
                ["Official Macro SIP (macro_sip_inflows)", "127 months", "2016-04 to 2026-10 (INR Crore, accounts, AUM)", "Scraped &amp; verified directly from AMFI HTML"],
            ],
            [46, 32, 56, 40],
            styles,
        )
    )

    # ---- SECTION VII ----
    story.append(_p("VII. Quantitative Analytics &amp; Machine Learning Methodology", styles["SectionHeading"]))
    story.append(_p("A. Calendar-Exact Risk &amp; Performance Equations (bluestock/metrics.py)", styles["SubHeading"]))
    story.append(
        _p(
            "Because Indian mutual funds record roughly 247.8 trading NAVs per year across variable market holidays, row-count windows skew multi-year CAGRs. Bluestock computes calendar-exact slices via <b>slice_calendar_window()</b> using exact endpoint timestamps:",
            styles["Body"],
        )
    )
    story.append(_p("CAGR = (NAV_end / NAV_start)^(365.25 / delta_days) - 1,   Sharpe = (mean(r_p)*252 - r_f) / (std(r_p)*sqrt(252)),   Calmar = CAGR / |MDD|", styles["Eq"]))
    story.append(Spacer(1, 2 * mm))
    story.append(
        _p(
            "Downside Sortino strictly penalizes returns below the daily target threshold <i>r_f / 252</i>. CAPM Beta <i>cov(r_f, r_b)/var(r_b)</i>, annualized Jensen's Alpha, Tracking Error, and Information Ratio enforce <i>min_obs = 20</i> and zero-variance guards returning explicit <b>None</b> when history is insufficient.",
            styles["Body"],
        )
    )

    story.append(_p("B. Complete 17 Causal ML Features (bluestock/features.py)", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Group", "Feature Columns", "Point-in-Time Causal Definition"],
            [
                ["Trailing Momentum (5)", "ret_1m, ret_3m, ret_6m, ret_12m, ret_36m", "21d, 63d, 126d, 252d, and 756d cumulative returns over forward-filled trading calendar <= t"],
                ["Volatility &amp; Tail Risk (4)", "vol_12m, mdd_12m, sharpe_12m, sortino_12m", "Rolling 252d (min_periods=200) annualized std, max peak-to-trough fall, Sharpe &amp; Sortino vs rf=6.5%"],
                ["Market &amp; Peer Relative (4)", "rank_12m_cat, beta_12m, alpha_12m, consistency_36m", "Within-category 12m percentile; 252d CAPM Beta/Alpha vs TRI; share of prior 36m beating peer median"],
                ["Structural &amp; SIP IRR (4)", "expense_ratio, aum_log, fund_age_years, sip_xirr_3y", "Scheme TER %, log(AUM), age at t; vectorized Newton-Raphson 36-month historical monthly SIP XIRR"],
            ],
            [36, 56, 82],
            styles,
        )
    )

    story.append(_p("C. Embargoed Walk-Forward Validation, Model Comparison &amp; Stability", styles["SubHeading"]))
    story.append(
        _p(
            "Because H-month forward excess labels share overlapping returns across adjacent month-ends, standard K-fold shuffling severely overstates accuracy. Training slices end strictly at <i>test_start - H</i> months, and incomplete horizon tails are dropped entirely prior to evaluation. Hyperparameter random search tunes solely on earlier folds (<b>Splits[:-1]</b>) so the final walk-forward block remains untouched out-of-sample. On Windows multi-core hosts, <b>RandomForestClassifier(n_jobs=1)</b>, <b>threadpoolctl.threadpool_limits(limits=1)</b> during CV/permutation passes, and explicit <b>pip_requirements</b> during MLflow logging eliminate loky/OpenMP/pip bottlenecks.",
            styles["Body"],
        )
    )
    story.append(_walk_forward_drawing())
    story.append(_p("Fig. 2. Expanding-window walk-forward CV with horizon-matched embargo H preventing label overlap and nested hyperparameter tuning leakage.", styles["Caption"]))

    # ---- SECTION VIII ----
    story.append(_p("VIII. Portfolio Optimization, Stress Regimes &amp; SIP Mathematics", styles["SectionHeading"]))
    story.append(_p("A. Shrinkage Covariance &amp; Allocation Solvers (bluestock/optimise.py)", styles["SubHeading"]))
    story.append(
        _p(
            "Sample historical returns are shrunk 50% toward the basket cross-sectional mean while covariance uses <b>LedoitWolf().fit(R).covariance_ * 12 + 1e-8 * I</b>. Multi-start SciPy SLSQP solves <b>max_sharpe</b>, <b>min_variance</b>, <b>target_return</b>, <b>risk_parity</b> (Equal Risk Contribution minimizing squared risk-share dispersion), and <b>inverse_volatility</b> over box simplex bounds <i>[w_min, w_max]</i> and category concentration caps, falling back transparently to 1/N equal weight on infeasibility.",
            styles["Body"],
        )
    )
    story.append(_p("B. Block Bootstrap Monte Carlo, Scenarios &amp; Closed-Form SIP", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Scenario Regime", "Drift / Shock Adjustment", "Volatility Multiplier", "Analytical Purpose"],
            [
                ["Base", "Historical block-bootstrap monthly joint return vectors (or MVN if &lt; 12m overlap)", "1.00x observed", "Preserves historical fat tails &amp; cross-fund crisis correlation"],
                ["Bull", "+3.0% / yr annualized return shift", "0.85x", "Constructive equity cycle sensitivity &amp; goal probability upside"],
                ["Bear", "-4.0% / yr annualized return shift", "1.35x", "Prolonged stagnation &amp; heightened volatility stress check"],
                ["Crash", "-4.5% / mo early 6-month sequence shock (-25% stress) + base recovery", "1.25x", "Quantifies sequence-of-returns risk, 5th Pctile Corpus &amp; 95% VaR/CVaR"],
            ],
            [26, 70, 26, 52],
            styles,
        )
    )

    # ---- SECTION IX ----
    story.append(_p("IX. REST API, Vercel Serverless Edge &amp; Grounded AI Copilot", styles["SectionHeading"]))
    story.append(_p("A. Parity Endpoints Across Local FastAPI and Vercel Serverless", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Endpoint", "Method", "Runtime Computation &amp; Schema Contract"],
            [
                ["/api/health (alias /health)", "GET", "Active/total fund count, NAV/benchmark volumes, latest NAV date, FK check count"],
                ["/api/overview?horizon=36", "GET", "Ranked top schemes (scheme_code, plan), TRI curves, 6-model evaluation audit, DQ, Macro SIP"],
                ["/api/funds?horizon=36&amp;limit=250", "GET", "Full 166-scheme catalog with Direct/Regular plan tags, TER, CAGRs, Sharpe, Sortino, model probs"],
                ["/api/funds/{fund_id}?months=0", "GET", "6M–MAX daily curve vs TRI, 25-session Daily AMFI NAV Ledger, realized SIP XIRRs, XAI drivers"],
                ["/api/compare?ids=...&amp;months=36", "GET", "Aligned 2–4 scheme normalized series (100-base), plan badges, ratios &amp; correlation matrix"],
                ["/api/portfolio/optimize", "POST", "SLSQP / Risk Parity weights, diversification metrics, stress table &amp; 2,500-path MC fan percentiles"],
                ["/api/sip/plan", "POST", "Exact flat vs step-up annuity-due monthly SIP requirement in nominal &amp; CPI-deflated Rupees"],
                ["/api/ai/ask", "POST", "Plan-aware quant router + optional Gemini Flash synthesis separated into Facts/Signals/Assumptions"],
            ],
            [48, 16, 110],
            styles,
        )
    )
    story.append(
        _p(
            "<b>Serverless Packaging &amp; Snapshot Pipeline:</b> Vercel builds the Vite React bundle into <b>frontend/dist</b> via <b>vercel.json</b> while routing <b>/api/*</b> to Python serverless entrypoint <b>api/index.py</b> (strictly using lightweight dependencies: FastAPI, Pydantic, NumPy, SciPy). Running <b>python scripts/export_vercel_snapshot.py</b> compresses all 166 active funds, 4 horizon model audits, curves, and 25 trailing daily NAV sessions into <b>api/snapshot.json.gz (~1,060.5 KB)</b>. Optional server-side <b>GEMINI_API_KEY</b> activates live Gemini Flash prose refinement without ever altering underlying quantitative numbers.",
            styles["Body"],
        )
    )

    # ---- SECTION X ----
    story.append(_p("X. Multi-Surface UI/UX &amp; Verified Interactive Showcase", styles["SectionHeading"]))
    story.append(_p("A. React 18 + Three.js Responsive Web Platform", styles["SubHeading"]))
    story.append(
        _p(
            "Every chart and scheme card in the React web UI is dynamically driven by live API telemetry—zero static mocks or dead clicks remain. Hero top-pick rows open scheme drilldowns in the MacBook Explorer; Scheme Explorer supports <b>All / Direct / Regular Plan</b> filtering, <b>AMFI #</b> badges, <b>6M–MAX</b> windows, 4 Y-axis scales with pointer crosshair HUDs, Daily NAV Ledger, and CSV exports; Peer Comparator &amp; Optimizer list all active schemes cleanly and link back to scheme details; and Mobile Stress Cone, AMFI Macro SIP, and Step-Up SIP stacked bars provide interactive hover/tap scrub readouts across 360px, 390px, 768px, and 1440px viewports with 0px horizontal overflow.",
            styles["Body"],
        )
    )
    story.extend(_image_block("homepage.png", "Fig. 3. Verified desktop homepage (1440x900) featuring Three.js yield surface, horizon selector, live AI prompt bar, and interactive 166-scheme hero ranking.", styles))
    story.extend(_image_block("explorer_workstation.png", "Fig. 4. Live AMFI Fund Workstation inside MacBook frame displaying Plan filter pills, AMFI #118955 metadata, Daily NAV readout (2026-12-04), uniform Lakh Y-axis ticks, and crosshair HUD.", styles))
    story.extend(_image_block("portfolio_stress.png", "Fig. 5. SLSQP &amp; Risk Parity Portfolio Optimizer alongside interactive 2,500-path Crash stress fan reporting 5th Pctile Corpus and 95% VaR / Expected Shortfall.", styles))

    story.append(_p("B. Complete 16-Screen Streamlit Quantitative Workstation (app/)", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Navigation Group", "Implemented Screens (16 Total)", "Backing Service / Analytical Role"],
            [
                ["Overview (2)", "Executive Dashboard · Market Overview", "Macro TRI curves, AMFI SIP flows, top model picks &amp; portfolio snapshot"],
                ["Analyse (6)", "Mutual Fund Explorer · Fund Comparison · Fund Risk Analysis · ML Prediction Center · Explainable AI · Portfolio Builder", "Screener, aligned curves, permutation drivers, CI bounds &amp; constrained basket setup"],
                ["Plan (4)", "Portfolio Optimizer · SIP Planner · Monte Carlo Simulator · Portfolio Stress Testing", "Efficient frontier, ERC weights, CPI Step-Up solver, 10k paths &amp; historical shocks"],
                ["System (4)", "Model Performance · Data Quality Monitor · Reports and Exports · Application Settings", "6-model comparison, Q1-Q11 scorecard, ReportLab A4 vector PDF export &amp; disclosures"],
            ],
            [32, 68, 74],
            styles,
        )
    )
    story.extend(_image_block("mobile_ai_sheet.png", "Fig. 6. Responsive Bluestock AI mobile bottom sheet (captured during prior responsive UI audit across 390x844 breakpoint).", styles, max_w_mm=92, max_h_mm=85))

    # ---- SECTION XI ----
    story.append(_p("XI. Empirical Evaluation Results, Testing &amp; CI/CD", styles["SectionHeading"]))
    story.append(_p("A. Measured Walk-Forward Model Performance (Real 166-Scheme AMFI/NSE Dataset)", styles["SubHeading"]))
    story.append(
        _styled_table(
            ["Hor.", "Evaluated Champion / Family", "Bal Acc", "AUC", "PR-AUC", "F1", "Top-10%", "Holdout", "Honest Usefulness Verdict"],
            [
                ["12m", "Random Forest (v20261204_135358)", "57.1%", "0.588", "0.569", "0.537", "62.3%", "0.629", "Useful ranking &amp; directional signal"],
                ["24m", "Random Forest (Promoted v20261205_184812)", "57.4%", "0.578", "0.582", "0.522", "64.5%", "0.680", "Useful ranking &amp; directional signal"],
                ["36m", "Random Forest (Eval v20261205_190007)", "52.4%", "0.523", "0.540", "0.431", "63.2%", "0.599", "Useful for top-decile shortlist; noisy middle"],
                ["60m", "Random Forest (Eval v20261205_205955)", "50.3%", "0.501", "0.493", "0.337", "50.9%", "0.509", "Weak / near-random — do not rely alone"],
            ],
            [12, 42, 15, 13, 15, 12, 16, 16, 33],
            styles,
        )
    )
    story.append(
        _p(
            "<b>Empirical Baseline Observation:</b> Over longer 36m–60m horizons, low-cost structural sorting (<b>rank_expense_ratio</b> achieving 63.3%–66.7% balanced accuracy) and regularized <b>LogisticRegression</b> (up to 0.601 AUC) compete strongly with tree ensembles because Direct-vs-Regular TER differences compound steadily across multi-year horizons.",
            styles["Body"],
        )
    )
    story.append(_p("B. Automated Verification &amp; Two-Job GitHub Actions CI", styles["SubHeading"]))
    story.append(
        _p(
            "Every code commit is gated locally and via GitHub Actions (<b>.github/workflows/ci.yml</b>) running two parallel jobs: <b>python-lint-and-test</b> (<b>ruff check .</b>, clean synthetic bootstrap + pipeline execution, and all <b>37 pytest tests</b> across <b>7 modules</b>: test_api, test_app_and_report including clean empty-DB install &amp; all 16 Streamlit screens, test_core, test_explain, test_ingest, test_model, test_portfolio) plus <b>frontend-typecheck-and-build</b> (<b>npm ci &amp;&amp; npm run build</b> running TypeScript <b>tsc -b</b> + Vite bundling).",
            styles["Body"],
        )
    )

    # ---- SECTION XII ----
    story.append(_p("XII. Governance, Known Boundaries &amp; Roadmap", styles["SectionHeading"]))
    story.append(
        _styled_table(
            ["Area", "Current Safeguard / Known Boundary", "Roadmap Direction"],
            [
                ["Taxation &amp; Loads", "TER netted inside NAV; exit loads estimated diagnostically; STCG/LTCG excluded", "Walk-forward post-tax lot XIRR simulator"],
                ["Factor Style Drift", "252d single-index CAPM Alpha &amp; Beta vs category TRI benchmark", "Multi-factor Value / Quality / Momentum style regression"],
                ["Persistence &amp; Storage", "Local SQLite WAL + gzipped Vercel snapshot + saved mix JSON", "Optional PostgreSQL backend with multi-user watchlists"],
                ["SEBI Compliance", "Educational/research framing; permanent risk disclosures; zero trade execution", "Continued strict read-only decision-support scope"],
            ],
            [32, 76, 66],
            styles,
        )
    )

    # ---- REFERENCES ----
    story.append(_p("References", styles["SectionHeading"]))
    refs = [
        "[1] H. Markowitz, 'Portfolio selection,' J. Finance, vol. 7, no. 1, pp. 77-91, 1952.",
        "[2] W. F. Sharpe, 'Mutual fund performance,' J. Business, vol. 39, no. 1, pp. 119-138, 1966; 'The Sharpe ratio,' J. Portfolio Manage., 1994.",
        "[4] M. J. Elton, E. J. Gruber, and C. R. Blake, 'Survivor bias and mutual fund performance,' Rev. Financial Stud., vol. 9, no. 4, 1996.",
        "[5] M. M. Carhart, 'On persistence in mutual fund performance,' J. Finance, 1997; E. F. Fama &amp; K. R. French, J. Finance, 2010.",
        "[7] L. Breiman, 'Random forests,' Mach. Learn., vol. 45, no. 1, pp. 5-32, 2001.",
        "[8] O. Ledoit and M. Wolf, 'A well-conditioned estimator for large-dimensional covariance matrices,' J. Multivariate Anal., 2004.",
        "[9] V. DeMiguel, L. Garlappi, and R. Uppal, 'Optimal versus naive diversification: How inefficient is the 1/N portfolio strategy?' RFS, 2009.",
        "[10] M. Lopez de Prado, Advances in Financial Machine Learning. Hoboken, NJ, USA: Wiley, 2018.",
        "[11] P. Glasserman, Monte Carlo Methods in Financial Engineering, 2004; B. Efron, 'Bootstrap methods,' Ann. Statist., 1979.",
        "[12] M. Zaharia et al., 'Accelerating the machine learning lifecycle with MLflow,' IEEE Data Eng. Bull., 2018.",
        "[13] F. Pedregosa et al., 'Scikit-learn: Machine learning in Python,' J. Mach. Learn. Res., 2011.",
        "[15] P. Virtanen et al., 'SciPy 1.0,' Nature Methods, 2020; D. Kraft, 'Sequential quadratic programming (SLSQP),' 1988.",
        "[17] Association of Mutual Funds in India (AMFI), 'Daily NAVAll, Scheme Master &amp; Monthly Macro SIP Flows,' amfiindia.com.",
        "[19] R. T. Rockafellar and S. Uryasev, 'Optimization of conditional value-at-risk,' J. Risk, 2000.",
        "[20] J. Bergstra and Y. Bengio, 'Random search for hyper-parameter optimization,' J. Mach. Learn. Res., 2012.",
        "[21] Securities and Exchange Board of India (SEBI), '(Investment Advisers) Regulations, 2013 &amp; TER Disclosure Circulars.'",
    ]
    for rf in refs:
        story.append(_p(rf, styles["Meta"]))

    story.append(PageBreak())

    # ---- APPENDIX A ----
    story.append(_p("Appendix A. Quantitative Glossary", styles["SectionHeading"]))
    story.append(
        _styled_table(
            ["Term", "Definition in Bluestock"],
            [
                ["Direct vs Regular Plan", "AMFI scheme share class differing in distributor commission (TER), directly impacting multi-year CAGR"],
                ["Embargo H", "Purged chronological buffer equal to prediction horizon H preventing overlapping forward labels from leaking into training"],
                ["Ledoit-Wolf Shrinkage", "Optimal shrinkage pulling noisy sample covariance toward a scaled identity matrix for numerical stability"],
                ["Risk Parity (ERC)", "Allocation minimizing squared dispersion of marginal risk contributions RC_i / sigma_p^2 across portfolio schemes"],
                ["VaR / CVaR (95%)", "Worst 5% tail threshold loss (or net surplus if positive) and Conditional Expectation beyond VaR relative to invested principal"],
                ["Block Bootstrap", "Monthly joint cross-asset return resampling preserving real market crash clustering &amp; correlation breakdowns"],
            ],
            [40, 134],
            styles,
        )
    )

    # ---- APPENDIX B ----
    story.append(_p("Appendix B. Complete SQLite DDL (bluestock/schema.sql)", styles["SectionHeading"]))
    schema_text = SCHEMA_PATH.read_text(encoding="utf-8").strip()
    story.append(Preformatted(schema_text, styles["Code"]))

    # ---- APPENDIX C ----
    story.append(_p("Appendix C. Requirements Traceability Matrix", styles["SectionHeading"]))
    story.append(
        _styled_table(
            ["Requirement", "Primary Implementation Modules", "Verification Tests / CI Checks"],
            [
                ["FR-01 – FR-06 (Ingest, Closure Heal &amp; Q1–Q11)", "bluestock/ingest.py, scripts/fetch_real_data.py, data.py", "tests/test_ingest.py (6 tests, rollback, macro SIP, reactivation)"],
                ["FR-07 – FR-12 (17 Causal Features &amp; 6 Models)", "bluestock/features.py, labels.py, train.py, predict.py", "tests/test_core.py, tests/test_model.py (5 tests), tests/test_explain.py"],
                ["FR-13 – FR-19 (Optimiser, Stress MC &amp; SIP)", "bluestock/optimise.py, simulate.py, sip.py", "tests/test_portfolio.py (5 tests), tests/test_core.py"],
                ["FR-20 – FR-28 (16-Screen UI, API, AI, PDF, Vercel)", "app/, bluestock/api.py, copilot.py, report.py, api/index.py, frontend/", "tests/test_api.py (3 tests), tests/test_app_and_report.py (5 tests), npm run build"],
            ],
            [44, 66, 64],
            styles,
        )
    )

    # ---- APPENDIX D ----
    story.append(_p("Appendix D. Key Technical Architecture FAQ", styles["SectionHeading"]))
    faqs = [
        ("Why keep Direct and Regular plans separately filtered?", "Mixing Direct and Regular NAV rows silently inflates category peer counts and misleads users comparing net returns. Surfacing explicit Plan tags and Explorer toggles lets investors audit net fee drag honestly."),
        ("Why show both Random Forest and simple baselines like rank_expense_ratio?", "Walk-forward empirical verification proves that on 36m–60m windows lower expense ratios mechanically predict peer-median outperformance strongly. Reporting all 6 families prevents black-box hype."),
        ("How does Vercel stay fast without shipping PyTorch, scikit-learn, or 655K SQLite rows?", "scripts/export_vercel_snapshot.py serializes aligned curves, precomputed model audits, 25 daily NAV sessions, and monthly return covariance matrices into a ~1.06 MB snapshot loaded in-memory by api/index.py using only FastAPI, NumPy, and SciPy."),
        ("How is Gemini AI constrained against hallucinations?", "bluestock/copilot.py always runs deterministic local intent routing against verified market numbers first, only allowing Gemini Flash (when GEMINI_API_KEY is configured) to refine prose using explicit VERIFIED_CONTEXT JSON figures."),
    ]
    for q, a in faqs:
        story.append(_p(f"<b>{q}</b> {a}", styles["Body"]))

    doc.multiBuild(story)
    return out_path


if __name__ == "__main__":
    os.environ.setdefault("MPLBACKEND", "Agg")
    result = build_pdf()
    print(f"Generated {result} ({result.stat().st_size:,} bytes)")
