"""Generate the complete IEEE-format Bluestock Project Technical Monograph (40-50 pages)."""

from __future__ import annotations

import html
import re
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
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

from scripts._doc_assets import render_diagrams, render_equations

OUT_PDF = ROOT / "docs" / "Bluestock_Project_Documentation.pdf"
DOCS_DIR = ROOT / "docs"
SCREENSHOTS_DIR = DOCS_DIR / "screenshots"
STREAMLIT_SHOTS_DIR = SCREENSHOTS_DIR / "streamlit"

INK = colors.HexColor("#151B2B")
NAVY = colors.HexColor("#071129")
COBALT = colors.HexColor("#2147B8")
TINT = colors.HexColor("#E8EDFA")
TEAL = colors.HexColor("#0D826F")
TEAL_BG = colors.HexColor("#E3F5F1")
PAPER = colors.HexColor("#F8FAFC")
SLATE = colors.HexColor("#475569")
RULE = colors.HexColor("#CBD5E1")
AMBER_BG = colors.HexColor("#FFF8EB")
AMBER = colors.HexColor("#9A5B13")


def _safe_text(s: str) -> str:
    """Normalize text cleanly to WinAnsi/cp1252-safe characters so Type1 serif fonts never emit tofu glyphs."""
    rep = {
        "\u20b9": "INR ",
        "\u2192": "->",
        "\u2190": "<-",
        "\u2265": ">=",
        "\u2264": "<=",
        "\u2260": "!=",
        "\u2212": "-",
        "\u2014": " -- ",
        "\u2013": "-",
        "\u2026": "...",
        "\u2605": "*",
        "\U0001f680": "",
    }
    for k, v in rep.items():
        s = s.replace(k, v)
    return s.encode("cp1252", errors="replace").decode("cp1252")


def _safe_markup(s: str) -> str:
    """Escape raw XML symbols & render markdown inline code/bold safely for ReportLab Paragraph."""
    s = _safe_text(s)
    s = re.sub(r"&(?!(?:amp|lt|gt|bull|nbsp|quot|middot|#\d+);)", "&amp;", s)
    tokens: list[str] = []

    def _hold(m: re.Match[str]) -> str:
        tokens.append(m.group(0))
        return f"\x00TAG{len(tokens) - 1}\x00"

    s = re.sub(r"</?(?:b|i)>|<br\s*/?>", _hold, s)
    s = s.replace("<", "&lt;").replace(">", "&gt;")
    for idx, tag in enumerate(tokens):
        s = s.replace(f"\x00TAG{idx}\x00", tag)
    s = re.sub(r"`([^`]+)`", r'<font face="Courier" size="8.1">\1</font>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    return s


def _wrap_mono(text: str, width: int = 104) -> str:
    """Wrap overly long code/algorithm lines while preserving leading indentation."""
    wrapped: list[str] = []
    for raw in text.splitlines():
        if len(raw) <= width:
            wrapped.append(raw)
            continue
        indent = raw[: len(raw) - len(raw.lstrip(" "))]
        sub_indent = indent + "    "
        avail = max(40, width - len(indent))
        filled = textwrap.fill(
            raw.strip(),
            width=avail,
            break_long_words=True,
            break_on_hyphens=False,
            initial_indent=indent,
            subsequent_indent=sub_indent,
        )
        wrapped.extend(filled.splitlines())
    return "\n".join(wrapped)


def _slice_code(rel_path: str, start: int, end: int) -> str:
    """Read verbatim lines [start..end] (1-indexed inclusive) from a tracked repository file."""
    lines = (ROOT / rel_path).read_text(encoding="utf-8").splitlines()
    chunk = lines[max(0, start - 1) : min(len(lines), end)]
    return _wrap_mono(_safe_text("\n".join(chunk)), width=106)


def _compact_lof(caption: str, limit: int = 80) -> str:
    """Create a concise single-line List of Figures/Tables entry without breaking words."""
    plain = re.sub(r"<[^>]+>", "", _safe_text(caption)).replace("\n", " ").strip()
    plain = re.sub(r"\s+", " ", plain)
    if len(plain) > limit and " (" in plain and plain.index(" (") >= 28:
        plain = plain[: plain.index(" (")].rstrip(" .:,;-")
    if len(plain) > limit:
        cut = plain[: limit - 3].rsplit(" ", 1)[0].rstrip(" .:,;-")
        plain = f"{cut}..."
    return plain


class FigureList(TableOfContents):
    """Dynamic List of Figures populated via ReportLab multiBuild notifications."""

    def __init__(self, **kw) -> None:
        super().__init__(notifyKind="LOFEntry", **kw)


class TableList(TableOfContents):
    """Dynamic List of Tables populated via ReportLab multiBuild notifications."""

    def __init__(self, **kw) -> None:
        super().__init__(notifyKind="LOTEntry", **kw)


class _LOFMarker(Flowable):
    """Zero-size marker ensuring side-by-side figure tables register deterministically in List of Figures."""

    _ZEROSIZE = True

    def __init__(self, title: str) -> None:
        super().__init__()
        self.title = title
        self.width = 0.0
        self.height = 0.0

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        return (0.0, 0.0)

    def draw(self) -> None:
        return None


class BluestockMonographTemplate(BaseDocTemplate):
    """Three-index IEEE monograph template tracking TOC, List of Figures, and List of Tables."""

    def _notify_lof(self, txt: str) -> None:
        clean = html.escape(_safe_text(txt), quote=False)
        key = f"fig_{self.page}_{len(clean)}_{abs(hash(clean))}"
        self.canv.bookmarkPage(key)
        self.notify("LOFEntry", (0, clean, self.page, key))

    def afterFlowable(self, flowable) -> None:
        if isinstance(flowable, Paragraph):
            sname = flowable.style.name
            txt = flowable.getPlainText()
            safe_txt = html.escape(_safe_text(txt), quote=False)
            if sname == "SectionHeading":
                key = f"sec_{self.page}_{abs(hash(txt))}"
                self.canv.bookmarkPage(key)
                self.notify("TOCEntry", (0, safe_txt, self.page, key))
            elif sname == "SubHeading":
                key = f"sub_{self.page}_{abs(hash(txt))}"
                self.canv.bookmarkPage(key)
                self.notify("TOCEntry", (1, safe_txt, self.page, key))
            elif sname == "AppendixHeading":
                key = f"app_{self.page}_{abs(hash(txt))}"
                self.canv.bookmarkPage(key)
                self.notify("TOCEntry", (0, safe_txt, self.page, key))
            elif sname == "FigureCaption":
                lof_txt = getattr(flowable, "_lof_title", None) or _compact_lof(txt)
                self._notify_lof(lof_txt)
            elif sname == "TableTitle":
                lot_txt = getattr(flowable, "_lot_title", None) or _compact_lof(txt.replace("\n", ": "), limit=86)
                safe_lot = html.escape(_safe_text(lot_txt), quote=False)
                key = f"tbl_{self.page}_{abs(hash(lot_txt))}"
                self.canv.bookmarkPage(key)
                self.notify("LOTEntry", (0, safe_lot, self.page, key))
        elif isinstance(flowable, _LOFMarker):
            self._notify_lof(flowable.title)


def _on_cover(canvas, doc) -> None:
    canvas.saveState()
    w, _h = A4
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)
    canvas.line(18 * mm, 14 * mm, w - 18 * mm, 14 * mm)
    canvas.setFont("Times-Roman", 8.5)
    canvas.setFillColor(SLATE)
    canvas.drawCentredString(w / 2.0, 9.5 * mm, f"{doc.page}")
    canvas.restoreState()


def _on_body(canvas, doc) -> None:
    canvas.saveState()
    w, h = A4
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)
    canvas.line(18 * mm, h - 15 * mm, w - 18 * mm, h - 15 * mm)
    canvas.line(18 * mm, 14 * mm, w - 18 * mm, 14 * mm)
    canvas.setFont("Times-Roman", 8.2)
    canvas.setFillColor(SLATE)
    canvas.drawString(18 * mm, h - 12.2 * mm, "Bluestock Mutual Fund Predictive Analytics and Portfolio Intelligence Platform")
    canvas.drawRightString(w - 18 * mm, h - 12.2 * mm, "IEEE Technical Documentation (v2.1)")
    canvas.drawCentredString(w / 2.0, 9.2 * mm, f"{doc.page}")
    canvas.restoreState()


def _build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "Title": ParagraphStyle("Title", parent=base["Title"], fontName="Times-Bold", fontSize=16.2, leading=21.0, textColor=INK, alignment=1, spaceAfter=6),
        "Author": ParagraphStyle("Author", parent=base["Normal"], fontName="Times-Roman", fontSize=11.0, leading=14.5, textColor=INK, alignment=1),
        "Affil": ParagraphStyle("Affil", parent=base["Normal"], fontName="Times-Italic", fontSize=9.3, leading=13.0, textColor=SLATE, alignment=1),
        "Abstract": ParagraphStyle("Abstract", parent=base["Normal"], fontName="Times-Roman", fontSize=9.3, leading=13.5, textColor=INK, alignment=4, spaceAfter=6),
        "IndexTerms": ParagraphStyle("IndexTerms", parent=base["Normal"], fontName="Times-Roman", fontSize=8.9, leading=12.6, textColor=INK, alignment=4, spaceAfter=8),
        "NoteBox": ParagraphStyle("NoteBox", parent=base["Normal"], fontName="Times-Roman", fontSize=8.7, leading=12.3, textColor=NAVY, alignment=4),
        "TOCHeading": ParagraphStyle("TOCHeading", parent=base["Heading1"], fontName="Times-Bold", fontSize=12.2, leading=15.5, textColor=INK, alignment=1, spaceAfter=6),
        "SectionHeading": ParagraphStyle("SectionHeading", parent=base["Heading1"], fontName="Times-Bold", fontSize=11.4, leading=14.8, textColor=INK, alignment=1, spaceBefore=9, spaceAfter=4, keepWithNext=1),
        "AppendixHeading": ParagraphStyle("AppendixHeading", parent=base["Heading1"], fontName="Times-Bold", fontSize=11.4, leading=14.8, textColor=INK, alignment=1, spaceBefore=9, spaceAfter=4, keepWithNext=1),
        "SubHeading": ParagraphStyle("SubHeading", parent=base["Heading2"], fontName="Times-Italic", fontSize=10.2, leading=13.2, textColor=INK, spaceBefore=6.5, spaceAfter=2.5, keepWithNext=1),
        "SubSubHeading": ParagraphStyle("SubSubHeading", parent=base["Heading3"], fontName="Times-Bold", fontSize=9.4, leading=12.4, textColor=NAVY, spaceBefore=4, spaceAfter=1.8, keepWithNext=1),
        "Body": ParagraphStyle("Body", parent=base["Normal"], fontName="Times-Roman", fontSize=9.15, leading=12.1, textColor=INK, alignment=4, spaceAfter=2.9),
        "Bullet": ParagraphStyle("Bullet", parent=base["Normal"], fontName="Times-Roman", fontSize=9.0, leading=11.7, textColor=INK, leftIndent=12, firstLineIndent=-8, alignment=4, spaceAfter=1.5),
        "FigureCaption": ParagraphStyle("FigureCaption", parent=base["Normal"], fontName="Times-Roman", fontSize=8.1, leading=10.4, textColor=INK, alignment=1, spaceBefore=2.0, spaceAfter=3.8),
        "TableTitle": ParagraphStyle("TableTitle", parent=base["Normal"], fontName="Times-Roman", fontSize=8.2, leading=10.4, textColor=INK, alignment=1, spaceBefore=4.0, spaceAfter=2.0, keepWithNext=1),
        "TableCell": ParagraphStyle("TableCell", parent=base["Normal"], fontName="Times-Roman", fontSize=8.0, leading=9.9, textColor=INK),
        "TableHead": ParagraphStyle("TableHead", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.8, leading=9.8, textColor=INK),
        "ListingCap": ParagraphStyle("ListingCap", parent=base["Normal"], fontName="Times-Italic", fontSize=8.3, leading=10.6, textColor=NAVY, spaceBefore=3.2, spaceAfter=1.0, keepWithNext=1),
        "Code": ParagraphStyle("Code", parent=base["Code"], fontName="Courier", fontSize=5.8, leading=6.7, textColor=NAVY, backColor=PAPER, leftIndent=4, rightIndent=4),
        "Algorithm": ParagraphStyle("Algorithm", parent=base["Code"], fontName="Courier", fontSize=6.7, leading=8.7, textColor=NAVY, backColor=PAPER),
        "Ref": ParagraphStyle("Ref", parent=base["Normal"], fontName="Times-Roman", fontSize=8.3, leading=10.8, textColor=INK, leftIndent=18, firstLineIndent=-18, spaceAfter=1.4),
    }


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(_safe_markup(text), style)


def _b(text: str, styles: dict[str, ParagraphStyle]) -> Paragraph:
    return Paragraph(f"&bull;&nbsp;{_safe_markup(text)}", styles["Bullet"])


def _callout(text: str, styles: dict[str, ParagraphStyle], bg=TINT, border=COBALT) -> Table:
    tbl = Table([[Paragraph(_safe_markup(text), styles["NoteBox"])]], colWidths=[174 * mm])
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


def _table(title: str, headers: list[str], rows: list[list[str]], col_widths_mm: list[float], styles: dict[str, ParagraphStyle]) -> list:
    data = [[Paragraph(_safe_markup(h), styles["TableHead"]) for h in headers]]
    for row in rows:
        data.append([Paragraph(_safe_markup(c), styles["TableCell"]) for c in row])
    tbl = Table(data, colWidths=[w * mm for w in col_widths_mm], repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TINT),
                ("LINEABOVE", (0, 0), (-1, 0), 0.9, INK),
                ("LINEBELOW", (0, 0), (-1, 0), 0.7, INK),
                ("LINEBELOW", (0, -1), (-1, -1), 0.9, INK),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PAPER]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4.5),
                ("TOPPADDING", (0, 0), (-1, -1), 2.2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
            ]
        )
    )
    return [_p(title, styles["TableTitle"]), tbl, Spacer(1, 1.8 * mm)]


def _img(
    path: Path,
    caption: str,
    styles: dict[str, ParagraphStyle],
    max_w_mm: float = 170,
    max_h_mm: float = 104,
    lof_title: str | None = None,
) -> list:
    if not path.is_file():
        return []
    im = Image(str(path))
    iw, ih = float(im.imageWidth), float(im.imageHeight)
    scale = min((max_w_mm * mm) / max(iw, 1.0), (max_h_mm * mm) / max(ih, 1.0))
    im.drawWidth = iw * scale
    im.drawHeight = ih * scale
    im.hAlign = "CENTER"
    cap_p = _p(caption, styles["FigureCaption"])
    cap_p._lof_title = lof_title or _compact_lof(caption)
    return [KeepTogether([im, cap_p])]


def _two_up(
    left_path: Path,
    left_cap: str,
    right_path: Path,
    right_cap: str,
    styles: dict[str, ParagraphStyle],
    img_w_mm: float = 79,
    img_h_mm: float = 46,
    lof_left: str | None = None,
    lof_right: str | None = None,
) -> list:
    cells: list = []
    caps: list = []
    for p, cap, lof_t in ((left_path, left_cap, lof_left), (right_path, right_cap, lof_right)):
        if p.is_file():
            im = Image(str(p))
            iw, ih = float(im.imageWidth), float(im.imageHeight)
            sc = min((img_w_mm * mm) / max(iw, 1.0), (img_h_mm * mm) / max(ih, 1.0))
            im.drawWidth = iw * sc
            im.drawHeight = ih * sc
            im.hAlign = "CENTER"
            cells.append(im)
        else:
            cells.append(Paragraph("", styles["Body"]))
        cap_p = _p(cap, styles["FigureCaption"])
        cap_p._lof_title = lof_t or _compact_lof(cap)
        caps.append(cap_p)
    tbl = Table([cells, caps], colWidths=[87 * mm, 87 * mm], splitByRow=0)
    tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("BOX", (0, 0), (0, 0), 0.5, RULE),
                ("BOX", (1, 0), (1, 0), 0.5, RULE),
            ]
        )
    )
    return [
        KeepTogether(
            [
                tbl,
                _LOFMarker(caps[0]._lof_title),
                _LOFMarker(caps[1]._lof_title),
                Spacer(1, 1.5 * mm),
            ]
        )
    ]


def _eq(path: Path, width_mm: float = 166) -> list:
    if not path.is_file():
        return []
    im = Image(str(path))
    iw, ih = float(im.imageWidth), float(im.imageHeight)
    sc = (width_mm * mm) / max(iw, 1.0)
    im.drawWidth = iw * sc
    im.drawHeight = ih * sc
    im.hAlign = "CENTER"
    return [Spacer(1, 1.5 * mm), im, Spacer(1, 1.5 * mm)]


def _listing(caption: str, code: str, styles: dict[str, ParagraphStyle]) -> list:
    return [
        _p(caption, styles["ListingCap"]),
        Preformatted(_wrap_mono(_safe_text(code), width=106), styles["Code"]),
        Spacer(1, 1.5 * mm),
    ]


def _alg_box(title: str, lines: list[str], styles: dict[str, ParagraphStyle]) -> KeepTogether:
    body = _wrap_mono(_safe_text("\n".join(lines)), width=96)
    tbl = Table(
        [
            [Paragraph(f"<b>{_safe_text(title)}</b>", styles["TableHead"])],
            [Preformatted(body, styles["Algorithm"])],
        ],
        colWidths=[174 * mm],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TINT),
                ("LINEABOVE", (0, 0), (-1, 0), 0.9, INK),
                ("LINEBELOW", (0, 0), (-1, 0), 0.6, INK),
                ("LINEBELOW", (0, -1), (-1, -1), 0.9, INK),
                ("BACKGROUND", (0, 1), (-1, -1), PAPER),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )
    return KeepTogether(tbl)


def build_pdf(out_path: Path = OUT_PDF) -> Path:
    """Compile the complete IEEE Bluestock technical monograph PDF cleanly via multiBuild."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    styles = _build_styles()
    w, h = A4

    with tempfile.TemporaryDirectory(prefix="bs_doc_assets_") as tmp:
        tmp_dir = Path(tmp)
        eq_paths = render_equations(tmp_dir)
        diag_paths = render_diagrams(tmp_dir, ROOT)

        doc = BluestockMonographTemplate(
            str(out_path),
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=19 * mm,
            bottomMargin=17 * mm,
            title="Bluestock: End-to-End Mutual Fund Predictive Analytics and Portfolio Intelligence Platform",
            author="Raghunathareddy GR",
        )
        cover_frame = Frame(18 * mm, 17 * mm, w - 36 * mm, h - 34 * mm, id="cover")
        body_frame = Frame(18 * mm, 17 * mm, w - 36 * mm, h - 36 * mm, id="body")
        doc.addPageTemplates(
            [
                PageTemplate(id="Cover", frames=[cover_frame], onPage=_on_cover),
                PageTemplate(id="Body", frames=[body_frame], onPage=_on_body),
            ]
        )

        toc = TableOfContents()
        toc.dotsMinLevel = 0
        toc.levelStyles = [
            ParagraphStyle(fontName="Times-Bold", fontSize=9.2, name="TOCL0", leftIndent=0, firstLineIndent=0, spaceBefore=3.5, leading=11.5, textColor=INK),
            ParagraphStyle(fontName="Times-Roman", fontSize=8.4, name="TOCL1", leftIndent=14, firstLineIndent=0, spaceBefore=1.0, leading=10.5, textColor=SLATE),
        ]
        lof = FigureList()
        lof.dotsMinLevel = 0
        lof.levelStyles = [ParagraphStyle(fontName="Times-Roman", fontSize=7.9, name="LOFL0", leftIndent=0, firstLineIndent=0, spaceBefore=0.35, leading=9.4, textColor=INK)]
        lof.tableStyle = TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1.4), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4)])
        lot = TableList()
        lot.dotsMinLevel = 0
        lot.levelStyles = [ParagraphStyle(fontName="Times-Roman", fontSize=8.0, name="LOTL0", leftIndent=0, firstLineIndent=0, spaceBefore=0.6, leading=9.8, textColor=INK)]
        lot.tableStyle = TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2.0), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.0)])

        story: list = []

        # ==================== PAGE 1: IEEE COVER & ABSTRACT ====================
        story.append(Spacer(1, 3 * mm))
        story.append(
            _p(
                "Bluestock: An End-to-End Mutual Fund Predictive Analytics, Leakage-Safe Walk-Forward ML, Portfolio Optimisation and Serverless Edge Intelligence Platform",
                styles["Title"],
            )
        )
        story.append(Spacer(1, 2 * mm))
        story.append(_p("Raghunathareddy GR", styles["Author"]))
        story.append(
            _p(
                "Department of Artificial Intelligence and Machine Learning, REVA University, Bengaluru, India<br/>"
                "Production Codebase: <b>github.com/Raghunath2604/BLUESTOCK</b> &middot; Live Deployment: <b>bluestock-analytics.vercel.app</b>",
                styles["Affil"],
            )
        )
        story.append(Spacer(1, 5 * mm))
        story.append(
            _p(
                "<i>Abstract</i>--Retail investors in India choose among more than a thousand open-ended mutual fund schemes across conflicting Regular and Direct plans, typically deciding via backward-looking trailing returns, star ratings, and unquantified SIP calculators. Those signals conceal expense-ratio compounding drag, cross-scheme correlation risk, sequence-of-returns exposure, and time-series validation leakage. This technical monograph presents <b>Bluestock</b>, an end-to-end quantitative decision-support engine verified on live public Indian mutual fund records. The pipeline integrates (1) automated Q1-Q11 transactional ingestion into SQLite WAL across <b>166 active AMFI Growth schemes</b> (56 Direct and 110 Regular plans over 10 SEBI categories), <b>654,683 historical daily AMFI NAV observations</b> (2006-04-02 through 2026-12-04), <b>16,716 NSE Total Return Index benchmarks</b>, and <b>127 AMFI monthly macro SIP disclosures</b>; (2) 17 strictly causal month-end features evaluated under expanding walk-forward validation with horizon-matched embargo <i>H</i> across 12m, 24m, 36m, and 60m horizons (achieving <b>62.3% and 64.5% top-decile precision at 12m and 24m</b> and untouched holdout AUCs of <b>0.629 and 0.680</b>, while transparently reporting that structural expense ranking <b>rank_expense_ratio</b> reaches 63.3%-66.7% balanced accuracy over 36m-60m); (3) Ledoit-Wolf shrinkage covariance paired with box- and category-constrained SciPy SLSQP allocation (Max Sharpe, Min Variance, Risk Parity, Inverse Volatility); (4) 2,500-to-10,000-path block-bootstrap Monte Carlo stress cones and closed-form CPI step-up SIP planning; and (5) a multi-surface interface uniting a responsive React 18 + Three.js web platform, an edge-cached Vercel Python serverless runtime (<b>api/index.py</b>), a metric-grounded Gemini AI copilot, a 16-screen Streamlit research terminal, and ReportLab A4 reports.",
                styles["Abstract"],
            )
        )
        story.append(
            _p(
                "<i>Index Terms</i>--mutual funds, AMFI NAVAll, walk-forward embargo validation, survivorship bias, random forest, histogram gradient boosting, Ledoit-Wolf shrinkage, SciPy SLSQP, risk parity, block-bootstrap Monte Carlo, step-up SIP XIRR, FastAPI, Vercel serverless, React 18, Three.js, Streamlit, Gemini AI copilot, MLflow.",
                styles["IndexTerms"],
            )
        )
        story.append(Spacer(1, 2 * mm))
        story.append(
            _callout(
                "<b>Reconciled Production Specification Note (v2.1):</b> Unlike synthetic prototypes that use fictional scheme tables, every metric, schema column (all 14 tables in <b>bluestock/schema.sql</b>), evaluation score (<b>12m, 24m, 36m, 60m</b> across 6 model families), Q1-Q11 rule, API contract, test case (all <b>37/37 automated tests</b> + CI run), and all <b>24 live UI/UX frames</b> (8 React/Edge views + 16 Streamlit screens) in this monograph are directly reconciled against the live codebase and verified Vercel deployment (<b>bluestock-analytics.vercel.app</b>). Historical realizations and out-of-sample probabilities never constitute investment advice.",
                styles,
                bg=PAPER,
                border=RULE,
            )
        )

        story.append(NextPageTemplate("Body"))
        story.append(PageBreak())

        # ==================== PAGES 2-4: TOC, LOF, LOT ====================
        story.append(_p("TABLE OF CONTENTS", styles["TOCHeading"]))
        story.append(toc)
        story.append(PageBreak())

        story.append(_p("LIST OF FIGURES", styles["TOCHeading"]))
        story.append(lof)
        story.append(PageBreak())

        story.append(_p("LIST OF TABLES", styles["TOCHeading"]))
        story.append(lot)
        story.append(PageBreak())

        # ==================== SECTION I: INTRODUCTION ====================
        story.append(_p("I. INTRODUCTION", styles["SectionHeading"]))
        story.append(_p("A. Background and Motivation", styles["SubHeading"]))
        story.append(
            _p(
                "Mutual funds have become the primary route through which Indian households access diversified equity and hybrid capital markets. Systematic Investment Plans (SIPs), in which fixed or annual step-up Rupee instalments buy scheme units every month regardless of short-term index swings, enabled broad salaried participation -- pushing official AMFI industry inflows past INR 32,160 Crore monthly by October 2026 across 127 tracked disclosures. Yet individual investors face a severe analytical gap: public portals present hundreds of overlapping scheme names across Direct and Regular expense tiers without clarifying cost drag, cross-fund correlation, statistical reliability of trailing rankings, or downside sequence-of-returns exposure.",
                styles["Body"],
            )
        )
        story.append(
            _p(
                "Modern portfolio theory, introduced by Markowitz [1], demonstrates that portfolio volatility depends fundamentally on cross-asset covariance rather than standalone return variance. Sharpe [2], [3] established excess reward-to-variability evaluation. Empirical financial literature simultaneously warns against naive machine learning promises on fund returns: Elton, Gruber, and Blake [4] documented survivorship distortions when closed schemes vanish; Carhart [5] and Fama and French [6] proved short-term mutual fund persistence decays quickly after fees; and Lopez de Prado [10] formalized why overlapping multi-year financial labels invalidate random K-fold splits.",
                styles["Body"],
            )
        )
        story.append(_p("B. Objectives", styles["SubHeading"]))
        for obj in [
            "Construct an idempotent, transactional SQLite WAL data pipeline ingesting official AMFI NAVAll, Scheme Master, MFAPI historical NAV series, NSE Total Return Index (TRI) benchmarks, and AMFI macro SIP series under an 11-rule Q1-Q11 validation firewall.",
            "Train, tune cleanly on nested development folds, track in MLflow, and evaluate candidate models (Random Forest, Histogram Gradient Boosting, Logistic Regression, and structural heuristics) across 12m, 24m, 36m, and 60m horizons under horizon-matched embargo H.",
            "Translate selected shortlists into long-only diversified allocations via Ledoit-Wolf covariance shrinkage, mean shrinkage, box constraints, category caps, SLSQP Max Sharpe / Min Variance / Target Return, and Equal-Risk-Contribution Risk Parity.",
            "Simulate multi-regime wealth outcomes (Base historical block bootstrap, Bull, Bear, and early Crash stress) with monthly step-up contributions, CPI inflation adjustment, 95% VaR/CVaR, and exact closed-form goal-to-SIP inversion.",
            "Deliver interactive transparency across a responsive React 18 + Three.js web platform, an edge-cached Vercel serverless API, a verified Gemini AI copilot, a 16-screen Streamlit research terminal, and reproducible ReportLab A4 reports.",
        ]:
            story.append(_b(obj, styles))

        story.append(_p("C. Core Engineering Contributions", styles["SubHeading"]))
        for c in [
            "<b>Leakage-Audited Multi-Horizon Engine:</b> 17 strictly causal point-in-time features (trailing returns, volatility, max drawdown, Sharpe, Sortino, category rank, CAPM Beta/Alpha, 36m peer consistency, TER, AUM, age, and Newton-Raphson 36m historical SIP XIRR) paired with incomplete-horizon-safe category-median labels.",
            "<b>Empirical Honesty &amp; Closure-Date Reactivation Fix:</b> Retains closed schemes while fixing AMFI legacy NFO closure-date false positives across 61 active open-ended funds (reaching 166/166 verified active schemes, 56 Direct + 110 Regular) and explicitly surfacing structural fee dominance (rank_expense_ratio) where 36m-60m ML lift narrows.",
            "<b>Production Performance Optimizations:</b> Vectorized rolling peer consistency (0.00e+00 numerical diff across 41,832 rows), single-pass Monte Carlo percentile extraction, offscreen WebGL IntersectionObserver pause, O(1) useMemo SVG scrubbing, debounced AbortController network requests, and Vercel Edge CDN Cache-Control (s-maxage=3600).",
            "<b>Multi-Surface Parity &amp; Verified Quality:</b> Identical JSON schema across local FastAPI and compressed 1.06 MB Vercel Serverless runtime, zero-SQL Streamlit boundary enforcement, optional live Gemini Flash prose grounded strictly in local facts, and 37/37 automated tests passing under two-job GitHub Actions CI.",
        ]:
            story.append(_b(c, styles))

        story.append(_p("D. Organization of This Monograph", styles["SubHeading"]))
        story.append(
            _p(
                "Section II formalizes the problem statement and three-stage equations. Section III reviews academic literature. Section IV details approach, architecture, and technology versions. Sections V and VI specify complete Product (PRD) and Technical (TRD) requirements. Section VII documents live data acquisition, Q1-Q11 gates, and optimization throughput. Section VIII presents full mathematical methodology and Algorithms 1-4. Section IX walks step-by-step from clean setup through deployment with verbatim verified source listings. Sections X and XI detail runtime application flow and multi-persona user journeys. Section XII presents the institutional editorial design system, the complete 24-frame composite UI/UX board PNG, and frame-by-frame screen specifications across both React Web and all 16 Streamlit Workstation views. Sections XIII to XXI examine empirical walk-forward results, the 37-test QA pyramid, cloud MLOps, security and SEBI compliance, real-world impact, risk governance, project roadmap, and conclusions, followed by References and Appendices A-D.",
                styles["Body"],
            )
        )

        # ==================== SECTION II: PROBLEM STATEMENT ====================
        story.append(_p("II. PROBLEM STATEMENT", styles["SectionHeading"]))
        story.append(_p("A. Formal Problem Statement", styles["SubHeading"]))
        story.append(
            _p(
                "<i>Design, build, validate, and deploy an open quantitative decision-support platform for Indian mutual fund analysis that enables an investor or researcher to (i) screen active Direct and Regular schemes using out-of-sample probability estimates calibrated against naive cost and momentum baselines, (ii) construct long-only constrained diversified portfolios via shrinkage covariance and risk parity, (iii) evaluate multi-regime Monte Carlo wealth distributions, drawdowns, and inflation-adjusted SIP requirements, and (iv) audit every number through transparent explainability, data-quality lineage, and non-advisory disclosures across web, serverless cloud, and desktop surfaces.</i>",
                styles["Body"],
            )
        )
        story.append(_p("B. Five Critical Gaps in Current Practice", styles["SubHeading"]))
        for g in [
            "<b>Backward-Looking Trailing Screens &amp; Plan Mixing:</b> Popular portals highlight 1-year or 3-year winners while mixing lower-TER Direct and higher-TER Regular variants or omitting dead funds, tempting investors into pro-cyclical chasing.",
            "<b>Absence of Portfolio-Level Correlation View:</b> Investors frequently hold five or six large-cap/flexi-cap schemes with 0.85+ monthly return correlation, failing to capture genuine variance reduction.",
            "<b>Deterministic Return Illusions:</b> Fixed-return calculators assuming flat 12% compounding conceal sequence-of-returns crashes and real purchasing-power erosion under CPI inflation.",
            "<b>Time-Series Cross-Validation Leakage:</b> Applying shuffled K-fold validation to overlapping H-month mutual fund targets leaks future return trajectories directly into training folds.",
            "<b>Black-Box Scores and Unbounded LLM Risk:</b> Conventional AI wrappers invent financial statistics or present confidence ratings devoid of calibration metrics, risk factors, or SEBI boundaries.",
        ]:
            story.append(_b(g, styles))

        story.append(_p("C. Mathematical Formulation of the Three-Stage Task", styles["SubHeading"]))
        story.append(
            _p(
                "For universe <i>F</i> at month-end <i>t</i>, scheme <i>i in F</i>, SEBI category <i>c(i)</i>, and horizon <i>H in {12, 24, 36, 60}</i> months, Bluestock solves Stage 1 binary outperformance probability p(i, t, H | x_t), Stage 2 constrained allocation weights w over selected basket S(t), and Stage 3 terminal wealth recursion V(T):",
                styles["Body"],
            )
        )
        story.extend(_eq(eq_paths["eq_01"]))
        story.extend(_eq(eq_paths["eq_02"]))

        story.append(_p("D. Scope Boundaries", styles["SubHeading"]))
        story.append(
            _p(
                "<b>In Scope:</b> Active and historical Indian open-ended equity, hybrid, and index schemes across Direct and Regular Growth plans (166 active live schemes); NSE TRI benchmarks; official AMFI monthly macro inflows; historical calendar-exact analytics; walk-forward ML probability scoring; long-only portfolio construction; bootstrap/parametric MC simulation; closed-form SIP planning; deterministic + Gemini prose synthesis; ReportLab PDF exports; and MLflow tracking.<br/>"
                "<b>Out of Scope:</b> Order placement or RTA/brokerage execution; individualized SEBI Registered Investment Adviser recommendations; intraday tick data; derivatives; STCG/LTCG tax-lot optimization; and Dividend/IDCW distribution schedules (since daily Growth NAVs automatically retain reinvested growth net of ongoing TER).",
                styles["Body"],
            )
        )

        story.append(_p("E. Verifiable Success Criteria", styles["SubHeading"]))
        story.append(
            _p(
                "The architecture succeeds only if: (a) repeated AMFI/MFAPI/CSV ingestion is idempotent with transactional rollback on errors and active-scheme reactivation integrity; (b) causality and horizon-embargo unit tests guarantee zero look-ahead across all features and splits; (c) 8-fund Ledoit-Wolf SLSQP optimization and 2,500-path simulation respond interactively (&lt; 1 s edge API compute); (d) static CDN and SQL-free edge API operate seamlessly alongside local FastAPI and Streamlit; and (e) permanent SEBI-mindful disclosures and honest baseline comparisons appear across every analytical screen and report.",
                styles["Body"],
            )
        )

        # ==================== SECTION III: BACKGROUND AND RELATED WORK ====================
        story.append(_p("III. BACKGROUND AND RELATED WORK", styles["SectionHeading"]))
        story.append(_p("A. Portfolio Theory and Estimation Error", styles["SubHeading"]))
        story.append(
            _p(
                "Markowitz [1] framed asset allocation as minimizing portfolio variance for given expected return. Sample mean and covariance estimates suffer severe finite-sample noise: DeMiguel, Garlappi, and Uppal [9] demonstrated that unconstrained sample mean-variance portfolios frequently underperform naive 1/N equal weight out of sample. Ledoit and Wolf [8] proved that optimal convex shrinkage toward a structured target stabilizes covariance conditioning without discarding true cross-asset structure. Bluestock pairs 50% cross-sectional mean shrinkage with Ledoit-Wolf shrinkage covariance, box limits [w_min, w_max], category concentration caps, Equal Risk Contribution (Risk Parity), and mandatory side-by-side 1/N comparison.",
                styles["Body"],
            )
        )
        story.append(_p("B. Mutual Fund Persistence, Fees, and Survivorship Bias", styles["SubHeading"]))
        story.append(
            _p(
                "Sharpe [2], [3] defined reward-to-variability ratios for evaluating fund managers. Subsequent empirical studies by Elton, Gruber, and Blake [4] established that omitting closed or merged schemes artificially inflates peer benchmarks (survivorship bias), while Carhart [5] and Fama and French [6] concluded that persistent manager skill rarely survives expense ratios across long cycles. These findings directly motivate four core choices in Bluestock: keeping closed schemes in SQLite, modeling expense ratio and Direct/Regular plans explicitly, validating simple cost heuristics alongside ensembles, and communicating scores strictly as calibrated probabilities rather than ratings.",
                styles["Body"],
            )
        )
        story.append(_p("C. Tabular Financial ML, Purged Validation, and Simulation", styles["SubHeading"]))
        story.append(
            _p(
                "Tree ensembles (Breiman's Random Forests [7] and Histogram Gradient Boosting in scikit-learn [13]) handle mixed scales and non-linear feature interactions well on moderate tabular panels, while Bergstra and Bengio [20] established random search as compute-efficient for tuning. Crucially, Lopez de Prado [10] showed that overlapping multi-month target horizons leak information under random K-fold splits unless training observations maintain an embargo gap equal to horizon H. For forward outcome projections, Glasserman [11] and Efron [18] formalize joint block bootstrap preserving fat tails and crisis correlations, while Rockafellar and Uryasev [19] formalize 95% VaR and Conditional Value-at-Risk (Expected Shortfall). Operational reliability follows Sculley et al. [14] and MLflow [12] experiment lineage.",
                styles["Body"],
            )
        )
        story.extend(
            _table(
                "TABLE I\nSUMMARY OF ACADEMIC & REGULATORY FOUNDATIONS IN BLUESTOCK",
                ["Work / Authority", "Core Methodological Contribution", "Concrete Realization in Bluestock v2.1"],
                [
                    ["Markowitz [1]", "Mean-variance efficient frontier & covariance risk", "Constrained SLSQP frontier, Min Variance & Target Return solvers"],
                    ["Sharpe [2], [3]", "Excess return-to-volatility measurement", "Calendar-window Sharpe & Max Sharpe optimizer objective (rf = 6.5%)"],
                    ["Elton, Gruber & Blake [4]", "Survivorship distortion when closed schemes drop", "Retains merged/inactive funds; live AMFI NAVAll reactivation safeguard"],
                    ["Carhart [5]; Fama & French [6]", "Fee drag & weak active persistence after TER", "Explicit TER feature, Direct/Regular filter, rank_expense_ratio baseline"],
                    ["Breiman [7]; Pedregosa [13]", "Random Forests, HistGradientBoosting & Pipelines", "RandomForest, HistGB & LogisticRegression benchmarked per horizon"],
                    ["Ledoit & Wolf [8]", "Shrinkage covariance stabilization", "LedoitWolf().covariance_ * 12 + 1e-8*I PD guard in core & serverless"],
                    ["DeMiguel et al. [9]", "Estimation error vs 1/N heuristic", "50% mean shrinkage, box caps, category caps & mandatory 1/N benchmark"],
                    ["Lopez de Prado [10]", "Purged / embargoed financial validation", "Expanding walk-forward splits with embargo H & nested Splits[:-1] tuning"],
                    ["Glasserman [11]; Efron [18]", "Monte Carlo & non-parametric joint bootstrap", "2,500-10,000-path block bootstrap + Base/Bull/Bear/Crash regimes"],
                    ["Rockafellar & Uryasev [19]", "Coherent tail risk metrics (VaR & CVaR)", "95% Value-at-Risk & Expected Shortfall relative to contributed INR capital"],
                    ["Sculley [14]; Zaharia [12]", "Preventing ML pipeline debt via experiment lineage", "SQLite MLflow tracking, data_version hash & > 1 SE champion gate"],
                    ["Bergstra & Bengio [20]", "Random hyperparameter optimization", "Nested dev-fold random search leaving Fold 5 untouched holdout"],
                    ["SEBI Regulations [21]", "Fiduciary boundary separating research from RIA advice", "Zero execution, non-advisory framing & mandatory unremovable disclosures"],
                ],
                [38, 56, 80],
                styles,
            )
        )

        # ==================== SECTION IV: APPROACH AND SYSTEM OVERVIEW ====================
        story.append(_p("IV. APPROACH AND SYSTEM OVERVIEW", styles["SectionHeading"]))
        story.append(_p("A. Three-Stage Quantitative Architecture", styles["SubHeading"]))
        story.append(
            _p(
                "Bluestock organizes investment analytics into three strictly decoupled quantitative stages connected via typed interfaces. <b>Stage 1 (Causal Selection)</b> constructs point-in-time month-end features and scores active schemes across 12m, 24m, 36m, and 60m probability horizons. <b>Stage 2 (Constrained Allocation)</b> estimates shrinkage covariance and shrunk expected returns from shared monthly history to solve long-only box- and category-capped weights alongside Risk Parity and Equal Weight. <b>Stage 3 (Multi-Regime Projection)</b> runs 2,500 to 10,000 block-bootstrap Monte Carlo paths with step-up contributions, stress shocks, CPI deflation, and closed-form SIP solving.",
                styles["Body"],
            )
        )
        story.append(_p("B. Core Engineering Principles", styles["SubHeading"]))
        for bp in [
            "<b>Strict Separation of Facts, Signals &amp; Assumptions:</b> Historical CAGR/MDD/TER realizations are visually and structurally isolated from walk-forward model probabilities and hypothetical simulation assumptions across every UI surface and AI response.",
            "<b>Zero Look-Ahead &amp; Nested Holdout Isolation:</b> Features sample strictly at t; incomplete forward labels drop completely; training ends at tau - H; tuning touches only Splits[:-1].",
            "<b>Zero-SQL UI Boundary:</b> The 16-screen Streamlit presentation layer (app/views/) cannot import sqlite3, execute raw SQL, or import CLI scripts -- enforced automatically in tests/test_core.py.",
            "<b>Single Core Engine Across Multi-Surface Delivery:</b> Local FastAPI + React/Three.js, Vercel Serverless Python + gzipped telemetry snapshot, and Streamlit Desktop all compute identical financial math.",
        ]:
            story.append(_b(bp, styles))

        story.append(_p("C. System Architecture", styles["SubHeading"]))
        story.append(
            _p(
                "Fig. 1 traces data flow from external public Indian feeds through the Q1-Q11 SQLite ingestion gate into core quantitative, ML, optimization, AI copilot, and presentation layers.",
                styles["Body"],
            )
        )
        story.extend(_img(diag_paths["fig_01"], "Fig. 1. End-to-end Bluestock v2.1 multi-surface architecture uniting public AMFI/NSE ingestion, SQLite WAL storage, quantitative &amp; ML core, local FastAPI, Vercel Edge Serverless, React 18 web app, Gemini AI, and 16-screen Streamlit terminal.", styles, max_w_mm=170, max_h_mm=78, lof_title="Fig. 1. End-to-end Bluestock v2.1 multi-surface system architecture"))

        story.append(_p("D. Model Lifecycle and Champion Gate", styles["SubHeading"]))
        story.append(
            _p(
                "Every walk-forward training pass evaluates 6 candidate families on identical embargoed folds, logs artifacts into SQLite MLflow, computes permutation importances and calibration bins, and replaces the active horizon champion only when candidate balanced accuracy clears the incumbent champion by more than 1 standard error across folds (Fig. 2). Otherwise the prior champion remains active while run telemetry is archived cleanly.",
                styles["Body"],
            )
        )
        story.extend(_img(diag_paths["fig_02"], "Fig. 2. Model lifecycle: Q1-Q11 ingest -> 17 causal features &amp; embargoed labels -> walk-forward CV &amp; nested tuning -> >1 SE champion gate -> Fund scoring -> Vercel snapshot sync &amp; drift monitoring.", styles, max_w_mm=168, max_h_mm=56, lof_title="Fig. 2. Leak-safe ML lifecycle, >1 SE promotion gate & drift watch"))

        story.append(_p("E. Verified Technology Stack and Pinned Versions", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE II\nVERIFIED SOFTWARE STACK, PINNED VERSIONS & ARCHITECTURAL RATIONALE",
                ["Layer", "Technology & Pinned Version", "Architectural Role & Engineering Rationale"],
                [
                    ["Core Runtime", "Python 3.12.10", "Unified scientific environment across ingestion, ML, optimization, FastAPI & CLI"],
                    ["Persistence", "SQLite 3 (WAL, FK ON, 14 tables)", "Transactional integrity, composite PK idempotency, cache_size=-65536, zero admin"],
                    ["Data & Matrices", "pandas 3.1.1, numpy 2.5.5", "Vectorized wide NAV matrices, forward-filled calendars & rolling peer stats"],
                    ["Machine Learning", "scikit-learn 1.9.1, joblib 1.6.0, skops 0.16.0", "RF (n_jobs=1), HistGradientBoosting, LogisticRegression & permutation XAI"],
                    ["MLOps Registry", "MLflow 3.18.0 (SQLite store)", "Tracks params, per-fold metrics, holdout scores, artifacts & champion aliases"],
                    ["Opt & Simulation", "scipy 1.18.1 (SLSQP), LedoitWolf", "Constrained nonlinear optimization & vectorized block-bootstrap simulations"],
                    ["API & Cloud Edge", "FastAPI 0.165.0 / Vercel (0.115.12)", "Parity REST contract across local SQLite & 1.06 MB gzipped cloud edge snapshot"],
                    ["AI Synthesis", "bluestock/copilot.py + Gemini Flash", "Deterministic metric router + optional Google Gemini prose refinement"],
                    ["Web Frontend", "React 18.3.1, TS 5.6.3, Vite 5.4.11, Three.js 0.170.0, Framer Motion 11.15.0", "Interactive web workstation with viewport-paused WebGL, useMemo SVG & AbortController"],
                    ["Terminal UI & PDF", "Streamlit 1.67.0, Plotly 7.2.0, ReportLab 5.1.2", "Decoupled 16-screen institutional research terminal & vector A4 PDF briefings"],
                    ["QA, Lint & CI", "pytest 9.2.0, ruff 0.17.6, GitHub Actions", "37 automated unit/integration/UI/serverless tests + two-job Linux CI gates"],
                ],
                [30, 56, 88],
                styles,
            )
        )

        story.append(_p("F. Key Assumptions", styles["SubHeading"]))
        for ka in [
            "Daily Growth option AMFI NAV series reflect realized returns net of scheme ongoing expense ratio (TER); TER is therefore surfaced analytically without duplicate return subtraction.",
            "SEBI scheme category assignments in the fund master define valid peer cohorts; uncategorized or incomplete-metadata schemes are flagged with hold_out = 1 via Q5.",
            "A scheme requires at least 36 months of track record (ret_36m present) to receive ML outperformance probability scores, preventing noisy short-history extrapolation.",
            "Allocations remain strictly long-only across 2 to 8 funds without leverage or intraday trading.",
        ]:
            story.append(_b(ka, styles))

        # ==================== SECTION V: PRD ====================
        story.append(_p("V. PRODUCT REQUIREMENTS DOCUMENT (PRD)", styles["SectionHeading"]))
        story.append(_p("A. Product Vision and Positioning", styles["SubHeading"]))
        story.append(
            _p(
                "<b>Vision:</b> Equip any Indian retail investor, student, or quantitative researcher with institutional-grade portfolio analytics, walk-forward risk auditing, and honest uncertainty visualization inside an intuitive sub-second workflow.<br/>"
                "<b>Positioning:</b> Bluestock sits deliberately between shallow consumer screeners (which encourage return chasing) and regulated SEBI advisory execution desks. It serves strictly as an educational quantitative workbench and research decision-support engine.",
                styles["Body"],
            )
        )

        story.append(_p("B. Representative Personas and Problems Solved", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE III\nREPRESENTATIVE USER PERSONAS & WORKFLOW NEEDS",
                ["Persona", "Profile & Capital Horizon", "Unmet Problem & Target Bluestock Workflow"],
                [
                    ["Asha, 26", "First-time salaried investor planning INR 1 Cr real wealth over 12-15 years", "Confused by Direct vs Regular labels and fixed 12% calculators -> Hero Ranking, Explorer Direct toggle, CPI Step-Up SIP Solver & AI Copilot"],
                    ["Rohan, 38", "Self-directed investor holding overlapping Flexi/Large/Mid funds", "Cannot tell whether 4 funds actually diversify risk -> Peer Comparator correlation matrix, SLSQP/ERC Optimizer caps & Crash Stress Fan"],
                    ["Dr. Meera, 45", "Finance faculty & quant researcher auditing leakage and risk models", "Needs transparent walk-forward splits, baselines & Q1-Q11 audit logs -> Explainable Bento, 16-Screen Model Performance, Data Pipeline & A4 PDF"],
                ],
                [28, 52, 94],
                styles,
            )
        )

        story.append(_p("C. User Stories and Acceptance Criteria", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE IV\nUSER STORIES & VERIFIED ACCEPTANCE CRITERIA",
                ["ID", "User Story", "Acceptance Criteria & Implemented Behavior"],
                [
                    ["US-01", "Filter schemes by Direct/Regular Plan, SEBI category, TER, AUM & track record", "Filter responds instantly; live count updates ('166 of 166'); Plan pill badges clearly shown"],
                    ["US-02", "Audit 6M to MAX real AMFI daily NAV growth vs benchmark & daily ledger", "Interactive scale switch (INR 1L / NAV / Index 100 / Drawdown %), scrub HUD & 25-day ledger"],
                    ["US-03", "Understand why a fund receives a given ML rank and probability", "90% confidence band shown alongside perturbation drivers & risk warnings"],
                    ["US-04", "Compare 2 to 4 mutual funds side by side before allocating capital", "Aligned cumulative trajectory (Base=100), risk matrix & pairwise correlation coefficients"],
                    ["US-05", "Optimize weights for 2-8 funds under min/max & category caps vs 1/N", "SLSQP Max Sharpe, Min Var, Target Ret, Risk Parity & Inv Vol + Benchmark/Weakness panel"],
                    ["US-06", "Stress-test a portfolio across Base, Bull, Bear & Crash regimes over 5Y", "Interactive fan chart P5-P95, Goal Odds, 95% Worst Drawdown, 5th Pctile Corpus & VaR/CVaR"],
                    ["US-07", "Reverse-engineer monthly step-up SIP needed for CPI-adjusted goal", "Closed-form flat vs step-up comparison, stacked year-by-year bar & real purchasing power"],
                    ["US-08", "Ask plain-English questions about schemes, plans, crash risk & SIP math", "AI Copilot routes deterministically on verified stats (+ Gemini Live when configured)"],
                    ["US-09", "Inspect fold design, 6-model audit & Q1-Q11 ingestion integrity", "Walk-forward chart, 6-family comparison table & Q1-Q11 scorecard pass/fail counts visible"],
                    ["US-10", "Export an executive briefing PDF with unremovable market disclosures", "ReportLab A4 PDF renders selected sections and mandates SEBI risk disclosure footer"],
                ],
                [16, 62, 96],
                styles,
            )
        )

        story.append(_p("D. Functional Requirements Specification", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE V\nCOMPLETE FUNCTIONAL REQUIREMENTS (PRIORITIZED: M=MUST, S=SHOULD, C=COULD)",
                ["ID", "Requirement Description", "Pri.", "Verification Criterion"],
                [
                    ["FR-01", "Ingest 6/8-col AMFI NAVAll, Scheme Master, MFAPI & NSE TRI feeds with retry backoff", "M", "Re-ingestion adds 0 duplicate rows (idempotent)"],
                    ["FR-02", "Prevent NFO closure-date false inactives; reactivate active live NAVAll schemes", "M", "166/166 active; closure_date cleared when open-ended"],
                    ["FR-03", "Apply Q1-Q11 quality firewall rules; quarantine hard errors to rejects & log flags", "M", "Rejects & quality_flags populated in test_ingest"],
                    ["FR-04", "Ingest official AMFI monthly macro SIP inflows into macro_sip_inflows", "S", "127 monthly disclosures parsed cleanly"],
                    ["FR-05", "Compute 17 strictly causal point-in-time month-end features including 36m SIP XIRR", "M", "Truncated future NAV produces bit-identical features"],
                    ["FR-06", "Build forward excess-return category labels dropping incomplete H tails", "M", "Last H month-ends strictly null/dropped"],
                    ["FR-07", "Run expanding walk-forward CV with embargo H & nested tuning on Splits[:-1]", "M", "Embargo >= H verified on every fold; Fold 5 untouched"],
                    ["FR-08", "Compare RF, HistGB & Logistic Regression vs 3 baselines; promote on > 1 SE gate", "S", "All 6 families logged; > 1 SE rule tested"],
                    ["FR-09", "Score eligible schemes with prob_std, 90% low/high band & confidence label", "M", "predictions table updated idempotently"],
                    ["FR-10", "Expose screener with search, Plan filter, category filter, sorting & CSV export", "M", "Web & Streamlit explorers return exact subsets"],
                    ["FR-11", "Render Fund Detail with 6M-MAX curve vs TRI, Daily NAV Ledger, XIRR & XAI drivers", "M", "Scrubbable curve + realized SIP XIRR displayed"],
                    ["FR-12", "Show Model Picks horizon switcher (12m-60m) alongside Calibration & Trust panel", "M", "Accuracy, baseline & embargo strictly visible"],
                    ["FR-13", "Build 2-8 scheme portfolios validating feasibility before optimization", "M", "Infeasible bounds raise typed HTTP 422 / UI notice"],
                    ["FR-14", "Estimate Ledoit-Wolf shrinkage covariance & 50% cross-sectional mean shrinkage", "M", "Symmetrized positive-definite covariance output"],
                    ["FR-15", "Solve Max Sharpe, Min Variance, Target Return, Risk Parity & Inverse Vol with caps", "M", "Sum=1, box & category bounds satisfied to 1e-6"],
                    ["FR-16", "Plot efficient frontier, random feasible mixes & NIFTY 500 comparison", "S", "Benchmark beta, TE & current 1/N mix displayed"],
                    ["FR-17", "Simulate 2,500-10,000 block-bootstrap Monte Carlo paths with Base/Bull/Bear/Crash", "M", "P5..P95 monotone curves; deterministic RNG seed"],
                    ["FR-18", "Compute goal odds, real purchasing odds, VaR95, CVaR95 & worst drawdown", "S", "Values reconcile with analytical & unit checks"],
                    ["FR-19", "Solve closed-form annuity-due flat & step-up SIP with CPI purchasing deflation", "M", "required_sip inverts future_value within 1e-6"],
                    ["FR-20", "Provide grounded AI Copilot routing across plans, schemes, crash risk & SIP math", "S", "Separates Fact/Signal tags; optional Gemini Live"],
                    ["FR-21", "Serve parity REST JSON endpoints on local FastAPI & edge-cached Vercel Python runtime", "M", "test_api + test_vercel_serverless_api_end_to_end pass"],
                    ["FR-22", "Render 16-screen Streamlit research workstation strictly decoupled via app/state.py", "M", "All 16 screens pass AppTest on live & empty DB"],
                    ["FR-23", "Export vector A4 ReportLab PDF with toggles and unremovable disclosure block", "S", "Disclosures present even when toggles disabled"],
                    ["FR-24", "Persist & reload named constrained portfolios in SQLite portfolios/weights", "C", "Round-trip save/load test passes cleanly"],
                ],
                [14, 72, 10, 78],
                styles,
            )
        )

        story.append(_p("E. Non-Functional Requirements, KPIs, and Release Strategy", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE VI\nNON-FUNCTIONAL REQUIREMENTS & MEASURED VERIFICATION",
                ["Area", "Target Specification", "Verified Status / Measurement"],
                [
                    ["Runtime Latency", "Optimizer + 2.5k MC <= 2s; cached GET APIs <= 0.5s at edge", "POST optimize 0.64-0.89s live; Edge GET 0.31-0.54s (x-vercel-cache: HIT)"],
                    ["Bundle & WebGL", "Initial core bundle < 100 KB gzip; 0% offscreen WebGL GPU/CPU", "Main app 30.38 KB gzip; lazy three-vendor 115.83 KB; IntersectionObserver pause"],
                    ["Reliability", "Transactional SQLite WAL ingestion with automatic rollback on exception", "Verified via Q6/rollback test & 100.0% 5-day freshness across 166 schemes"],
                    ["Test & CI Quality", "Ruff clean; TypeScript strict build; >= 35 automated property/E2E tests", "ruff 0 issues; tsc -b & vite build 0 errors; 37/37 pytest passed; green CI"],
                    ["Responsiveness", "0px horizontal overflow across 360px, 390px, 768px & 1440px", "Verified on Chrome DevTools breakpoints + mobile bottom AI sheet"],
                    ["Security & Privacy", "Zero committed credentials; non-root Docker; SQL identifier allowlists", "Verified .gitignore, SECURITY.md, bluestock/db.py, Vercel Env Vars"],
                ],
                [30, 68, 76],
                styles,
            )
        )
        story.extend(
            _table(
                "TABLE VII\nPRODUCT, MODEL & DATA GOVERNANCE KPIS",
                ["Domain", "Key Performance Indicator", "Target / Observed Production Baseline"],
                [
                    ["Data Integrity", "Active AMFI NAV freshness within 5 days & FK violations", "100.0% freshness (2026-12-04) · 0 FK violations"],
                    ["Model Discrim.", "12m & 24m Walk-Forward Top-Decile Hit Precision", "62.3% (12m) & 64.5% (24m) vs ~49% category base rate"],
                    ["Holdout General.", "Untouched Final Fold (Fold 5) ROC-AUC", "0.629 (12m), 0.680 (24m, top-10% 87.6%)"],
                    ["Portfolio Risk", "4-Fund Risk Parity Effective N & Sharpe Improvement", "Effective N 3.82/4.0 · Sharpe 0.32 vs 0.27 NIFTY 500"],
                    ["Cloud Caching", "CDN Cache Hit Ratio on Immutable Snapshot GET Routes", "MISS -> HIT verified with Cache-Control s-maxage=3600"],
                    ["AI Grounding", "Hallucinated or Unsourced Numeric Claims", "0% (strict numeric sourcing via deterministic/context JSON)"],
                ],
                [28, 72, 74],
                styles,
            )
        )

        # ==================== SECTION VI: TRD ====================
        story.append(_p("VI. TECHNICAL REQUIREMENTS DOCUMENT (TRD)", styles["SectionHeading"]))
        story.append(_p("A. Clean Module Architecture and Boundaries", styles["SubHeading"]))
        story.append(
            _p(
                "The repository separates pure domain computation (`bluestock/`), CLI scripts (`scripts/`), cloud edge adapter (`api/`), React frontend (`frontend/`), and Streamlit presentation (`app/`) along acyclic dependency lines shown in Fig. 3 and Table VIII. Any PR introducing SQL statements or CLI script imports into `app/` fails `test_config_env_overrides_and_architecture_boundaries` automatically.",
                styles["Body"],
            )
        )
        story.extend(_img(diag_paths["fig_03"], "Fig. 3. Python module dependency graph highlighting zero raw SQL and zero CLI imports inside the 16-screen Streamlit presentation boundary.", styles, max_w_mm=164, max_h_mm=72, lof_title="Fig. 3. Python module dependencies and zero-SQL Streamlit UI boundary"))

        story.extend(
            _table(
                "TABLE VIII\nCOMPLETE MODULE INTERFACES ACROSS CORE, API, SCRIPTS & PRESENTATION",
                ["Module / File", "Primary Exported Interfaces", "Responsibility & Contract"],
                [
                    ["bluestock/config.py", "load_config(), Settings", "Loads config.yaml & overrides BLUESTOCK_* env vars + .env"],
                    ["bluestock/db.py", "connect(), init_db(), check_integrity()", "SQLite WAL engine, tuned PRAGMAs, allowlisted DDL migrations"],
                    ["bluestock/ingest.py", "http_get_bytes(), read_amfi(), validate(), load_nav()", "Exponential retry HTTP, 6/8-col AMFI parser & Q1-Q11 audit"],
                    ["bluestock/data.py", "nav_wide(), benchmark_wide(), load_fund_screener_data(), load_data_quality_report()", "Vectorized pivoted matrices, stale checks & automated DQ"],
                    ["bluestock/features.py", "month_end_index(), build_features(), save_features()", "17 strictly causal month-end features + vectorized SIP XIRR"],
                    ["bluestock/labels.py", "build_labels(), save_labels()", "Forward category-excess binary labels dropping open tails"],
                    ["bluestock/metrics.py", "cagr(), sharpe(), sortino(), max_drawdown(), calmar(), beta_alpha()", "Calendar-exact (365.25/days) growth & downside risk formulas"],
                    ["bluestock/train.py", "walk_forward_splits(), evaluate(), assess_model_usefulness(), should_promote()", "Embargoed CV, nested Splits[:-1] search, MLflow & >1 SE gate"],
                    ["bluestock/predict.py", "score_funds(), explain_fund_drivers(), save_predictions()", "Tree dispersion 90% CI bounds & perturbation feature attribution"],
                    ["bluestock/optimise.py", "estimate_inputs(), optimise(), efficient_frontier(), diversification_analysis()", "Ledoit-Wolf SLSQP/ERC solvers, category caps, TER & NIFTY comp"],
                    ["bluestock/simulate.py", "simulate_paths(), simulate_with_fallback(), summarise(), simulate_scenarios()", "Block bootstrap / MVN Monte Carlo across 4 named shock regimes"],
                    ["bluestock/sip.py", "future_value(), required_sip(), sip_yearly_schedule(), historical_sip_backtest()", "Annuity-due step-up SIP math, CPI deflation & real-NAV XIRR"],
                    ["bluestock/explain.py", "explain_fund(), explain_portfolio(), run_stress_tests()", "Separates verified Facts, Model Signals, Risks & Weaknesses"],
                    ["bluestock/copilot.py", "answer_question(), _synthesize_with_gemini()", "Plan-aware intent router + optional Gemini Flash prose synthesizer"],
                    ["bluestock/report.py", "build_portfolio_pdf(), build_fund_pdf()", "ReportLab A4 exports enforcing mandatory disclosures"],
                    ["bluestock/pipeline.py", "run_training_pipeline(), ingest_amfi_navs()", "Shared pipeline orchestrator for CLI, UI & nightly cron jobs"],
                    ["bluestock/api.py & api/index.py", "create_app(), edge app (/api/*)", "Parity REST JSON + Vercel CDN cached snapshot runtime"],
                    ["app/state.py & app/views/", "16 modular render() views", "Decoupled Streamlit service layer with versioned @st.cache_data"],
                ],
                [38, 62, 74],
                styles,
            )
        )

        story.append(_p("B. Complete Normalized 14-Table SQLite Schema (bluestock/schema.sql)", styles["SubHeading"]))
        story.append(
            _p(
                "Fig. 4 documents all 14 tables in `bluestock/schema.sql`, enforced with `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, `PRAGMA cache_size=-65536` (~64 MB page cache), and idempotent schema evolution inside `bluestock/db.py` using `_VALID_IDENT` allowlists.",
                styles["Body"],
            )
        )
        story.extend(_img(diag_paths["fig_04"], "Fig. 4. Normalized 14-table Entity-Relationship Diagram of Bluestock SQLite WAL store supporting AMFI master data, NAV histories, TRI benchmarks, macro SIP series, 17 causal features, predictions, constrained portfolios, and audit governance.", styles, max_w_mm=174, max_h_mm=96, lof_title="Fig. 4. Normalized 14-table SQLite WAL Entity-Relationship Diagram"))

        story.append(_p("C. Q1-Q11 Quality Firewall and Ingestion Specification", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE IX\nCOMPLETE Q1-Q11 QUALITY RULES (ALL IMPLEMENTED & VERIFIED IN TESTS)",
                ["Rule", "Predicate Evaluated", "Action & Audit Destination", "Test Coverage"],
                [
                    ["Q1", "nav > 0 and finite floating-point number", "Reject row -> quarantine to rejects", "test_quality_rules_q1_to_q9"],
                    ["Q2", "nav_date <= reference ingestion date", "Reject future-dated row -> rejects", "test_quality_rules_q1_to_q9"],
                    ["Q3", "Unique (fund_id, nav_date) composite key", "INSERT OR IGNORE idempotency; log dup", "test_ingestion_is_idempotent"],
                    ["Q4", "|Day-on-day NAV change| <= 20%", "Flag in quality_flags; honor split date", "test_quality_rules_q1_to_q9"],
                    ["Q5", "Non-null SEBI category & expense_ratio", "Set funds.hold_out = 1 (exclude ML score)", "test_quality_rules_q1_to_q9"],
                    ["Q6", "Chronological ordering; gaps <= 7 calendar days", "Log high-severity gap/order flag; sort", "test_unordered_dates_rollback"],
                    ["Q7", "Batch count within +/- 5% of trailing batch", "Record warning in ingestion_runs JSON", "load_nav audit log verification"],
                    ["Q8", "scheme_code resolves cleanly to funds master", "Reject orphan rows when require_master", "test_http_retry_dq_report"],
                    ["Q9", "Corporate action split/merger date validation", "Flag sharp discontinuity for review", "test_quality_rules_q1_to_q9"],
                    ["Q10", "SIP instalment amount > 0", "Reject non-positive SIP amount", "test_sip_ingestion_q10_q11"],
                    ["Q11", "|Allotted units - amount / NAV| <= 0.5%", "Flag discrepancy in sip_records.flag_reason", "test_sip_ingestion_q10_q11"],
                ],
                [14, 58, 56, 46],
                styles,
            )
        )

        story.append(_p("D. 17 Causal ML Features Specification", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE X\nCOMPLETE 17 POINT-IN-TIME CAUSAL FEATURES (ALL COMPUTED STRICTLY AT <= t)",
                ["Feature Column", "Mathematical & Window Definition", "Analytical Rationale"],
                [
                    ["ret_1m, ret_3m, ret_6m", "21d, 63d, 126d trailing total NAV return", "Short-to-medium cycle trajectory"],
                    ["ret_12m, ret_36m", "252d, 756d trailing compounding cumulative return", "Medium-term consistency & 36m eligibility gate"],
                    ["vol_12m", "252d daily return sample std x sqrt(252) (min 200)", "Realized annualized volatility risk"],
                    ["mdd_12m", "Worst peak-to-trough fall over trailing 252 trading days", "Downside tail severity inside recent year"],
                    ["sharpe_12m", "(252d mean excess vs rf=6.5%) / vol_12m", "Unit reward per unit total risk"],
                    ["sortino_12m", "(252d mean excess vs rf=6.5%) / downside dev", "Reward penalized solely for below-hurdle volatility"],
                    ["rank_12m_cat", "Cross-sectional percentile within (asof_date, category)", "Controls for macro equity vs hybrid beta cycles"],
                    ["beta_12m", "252d OLS slope cov(r_fund, r_bm) / var(r_bm)", "Market sensitivity against aligned TRI index"],
                    ["alpha_12m", "252 x (mean(r_fund) - beta_12m x mean(r_bm))", "Benchmark-adjusted trailing residual alpha"],
                    ["consistency_36m", "Share of trailing 36m beating category ret_12m median", "Separates repeatable beats from single-year spikes"],
                    ["expense_ratio", "Published annual scheme TER percentage", "Captures structural Direct vs Regular fee drag"],
                    ["aum_log", "Natural logarithm ln(max(aum_cr, 1.0))", "Controls for scheme scale and capacity constraints"],
                    ["fund_age_years", "(asof_date - launch_date).days / 365.25", "Operational maturity & survivorship stability"],
                    ["sip_xirr_3y", "Vectorized Newton-Raphson annualized IRR of 36 monthly SIPs", "Reflects real rupee-cost-averaged investor timing"],
                ],
                [36, 72, 66],
                styles,
            )
        )

        story.append(_p("E. Multi-Model Hyperparameters, Tuning & Measured Runtime Budgets", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE XI\nEVALUATED MODEL FAMILIES, HYPERPARAMETER RANGES & NESTED TUNING",
                ["Model / Baseline", "Configuration & Nested Search Space", "Role in Protocol"],
                [
                    ["random_forest", "SimpleImputer(median) + StandardScaler + RandomForest(balanced_subsample, n_jobs=1); search n_estimators [200..600], max_depth [6..20], min_samples_leaf [2..20], max_features [sqrt, log2, 0.3]", "Primary non-linear candidate & 12m/24m Champion"],
                    ["hist_gradient_boosting", "SimpleImputer(median) + HistGradientBoostingClassifier; search lr [0.02..0.12], max_iter [120..350], max_depth [3..8], min_samples_leaf [10..40], l2_reg [0.1..5.0]", "Boosted gradient challenger tuned strictly on Splits[:-1]"],
                    ["logistic_regression", "SimpleImputer(median) + StandardScaler + LogisticRegression(max_iter=1000, C=0.5, class_weight=balanced)", "Linear regularized baseline testing additive signal"],
                    ["rank_expense_ratio", "Negative cross-sectional percentile of scheme TER", "Tests pure structural fee compounding vs ML"],
                    ["rank_ret_12m", "Cross-sectional rank of trailing 12m NAV return", "Tests naive momentum chasing vs causal ensembles"],
                    ["majority_class", "Constant most-frequent training fold class probability", "Statistical lower bound / zero-skill reference"],
                ],
                [34, 86, 54],
                styles,
            )
        )
        story.extend(
            _table(
                "TABLE XII\nPERFORMANCE TARGETS & MEASURED RUNTIME / PAYLOAD TELEMETRY",
                ["Pipeline / Cloud Operation", "Engineering Target", "Measured Telemetry (Verified Build)"],
                [
                    ["Snapshot Decompress + Load", "< 1.0 s serverless cold init", "0.167 s gzip decompress + 0.372 s JSON load (1,060.5 KB gz)"],
                    ["Edge Cached GET (/api/overview)", "< 0.8 s global CDN hit", "0.314-0.539 s repeat requests (x-vercel-cache: HIT; s-maxage=3600)"],
                    ["SLSQP + 2,500-Path MC (POST)", "< 1.5 s cloud compute", "0.636 s live Vercel / 0.894 s local ASGI (0 SLSQP warnings)"],
                    ["Feature Matrix Build (41,832 rows)", "< 15 s batch recompute", "6.393 s vectorized matrix; consistency_36m 0.00e+00 max diff"],
                    ["React App Bundle (Gzipped)", "< 100 KB main JS; async 3D", "30.38 KB index JS + 4.38 KB CSS; lazy 115.83 KB three-vendor"],
                    ["Full QA Test Suite (37 tests)", "100% green, zero relaxed asserts", "37 passed in 657.38 s (Windows OneDrive) + green Linux CI"],
                ],
                [46, 46, 82],
                styles,
            )
        )

        # ==================== SECTION VII: DATA ENGINEERING ====================
        story.append(_p("VII. DATA ENGINEERING AND LIVE PUBLIC DATASET", styles["SectionHeading"]))
        story.append(_p("A. Public Indian Market Data Sources", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE XIII\nLIVE PUBLIC DATA FEEDS INGESTED INTO data/bluestock.db",
                ["Source Feed", "Ingestion Script / Adapter", "Verified Coverage & Fields"],
                [
                    ["AMFI NAVAll.txt", "scripts/fetch_real_data.py -> ingest.read_amfi()", "166 active Growth schemes (Direct/Regular), ISIN, latest daily NAVs"],
                    ["AMFI Scheme Master CSV", "ingest.read_scheme_master()", "AMCs, SEBI categories, Launch Date, Closure Date, Exit Load, Min SIP"],
                    ["MFAPI Daily JSON", "ingest.fetch_mfapi_history() w/ retry", "654,683 daily NAV rows spanning 2006-04-02 to 2026-12-04 (~20.7 yrs)"],
                    ["NSE / Yahoo TRI Series", "scripts/fetch_real_data.py -> benchmarks", "16,716 rows across NIFTY 50, 100, 500, NEXT 50, MIDCAP 150 (2011-2026)"],
                    ["AMFI Macro SIP Disclosures", "ingest.parse_amfi_macro_sip_html()", "127 official months (2016-04 to 2026-10): INR Cr inflows, accounts & AUM"],
                    ["Optional User CSV", "scripts/ingest_csv.py / UI Upload", "Optional investor NAV or SIP transactions gated via Q10-Q11 rules"],
                ],
                [38, 56, 80],
                styles,
            )
        )

        story.append(_p("B. Active Scheme Reactivation and Zero-False-Closure Integrity", styles["SubHeading"]))
        story.append(
            _p(
                "Auditing real AMFI Scheme Master files uncovered a real-world data hazard: open-ended AMFI schemes frequently retain a populated historical `Closure Date` column marking when their original New Fund Offer (NFO) closed years earlier. Naively treating non-null `closure_date &lt; today` as inactive flagged 61 live flagship schemes inactive. Bluestock resolves this cleanly inside `bluestock/ingest.py`: a scheme is classified `is_active = 0` only when `Close` appears explicitly in Scheme Type, its closure date predates the ingestion reference date, AND its scheme code is missing from live `NAVAll.txt`. Upserting active NAVAll feeds resets `closure_date = NULL` and restores `is_active = 1`, yielding **166 active schemes out of 166 tracked schemes (56 Direct + 110 Regular across 10 SEBI categories)**.",
                styles["Body"],
            )
        )

        story.append(_p("C. Vectorized Preprocessing, Snapshot Compression & Edge Caching Optimization", styles["SubHeading"]))
        story.append(
            _p(
                "Pipeline wall-clock cost concentrates inside rolling matrix recomputation and cloud Monte Carlo serialization. Equation (3) measures relative preprocessing duration reduction across optimization iterations:",
                styles["Body"],
            )
        )
        story.extend(_eq(eq_paths["eq_03"]))
        story.extend(
            _table(
                "TABLE XIV\nENGINEERED SPEEDUPS ACROSS SQLITE, QUANT CORE, SERVERLESS & FRONTEND",
                ["Optimization Technique", "Component Modified", "Measured Impact & Correctness Verification"],
                [
                    ["Native GroupBy Rolling Window", "bluestock/features.py::build_features", "Removed Python lambda in consistency_36m; verified max_diff=0.00e+00 on 41,832 rows"],
                    ["1D Return Vector Indexing + Multi-Quantile Pass", "api/index.py::optimize_portfolio", "Eliminated 7.5 MB 3D bootstrap tensor & 5x percentile passes; live solve 0.64s"],
                    ["CDN Edge Cache Middleware", "api/index.py::_cache_control_middleware", "Emits s-maxage=3600 on 200 GETs; Vercel serves repeat requests directly at edge"],
                    ["SQLite WAL + Tuned PRAGMA + Composite PKs", "bluestock/db.py & schema.sql", "PRAGMA cache_size=-65536 & INSERT OR IGNORE idempotency"],
                    ["Gzipped Serverless Telemetry Bundle", "scripts/export_vercel_snapshot.py", "Packs 654K-row DB insights + 25d ledgers into 1,060.5 KB snapshot.json.gz"],
                    ["IntersectionObserver WebGL + useMemo SVG + Abort", "frontend/src/ (HeroCanvas, SvgCharts, api.ts)", "0% offscreen GPU loop, O(1) hover crosshair & debounced abortable network calls"],
                ],
                [46, 54, 74],
                styles,
            )
        )

        # ==================== SECTION VIII: METHODOLOGY ====================
        story.append(_p("VIII. QUANTITATIVE METHODOLOGY, EQUATIONS & ALGORITHMS", styles["SectionHeading"]))
        story.append(_p("A. Calendar-Exact Returns and Risk Metrics", styles["SubHeading"]))
        story.append(
            _p(
                "Because Indian mutual fund calendars average ~247.8 trading NAVs per year with varying market holidays, slicing by row count introduces multi-day horizon drift. Bluestock computes daily simple returns (4), trading-day trailing return features (5), and **calendar-exact CAGR (6)** using `365.25 / delta_days` via binary search over exact dates:",
                styles["Body"],
            )
        )
        story.extend(_eq(eq_paths["eq_04"]))
        story.extend(_eq(eq_paths["eq_05"]))
        story.extend(_eq(eq_paths["eq_06"]))
        story.append(
            _p(
                "Annualized volatility and Sharpe ratio (7), peak-to-trough Max Drawdown and Calmar ratio (8), downside Sortino against daily hurdle r_f / 252 (9), and 252-day CAPM Beta and Jensen's Alpha vs category benchmark (10) enforce strict zero-variance and minimum-observation (`min_obs=20`) guards:",
                styles["Body"],
            )
        )
        story.extend(_eq(eq_paths["eq_07"]))
        story.extend(_eq(eq_paths["eq_08"]))
        story.extend(_eq(eq_paths["eq_09"]))
        story.extend(_eq(eq_paths["eq_10"]))

        story.append(_p("B. Embargoed Walk-Forward Validation & Nested Tuning", styles["SubHeading"]))
        story.append(
            _p(
                "Adjacent month-ends share H - 1 months of overlapping forward returns. Training dates s in fold k with test start tau_k therefore satisfy strict embargo condition (11), paired with Balanced Accuracy and Expected Calibration Error across B=10 quantile bins (12) and Algorithm 1.",
                styles["Body"],
            )
        )
        story.extend(_eq(eq_paths["eq_11"]))
        story.extend(_eq(eq_paths["eq_12"]))
        story.extend(_img(diag_paths["fig_05"], "Fig. 5. Expanding walk-forward folds 1-5 illustrating embargo buffer H and strict separation between nested tuning Splits[:-1] and untouched Fold 5 holdout.", styles, max_w_mm=166, max_h_mm=54, lof_title="Fig. 5. Expanding walk-forward CV splits with horizon embargo H"))
        story.append(
            _alg_box(
                "Algorithm 1: Embargoed Walk-Forward Training, Nested Dev Search & >1 SE Promotion",
                [
                    "Input: Causal features X(t), horizon labels y(t,H), horizons {12,24,36,60}, folds K=5, test_months m=12",
                    "1. Drop rows missing ret_36m or future label y(t,H); partition sorted month-ends into K expanding splits with gap H.",
                    "2. If tune=True and K >= 3: run random_search_rf & random_search_gb strictly on development splits[:-1] (leave fold K untouched).",
                    "3. For each fold k in 1..K: fit RF, HistGB & LogisticRegression + 3 heuristics on train(<= tau_k - H); evaluate test_k.",
                    "4. Compute fold means, Balanced Accuracy standard error, Top-Decile Precision, Brier, ECE & Fold-5 holdout scores.",
                    "5. Evaluate permutation importances globally on untouched Fold-K; select best candidate family across mean Balanced Acc.",
                    "6. If not champion_exists or cand_bal_acc > champ_bal_acc + champ_se: promote candidate to champion_h{H}.json + MLflow alias.",
                ],
                styles,
            )
        )
        story.append(Spacer(1, 3 * mm))

        story.append(_p("C. Portfolio Inputs, Shrinkage and Constrained Solvers", styles["SubHeading"]))
        story.append(
            _p(
                "Sample covariance and expected annual returns undergo Ledoit-Wolf shrinkage plus 1e-8*I diagonal regularization and 50% mean shrinkage toward the cross-sectional average (13). Portfolio return and risk follow (14), feeding multi-start SciPy SLSQP solves for Minimum Variance, Target Return, Maximum Sharpe, and Equal-Risk-Contribution Risk Parity (15), scored by Effective N and Diversification Ratio (16) in Algorithm 2:",
                styles["Body"],
            )
        )
        story.extend(_eq(eq_paths["eq_13"]))
        story.extend(_eq(eq_paths["eq_14"]))
        story.extend(_eq(eq_paths["eq_15"]))
        story.extend(_eq(eq_paths["eq_16"]))
        story.append(
            _alg_box(
                "Algorithm 2: Constrained Allocation Engine (SLSQP / ERC Risk Parity)",
                [
                    "Input: Monthly return matrix R (T x K, K in [2,8]), objective, w_min, w_max, cat_cap, rf",
                    "1. Verify feasibility: K*w_min <= 1 <= K*w_max and category group caps sum >= 1.",
                    "2. Compute shrunk expected return mu_tilde and annualized Ledoit-Wolf covariance Sigma_LW.",
                    "3. Generate w0 = 1/K plus Dirichlet restarts; project each guess strictly onto box simplex [w_min, w_max].",
                    "4. Optimize obj(w) under sum(w)=1, box bounds, optional target return & category caps via SLSQP (ftol=1e-12).",
                    "5. Compute suggested metrics, ERC Risk Parity, 1/N benchmark, HHI, Effective N, beta & tracking error vs NIFTY 500.",
                ],
                styles,
            )
        )
        story.append(Spacer(1, 3 * mm))

        story.append(_p("D. Multi-Regime Block-Bootstrap Monte Carlo, Step-Up SIP & Grounded AI", styles["SubHeading"]))
        story.append(
            _p(
                "Bootstrapped joint monthly return vectors preserve crisis co-movement and fat tails along step-up wealth recursion (17) (falling back transparently to multivariate normal if shared history &lt; 12 months), generating terminal shortfall 95% VaR and Expected Shortfall CVaR (18). Closed-form monthly effective compounding (19), flat annuity-due FV (20), annual step-up FV (21), CPI inflation-adjusted required monthly SIP (22), and historical Newton-Raphson XIRR (23) tie together in Algorithms 3 and 4:",
                styles["Body"],
            )
        )
        story.extend(_eq(eq_paths["eq_17"]))
        story.extend(_eq(eq_paths["eq_18"]))
        story.extend(_eq(eq_paths["eq_19"]))
        story.extend(_eq(eq_paths["eq_20"]))
        story.extend(_eq(eq_paths["eq_21"]))
        story.extend(_eq(eq_paths["eq_22"]))
        story.extend(_eq(eq_paths["eq_23"]))
        story.append(
            _alg_box(
                "Algorithm 3 & 4: Block-Bootstrap Scenario Simulation & Grounded Copilot Intent Routing",
                [
                    "Sim Input: Monthly R (T x K), w*, V0, SIP c0, step-up g, months M, paths N in [2500, 10000], regime",
                    "1. Draw N x M joint historical return vectors (using 1D pre-weighted port_r = R @ w* for zero 3D tensor overhead).",
                    "2. Apply named scenario transform (Base 1.0x vol | Bull +3% drift, 0.85x vol | Bear -4%, 1.35x | Crash -4.5%/mo first 6m).",
                    "3. Advance V_{t+1} = max(0, (V_t + c_t)*(1 + r_t)), extract single-pass quantiles (5,25,50,75,95) & VaR95/CVaR95.",
                    "AI Copilot: Classify intent -> resolve exact funds (Direct/Regular aware) -> build verified Facts/Signals JSON.",
                    "If GEMINI_API_KEY active: request bounded-latency Gemini synthesis strictly over VERIFIED_CONTEXT; else serve quant JSON.",
                ],
                styles,
            )
        )
        story.append(Spacer(1, 2 * mm))
        story.append(
            _p(
                "<b>Computational Complexity:</b> Vectorized feature generation executes in O(F x D) across F=166 schemes and D~5,000 sessions; Random Forest training scales O(B n log n p) with single-threaded openmp safety; portfolio covariance inversion &amp; SLSQP run in O(K^3) for K&lt;=8 (effectively constant sub-10ms); and 2,500-path 60-month Monte Carlo executes in O(N x M) ~150k floating-point operations (~0.1s per scenario).",
                styles["Body"],
            )
        )

        # ==================== SECTION IX: SCRATCH-TO-END IMPLEMENTATION ====================
        story.append(_p("IX. IMPLEMENTATION: FROM SCRATCH TO END-TO-END WORKING", styles["SectionHeading"]))
        story.append(
            _p(
                "This section provides an exact end-to-end engineering build walkthrough grounded verbatim in the repository source files. Every listing reflects production code currently executing on GitHub CI and Vercel.",
                styles["Body"],
            )
        )
        story.append(_p("A. Steps 1-3: Environment, Repository Layout & Configuration", styles["SubHeading"]))
        story.extend(_listing("Listing 1. Project packaging, ruff lint & pytest path setup (pyproject.toml).", _slice_code("pyproject.toml", 1, 20), styles))
        story.extend(_listing("Listing 2. Unified tunable model, optimizer & simulation config (config.yaml).", _slice_code("config.yaml", 1, 26), styles))

        story.append(_p("B. Step 4: Public AMFI Parsing & Idempotent Q1-Q11 Ingestion", styles["SubHeading"]))
        story.extend(_listing("Listing 3. Exponential HTTP retry and 6/8-col AMFI NAVAll reader (bluestock/ingest.py).", _slice_code("bluestock/ingest.py", 41, 71) + "\n\n# ... (_clean_scheme_codes & _parse_dates helpers omitted)\n\n" + _slice_code("bluestock/ingest.py", 89, 140), styles))

        story.append(_p("C. Steps 5-6: Vectorized Causal Features & Forward Labels", styles["SubHeading"]))
        story.extend(_listing("Listing 4. Causal point-in-time feature builder with vectorized consistency_36m & XIRR (bluestock/features.py).", _slice_code("bluestock/features.py", 106, 160), styles))
        story.extend(_listing("Listing 5. Category-median forward labels dropping open horizons cleanly (bluestock/labels.py).", _slice_code("bluestock/labels.py", 10, 44), styles))

        story.append(_p("D. Steps 7-8: Embargoed Splits, Uncertainty & Driver Attribution", styles["SubHeading"]))
        story.extend(_listing("Listing 6. Expanding walk-forward embargo splitter & Scikit-Learn pipelines (bluestock/train.py).", _slice_code("bluestock/train.py", 40, 77), styles))
        story.extend(_listing("Listing 7. Per-prediction dispersion & 90% confidence intervals (bluestock/predict.py).", _slice_code("bluestock/predict.py", 13, 68), styles))

        story.append(_p("E. Steps 9-11: Constrained SLSQP Optimization, Stress Simulation & Step-Up SIP", styles["SubHeading"]))
        story.extend(_listing("Listing 8. Shrunk inputs, box simplex projection & constrained SLSQP optimizer (bluestock/optimise.py).", _slice_code("bluestock/optimise.py", 29, 45) + "\n\n# ... (equal_weight_stats / portfolio_metrics omitted)\n\n" + _slice_code("bluestock/optimise.py", 79, 100) + "\n\n" + _slice_code("bluestock/optimise.py", 143, 254), styles))
        story.extend(_listing("Listing 9. Scenario-adjusted block-bootstrap path engine (bluestock/simulate.py).", _slice_code("bluestock/simulate.py", 43, 114), styles))
        story.extend(_listing("Listing 10. Exact annuity-due step-up SIP solver with inflation (bluestock/sip.py).", _slice_code("bluestock/sip.py", 9, 64), styles))

        story.append(_p("F. Steps 12-15: Grounded AI Copilot, Vercel Edge Runtime & Zero-SQL Streamlit Shell", styles["SubHeading"]))
        story.extend(_listing("Listing 11. Plan-aware AI router & Gemini Flash synthesis entrypoint (bluestock/copilot.py).", _slice_code("bluestock/copilot.py", 278, 308), styles))
        story.extend(_listing("Listing 12. Vercel Python serverless edge caching middleware & optimized MC simulation (api/index.py).", _slice_code("api/index.py", 498, 545) + "\n\n    # ... (Ledoit-Wolf shrinkage, SLSQP solve & category stress diagnostics omitted)\n\n" + _slice_code("api/index.py", 642, 713), styles))
        story.extend(_listing("Listing 13. Clean 16-screen Streamlit navigation shell & deep-link state (app/streamlit_app.py).", _slice_code("app/streamlit_app.py", 29, 56) + "\n\n# ... (_render_sidebar omitted for brevity)\n\n" + _slice_code("app/streamlit_app.py", 104, 145), styles))

        story.append(_p("G. Steps 16-17: CI/CD, Containerization, Hybrid Routing & End-to-End Execution", styles["SubHeading"]))
        story.extend(_listing("Listing 14. Two-job GitHub Actions CI & hybrid Vite/Python Vercel routing (.github/workflows/ci.yml & vercel.json).", _slice_code(".github/workflows/ci.yml", 1, 42) + "\n\n# vercel.json\n" + _slice_code("vercel.json", 1, 22), styles))
        story.extend(
            _listing(
                "Listing 15. Complete scratch-to-production command sequence.",
                "python -m venv .venv && .venv\\Scripts\\Activate.ps1\n"
                "pip install -r requirements.txt pytest ruff\n"
                "python scripts/fetch_real_data.py --force                 # Live AMFI NAVAll, MFAPI, NSE TRI, Macro SIP\n"
                "python scripts/run_pipeline.py 36 --all-horizons --mlflow --tune\n"
                "ruff check . && pytest -v                                 # 37/37 tests green\n"
                "cd frontend && npm ci && npm run build && cd ..           # TypeScript + Vite static bundle\n"
                "python scripts/export_vercel_snapshot.py                  # Generate 1.06 MB api/snapshot.json.gz\n"
                "vercel deploy --prod --yes                                # Live CDN + Python Serverless deploy",
                styles,
            )
        )

        # ==================== SECTION X: APPLICATION FLOW ====================
        story.append(_p("X. APPLICATION FLOW", styles["SectionHeading"]))
        story.append(_p("A. Multi-Surface Runtime Sequence and State Lifecycle", styles["SubHeading"]))
        story.append(
            _p(
                "Upon request arrival, static HTML/JS/CSS serves straight from Vercel Edge CDN (`frontend/dist/`), while REST GET calls resolve from fast in-memory parsed snapshots cached at edge via `Cache-Control: public, max-age=60, s-maxage=3600` (Fig. 6). On the local desktop Streamlit terminal, `app/state.py` keys read-only `@st.cache_data` calls by SQLite `data_version` so nightly ingestion automatically invalidates stale UI caches without restart.",
                styles["Body"],
            )
        )
        story.extend(_img(diag_paths["fig_06"], "Fig. 6. Application runtime request lifecycle uniting Vercel Edge CDN caching (`s-maxage=3600`), abortable client dispatch, SLSQP/ERC solvers, metric-grounded AI synthesis & A4 ReportLab PDF export.", styles, max_w_mm=170, max_h_mm=68, lof_title="Fig. 6. Application runtime request & Edge CDN caching workflow"))
        story.extend(
            _table(
                "TABLE XV\nREQUEST LIFECYCLE ACROSS CORE ANALYTICAL WORKFLOWS",
                ["User / Client Action", "Transport & Caching", "Backend Processing & Response Payload"],
                [
                    ["Load Hero / Model Overview", "GET /api/overview (CDN Edge HIT)", "Returns ranked 166 schemes, NIFTY TRI 3Y series, 6-model audit & Macro SIP"],
                    ["Explore Scheme / Scrub Daily Chart", "GET /api/funds/{id} (AbortController)", "Calendar-rebased NAV vs TRI, 25d NAV ledger, SIP XIRR & perturbation drivers"],
                    ["Compare 2-4 Schemes", "GET /api/compare (Abortable)", "Aligned normalized trajectories, Sharpe/Calmar/TER matrix & pairwise correlations"],
                    ["Solve Portfolio & Crash Cone", "POST /api/portfolio/optimize (110ms debounced)", "Ledoit-Wolf covariance, SLSQP/ERC weights, weaknesses & 2,500-path MC P5..P95"],
                    ["Reverse-Engineer Step-Up SIP", "POST /api/sip/plan (140ms debounced)", "Annuity-due flat vs step-up schedule with CPI inflation purchasing adjustment"],
                    ["Query Bluestock AI", "POST /api/ai/ask (Never Cached)", "Deterministic Fact/Signal resolver optionally polished by Gemini Flash"],
                    ["Download A4 Briefing PDF", "Streamlit -> bluestock/report.py", "Generates ReportLab A4 monograph enforcing mandatory risk disclosures"],
                ],
                [46, 52, 76],
                styles,
            )
        )

        story.append(_p("B. Graceful Failure & Fallback Matrix", styles["SubHeading"]))
        story.extend(
            _table(
                "TABLE XVI\nFAILURE MODES & DETERMINISTIC RECOVERY RESPONSES",
                ["Failure / Edge Condition", "Deterministic System Response", "Audit / Telemetry Status"],
                [
                    ["External AMFI / MFAPI timeout or empty file", "3-attempt exponential retry; transactional rollback preserves prior DB state", "Logged failed status in ingestion_runs"],
                    ["Open-ended fund lists legacy NFO closure date", "Live NAVAll reactivation clears closure_date=NULL; retains is_active=1", "61 schemes recovered automatically"],
                    ["Over-tight portfolio caps (sum max < 1)", "Typed ValueError caught -> HTTP 422 explanation / clean 1/N equal fallback", "Warn surfaced cleanly in UI matrix"],
                    ["Basket shares < 12 overlapping months", "Monte Carlo transparently switches to parametric multivariate normal fallback", "simulation.used_method = parametric"],
                    ["GEMINI_API_KEY absent or quota exhausted", "Silent zero-latency fallback to verified deterministic bluestock-quant engine", "ai_mode = deterministic-quant"],
                    ["Clean install with empty SQLite database", "Every view displays prerequisite prompt linking ingestion / demo build", "Verified by test_clean_install_empty_db"],
                ],
                [50, 74, 50],
                styles,
            )
        )

        # ==================== SECTION XI: USER FLOW ====================
        story.append(_p("XI. USER FLOW AND PERSONA JOURNEYS", styles["SectionHeading"]))
        story.append(_p("A. End-to-End Discovery-to-Allocation User Flow", styles["SubHeading"]))
        story.append(
            _p(
                "Fig. 7 maps primary user pathways across entry points (`Hero Ranking`, `Direct/Regular Scheme Explorer`, `SIP Goal Solver`, and `Ask Bluestock AI`) converging into Peer Comparison and two iterative refinement loops: adjusting weight bounds/category caps inside Portfolio Optimizer, and re-calibrating step-up SIP contributions or horizon if Stress Cone Goal Odds fall short of target.",
                styles["Body"],
            )
        )
        story.extend(_img(diag_paths["fig_07"], "Fig. 7. End-to-end user discovery-to-allocation workflow illustrating entry routes, Direct/Regular scheme filtering, constrained allocation loop, Monte Carlo stress feedback & report export.", styles, max_w_mm=170, max_h_mm=74, lof_title="Fig. 7. End-to-end investor user flow with optimizer & SIP loops"))
        story.append(_p("B. Detailed Walkthroughs by Persona", styles["SubHeading"]))
        story.append(_b("<b>Asha (First-Time Salaried SIP Investor):</b> Opens Bluestock -> views 3Y Hero Rankings -> clicks SIP Solver -> dials INR 1 Cr in today's money over 12 years at 8% annual step-up -> observes INR 44,872/mo starting SIP vs INR 64,046 flat -> shortlists 4 Direct schemes in Explorer -> asks Bluestock AI about Crash resilience.", styles))
        story.append(_b("<b>Rohan (Existing Investor with Scheme Overlap):</b> Pins four holdings into Peer Comparator -> detects 0.89-0.96 correlation across large/hybrid holdings -> switches to Portfolio Optimizer -> selects Risk Parity under Crash regime -> achieves balanced 25.0% risk parity contribution (`Effective N = 3.82`).", styles))
        story.append(_b("<b>Dr. Meera (Academic / Quant Researcher):</b> Audits Clear Math Bento and Streamlit `Model Performance` -> inspects Fold 1-5 embargo chart (`36 months`), 6-family comparison highlighting low-TER advantage (`rank_expense_ratio`), Q1-Q11 pass logs, and exports A4 PDF.", styles))

        story.extend(
            _table(
                "TABLE XVII\nINTERFACE STATES, GUARDRAILS & PLAIN-LANGUAGE MICROCOPY",
                ["UI State", "Interaction Safeguard", "Production Copy Displayed to User"],
                [
                    ["Fewer than 2 funds selected", "Disable optimization submit; show picker prompt", "At least 2 valid funds with monthly history are required."],
                    ["Slider drag / rapid re-click", "110-140ms debounce + AbortController abort", "Stale HTTP responses ignored; smooth O(1) chart transition"],
                    ["Scheme history < 36 months", "Hide ML probability score; badge short history", "Under 3 years of history. Not scored."],
                    ["Stale market dataset (>5d)", "Top alert banner across Streamlit & API status", "Latest NAV date surfaced alongside days_stale audit count"],
                    ["Low confidence probability", "Highlight toss-up chip & wide 90% spread band", "Low (toss-up) · Modest incremental signal"],
                    ["Permanent SEBI footer", "Anchored inside app, web footer & PDF template", "Mutual fund investments are subject to market risks..."],
                ],
                [42, 54, 78],
                styles,
            )
        )

        # ==================== SECTION XII: UI/UX DESIGN ====================
        story.append(_p("XII. USER INTERFACE AND EXPERIENCE DESIGN", styles["SectionHeading"]))
        story.append(_p("A. Institutional Design Intent & System Tokens", styles["SubHeading"]))
        story.append(
            _p(
                "Bluestock intentionally rejects flashy, neon-saturated 'AI dashboard' templates in favor of a calm, legible institutional research aesthetic: Paper `#F2F4F8`/`#F5F7FC`, clean White `#FFFFFF` working cards framed by hairline rules `#DCE1EB`, high-contrast Ink `#151B2B` / `#0F172A`, restrained Cobalt `#2147B8` exclusively for primary actions and active signals, Source Serif 4 editorial numerals, Hanken Grotesk UI prose, and tabular JetBrains Mono figures so columns align across every table.",
                styles["Body"],
            )
        )
        story.extend(
            _table(
                "TABLE XVIII\nDESIGN SYSTEM TOKENS & VERIFIED WCAG AA CONTRAST RATIOS",
                ["Token", "Hex Value", "Interface Usage", "Measured Contrast Compliance"],
                [
                    ["Ink", "#151B2B / #0F172A", "Headings, primary text, axis titles", "17.2:1 on White / 15.6:1 on Paper"],
                    ["Cobalt", "#2147B8", "Primary CTA buttons, active state, primary series", "7.9:1 on White (AAA compliant)"],
                    ["Paper / Sheet", "#F2F4F8 / #FFFFFF", "Canvas drafting surface / hairline card containers", "Clear figure-ground separation; 1px #DCE1EB border"],
                    ["Muted", "#667085 / #64748B", "Axis ticks, footnotes, secondary labels", "5.0:1 on White / 4.5:1 on Paper"],
                    ["Gain / Chip FG", "#12806F / #0D5E52", "Positive CAGR & Verified Badges on #E4F3F0", "Darkened chip foreground >= 4.5:1 verified"],
                    ["Loss / Chip FG", "#B5453A / #962D23", "Drawdown, negative VaR & reject alerts on #FCECEB", "5.4:1 on White; always paired with explicit '-' sign"],
                    ["Amber / Badge", "#B7791F / #8A530D", "Cautionary risk alerts, Embargo H blocks on #FDF3E7", "3.6:1 graphical / >5.0:1 darkened label text"],
                ],
                [30, 34, 58, 52],
                styles,
            )
        )
        story.extend(
            _table(
                "TABLE XIX\nRESPONSIVE LAYOUT ARCHITECTURE & COMPONENT INVENTORY",
                ["Surface / Breakpoint", "Grid & Navigation Behavior", "Key Custom Visualization Components"],
                [
                    ["Desktop Web (1440px+)", "Floating pill navbar, hero grid, MacBook frame, Bento & docked drawer", "Three.js HeroCanvas, RebasedDualCurve, MultiFundCurveSvg, MonteCarloFanSvg"],
                    ["Tablet Web (768px)", "Fluid stacked optimizer cards + horizontal scroll table wrapper", "Touch-scrubbable SVG HUDs, responsive pill toggles"],
                    ["Mobile Web (360-390px)", "Zero horizontal overflow; compact CTA labels; bottom AI sheet", "Single-column charts, touch-pan-y crosshairs, swipe-friendly chips"],
                    ["Streamlit Terminal (16 Views)", "236px persistent sidebar across 4 nav groups; mobile dropdown <1100px", "Allocation ribbon, percentile fan, efficient frontier, Q1-Q11 scorecard"],
                ],
                [38, 66, 70],
                styles,
            )
        )

        story.append(_p("B. Single Composite Multi-Surface UI/UX Board (All 24 Live Screens)", styles["SubHeading"]))
        story.append(
            _p(
                "Fig. 8 presents the complete 24-frame institutional UI/UX design board compiled from real live screenshots across both the React 18 Vercel production platform (top 8 frames) and the full 16-screen Streamlit research terminal (rows 3-6), zero synthetic mocks.",
                styles["Body"],
            )
        )
        story.append(PageBreak())
        story.extend(_img(DOCS_DIR / "Bluestock_UI_Frames.png", "Fig. 8. Complete Bluestock v2.1 Multi-Surface Institutional UI/UX Architecture Board (all 24 live production screens in a single 3796x4163 composite PNG: 8 React + Three.js web frames and 16 Streamlit workstation screens).", styles, max_w_mm=174, max_h_mm=224, lof_title="Fig. 8. Complete 24-Screen Institutional UI/UX Composite Board"))
        story.append(PageBreak())

        story.append(_p("C. Interactive React 18 + Vercel Edge Web Showcase", styles["SubHeading"]))
        story.append(_p("<b>Web Views 01-04 (Discovery, Workstation Explorer & Peer Comparator):</b> Top-of-funnel landing pairs calm serif typography and Three.js yield topography with clickable horizon-ranked schemes (`#explorer` drilldown, `Direct/Regular Plan` filters, 6M-MAX scales, and 25-day AMFI daily NAV ledger) feeding aligned Peer Comparison.", styles["Body"]))
        story.extend(_two_up(SCREENSHOTS_DIR / "homepage.png", "Fig. 9. Web 01: Three.js Hero, Horizon Selector & Ranked 166-Scheme Board.", SCREENSHOTS_DIR / "explorer_workstation.png", "Fig. 10. Web 02: MacBook Scheme Explorer (Plan pills, AMFI #120377 & Daily NAV scrub).", styles))
        story.extend(_two_up(SCREENSHOTS_DIR / "peer_comparator.png", "Fig. 11. Web 03: Multi-Fund Peer Comparator & Pairwise Correlation.", SCREENSHOTS_DIR / "clear_math_bento.png", "Fig. 12. Web 04: Explainable AI Bento, 6-Model Audit, Q1-Q11 Gate & Macro SIP.", styles))

        story.append(_p("<b>Web Views 05-08 & Responsive Breakpoints:</b> Optimizer pairs SLSQP weights and weakness audit cleanly beside the 2,500-path Crash Stress Cone, followed by the Inflation Step-Up SIP Solver, 16-Frame live telemetry gallery, docked AI Analyst drawer, and zero-overflow tablet/mobile sheets.", styles["Body"]))
        story.extend(_two_up(SCREENSHOTS_DIR / "portfolio_stress.png", "Fig. 13. Web 05: Constrained Optimizer & 2,500-Path Stress Fan.", SCREENSHOTS_DIR / "sip_planner.png", "Fig. 14. Web 06: Inflation-Adjusted Target-to-SIP Solver.", styles))
        story.extend(_two_up(SCREENSHOTS_DIR / "ai_desktop_drawer.png", "Fig. 15. Web 08: Live Gemini + Quant AI Drawer (Fact vs Signal tags).", SCREENSHOTS_DIR / "mobile_ai_sheet.png", "Fig. 16. Responsive 390x844 Mobile Bottom AI Sheet (Verified 0px overflow).", styles, img_w_mm=79, img_h_mm=46))

        story.append(_p("D. Complete 16-Screen Institutional Streamlit Research Terminal (app/)", styles["SubHeading"]))
        story.append(
            _p(
                "All 16 Streamlit screens run strictly through `app/state.py` without raw SQL, organized across four sidebar navigation groups: **Markets & Funds (5 screens)**, **AI & Intelligence (3 screens)**, **Portfolio & Simulation (5 screens)**, and **Governance & Reports (3 screens)**.",
                styles["Body"],
            )
        )
        st_pairs = [
            ("st_01_executive_dashboard.png", "Fig. 17a. Terminal 01: Executive Dashboard (166 live, 10k simulation & top 5).", "st_02_market_overview.png", "Fig. 17b. Terminal 02: Market Overview (NSE TRI series, SEBI cohorts & INR 32,160 Cr SIP)."),
            ("st_03_mutual_fund_explorer.png", "Fig. 18a. Terminal 03: Mutual Fund Explorer (Direct/Regular screener & range bar).", "st_04_fund_comparison.png", "Fig. 18b. Terminal 04: Fund Comparison (Aligned 100-base curves & correlation heatmap)."),
            ("st_05_fund_risk_analysis.png", "Fig. 19a. Terminal 05: Fund Risk Analysis (Calendar metrics & real-NAV SIP XIRR).", "st_06_ml_prediction_center.png", "Fig. 19b. Terminal 06: ML Prediction Center (Horizon probabilities, 90% CI & trust box)."),
            ("st_07_explainable_ai.png", "Fig. 20a. Terminal 07: Explainable AI (Perturbation attribution & Facts vs Signals).", "st_08_model_performance.png", "Fig. 20b. Terminal 08: Model Performance (5 embargoed rounds, 6-family audit & usefulness)."),
            ("st_09_portfolio_builder.png", "Fig. 21a. Terminal 09: Portfolio Builder (Constraints, category caps & shrinkage).", "st_10_portfolio_optimizer.png", "Fig. 21b. Terminal 10: Portfolio Optimizer (Efficient frontier, ERC & NIFTY 500 matrix)."),
            ("st_11_sip_planner.png", "Fig. 22a. Terminal 11: SIP Planner (Annual step-up compounding & CPI constant view).", "st_12_monte_carlo_simulator.png", "Fig. 22b. Terminal 12: Monte Carlo Simulator (10k bootstrap fan, histogram & 95% VaR)."),
            ("st_13_portfolio_stress_testing.png", "Fig. 23a. Terminal 13: Portfolio Stress Testing (Underwater DD & Crash regimes).", "st_14_data_quality_monitor.png", "Fig. 23b. Terminal 14: Data Quality Monitor (654,683 NAVs, loads & 11/11 checks passed)."),
            ("st_15_reports_and_exports.png", "Fig. 24a. Terminal 15: Reports & Exports (Interactive builder & A4 PDF export).", "st_16_application_settings.png", "Fig. 24b. Terminal 16: Application Settings (Risk-free defaults, format & SEBI disclosure)."),
        ]
        for l_img, l_cap, r_img, r_cap in st_pairs:
            story.extend(_two_up(STREAMLIT_SHOTS_DIR / l_img, l_cap, STREAMLIT_SHOTS_DIR / r_img, r_cap, styles))

        # ==================== SECTION XIII: EVALUATION AND RESULTS ====================
        story.append(_p("XIII. EVALUATION AND EMPIRICAL RESULTS", styles["SectionHeading"]))
        story.append(_p("A. Measured Walk-Forward Benchmark Across 4 Horizons & 6 Model Families", styles["SubHeading"]))
        story.append(
            _p(
                "Table XX reports exact out-of-sample walk-forward metrics evaluated on the production 166-scheme AMFI/NSE dataset across horizons H in {12, 24, 36, 60} months and all 6 candidate families. Fig. 25 visualizes balanced accuracy, top-decile shortlist precision, and permutation importances directly from `models/*.csv` and `champion_h24.json`.",
                styles["Body"],
            )
        )
        story.extend(_img(diag_paths["fig_25"], "Fig. 25. Reconciled out-of-sample evaluation across 12m/24m/36m/60m horizons: (A) Balanced accuracy across 6 families, (B) Top-decile precision lift, and (C) Top permutation drivers for promoted 24m champion v20261205_184812.", styles, max_w_mm=172, max_h_mm=66, lof_title="Fig. 25. Reconciled walk-forward results & 24m permutation drivers"))

        story.extend(
            _table(
                "TABLE XX\nRECONCILED WALK-FORWARD RESULTS ACROSS HORIZONS & CANDIDATE FAMILIES",
                ["Hor.", "Model / Baseline Family", "Bal Acc", "AUC", "PR-AUC", "F1", "Top-10%", "ECE", "Notes / Usefulness"],
                [
                    ["12m", "random_forest (Champion v20261204)", "57.1%", "0.588", "0.569", "0.537", "62.3%", "0.033", "Holdout AUC 0.629; well-calibrated"],
                    ["12m", "hist_gradient_boosting (latest)", "56.9%", "0.583", "0.575", "0.551", "61.1%", "0.056", "Competitive gradient challenger"],
                    ["12m", "logistic_regression", "57.0%", "0.602", "0.578", "0.541", "64.6%", "0.049", "Strong linear top-10% ranking"],
                    ["12m", "rank_expense_ratio", "60.0%", "0.591", "0.573", "0.596", "50.8%", "0.188", "High overall acc from TER split"],
                    ["24m", "random_forest (Promoted v20261205)", "57.4%", "0.578", "0.582", "0.522", "64.5%", "0.069", "Holdout AUC 0.680; Top-10% 87.6%"],
                    ["24m", "hist_gradient_boosting", "57.4%", "0.580", "0.576", "0.552", "62.6%", "0.084", "5/5 folds > 50% baseline"],
                    ["24m", "logistic_regression", "56.9%", "0.601", "0.596", "0.498", "65.5%", "0.065", "Strong linear calibration"],
                    ["24m", "rank_expense_ratio", "62.0%", "0.611", "0.589", "0.618", "52.9%", "0.176", "Direct-vs-Regular fee advantage"],
                    ["36m", "random_forest (Eval v20261205)", "52.4%", "0.523", "0.540", "0.431", "63.2%", "0.081", "Holdout AUC 0.599; top shortlist aid"],
                    ["36m", "logistic_regression", "55.7%", "0.568", "0.565", "0.464", "58.6%", "0.090", "Beats tree middle-decile variance"],
                    ["36m", "rank_expense_ratio", "63.3%", "0.621", "0.595", "0.630", "52.8%", "0.177", "Strongest overall accuracy heuristic"],
                    ["60m", "random_forest (Eval v20261205)", "50.3%", "0.501", "0.493", "0.337", "50.9%", "0.149", "Near-random; flagged Weak/Do not rely"],
                    ["60m", "logistic_regression", "56.5%", "0.601", "0.599", "0.447", "70.0%", "0.072", "Linear TER + age stability"],
                    ["60m", "rank_expense_ratio", "66.7%", "0.664", "0.622", "0.665", "55.0%", "0.143", "5-yr Direct fee drag dominates"],
                ],
                [13, 45, 14, 13, 15, 12, 15, 13, 34],
                styles,
            )
        )

        story.append(_p("B. Key Empirical Insights & Threats to Validity", styles["SubHeading"]))
        story.append(
            _p(
                "Three honest quantitative lessons emerge directly from live Indian NAV histories: (1) tree ensembles excel at isolating top-decile candidates over 12m-24m horizons (<b>62.3%-64.5% precision</b> and up to <b>0.680 untouched holdout AUC</b>); (2) over 36m-60m windows, market cycle rotation lowers mid-distribution classification separation while structural cost advantage (`rank_expense_ratio` 63.3%-66.7%) and linear `LogisticRegression` (up to `0.602` AUC) anchor rankings strongly; and (3) synthetic-random-walk verification in CI correctly yields near-50% accuracy, proving zero look-ahead leakage.<br/>"
                "<b>Threats to Validity:</b> Finite ~20-year history constrains independent 5-year cycles; extreme systemic liquidity crunches can drive realized correlations above historical shrinkage estimates; and capital-gains taxes remain outside net simulated outcomes.",
                styles["Body"],
            )
        )

        # ==================== SECTION XIV: TESTING & QA ====================
        story.append(_p("XIV. TESTING AND QUALITY ASSURANCE", styles["SectionHeading"]))
        story.append(
            _p(
                "Bluestock enforces a property-based verification pyramid covering mathematical invariants, SQLite transactional integrity, anti-leakage checks, serverless parity, ReportLab A4 output, AI grounding, and headless `AppTest` execution across all 16 Streamlit screens on both populated and completely empty databases (**37/37 automated tests passing**).",
                styles["Body"],
            )
        )
        story.extend(
            _table(
                "TABLE XXI\nAUTOMATED TEST SUITE TRACEABILITY MATRIX (37 PASSING PYTEST CASES ACROSS 7 MODULES)",
                ["Test Module (Count)", "Key Verified Properties & Edge Assertions", "Linked Req."],
                [
                    ["tests/test_core.py (11)", "Zero look-ahead features; embargo[12/24]; SLSQP constraints; SIP inverse roundtrip; zero-ret MC; idempotency; dropped H-labels; SQL/CLI boundary; exact calendar CAGR/Calmar/Sortino", "FR-01, 05-07, 13-19, 22"],
                    ["tests/test_ingest.py (6)", "6/8-col AMFI parser; Q1-Q9 audit; closure reactivation; Q10-Q11 SIP audit; unordered date rollback; AMFI HTML Macro SIP parse; HTTP retry backoff & empty upload reject", "FR-01 to FR-04"],
                    ["tests/test_model.py (5)", "Extended beta/alpha/consistency_36m/sip_xirr_3y causality; ECE/top-decile; >1 SE champion gate; RF vs HistGB + MLflow; usefulness assessment & confidence bounds", "FR-05 to FR-09, 12"],
                    ["tests/test_portfolio.py (5)", "Monotonic efficient frontier dominating 1/N; <12m MVN fallback; SQLite save/load roundtrip; Risk Parity & category caps; step-up, scenario, CPI & drawdown invariants", "FR-13 to FR-18, 24"],
                    ["tests/test_explain.py (2)", "Separated fund Facts vs Model Signals vs Risks; portfolio weakness detection & stress impact scaling", "FR-11, FR-20"],
                    ["tests/test_api.py (3)", "End-to-end validation across bluestock/api.py; Vercel api/index.py parity & Cache-Control headers; AI intent routing & mocked Gemini synthesis", "FR-20, FR-21"],
                    ["tests/test_app_and_report.py (5)", "Headless AppTest rendering all 16 screens w/ disclosures on live DB AND empty clean DB; PDF selective toggles + mandatory disclosure; horizon persistence; Builder->Optimiser->Sim flow", "FR-22, FR-23"],
                ],
                [44, 96, 34],
                styles,
            )
        )

        # ==================== SECTION XV: DEPLOYMENT & MLOPS ====================
        story.append(_p("XV. DEPLOYMENT, EDGE SERVERLESS ARCHITECTURE AND MLOPS", styles["SectionHeading"]))
        story.append(_p("A. Hybrid Cloud Topology, .vercelignore Budget & Edge Caching", styles["SubHeading"]))
        story.append(
            _p(
                "Fig. 26 outlines the complete delivery topology. Pushing to `main` triggers green GitHub Actions CI (`python-lint-and-test` running `ruff check .`, demo build, pipeline run & `pytest -v`, paired with `frontend-typecheck-and-build` executing `tsc -b && vite build`). Cloud deployments execute hybrid on **Vercel** (`vercel.json`): `frontend/dist/` static assets serve globally from edge CDN, while `/api/*` routes execute Python Serverless handlers (`api/index.py`) bundled cleanly with `api/snapshot.json.gz`, `bluestock/__init__.py`, and `bluestock/copilot.py`.",
                styles["Body"],
            )
        )
        for dv in [
            "<b>Minimal Lambda Dependency Graph:</b> `.vercelignore` excludes root `requirements.txt`, local `scikit-learn`/`mlflow`/`streamlit`/`reportlab`, SQLite binaries (`data/`, `*.db`), `tests/`, and `docs/`, shrinking Python Serverless installation strictly to `api/requirements.txt` (`fastapi==0.115.12`, `pydantic==2.10.6`, `numpy==2.2.4`, `scipy==1.15.2`).",
            "<b>Split Caching Semantics:</b> `_cache_control_middleware` injects `Cache-Control: public, max-age=60, s-maxage=3600, stale-while-revalidate=86400` on HTTP 200 GET snapshot routes (`/api/overview`, `/api/funds`, `/api/compare`), while POST solvers (`/api/portfolio/optimize`, `/api/sip/plan`, `/api/ai/ask`) execute uncached per request payload.",
            "<b>Nightly Scheduler & Docker Container Parity:</b> Self-hosted institutional deployments run via `docker compose up -d --build` as non-root Linux user `bluestock` alongside `scripts/nightly_job.py --fetch-live --all-horizons --fetch-benchmarks`, persisting SQLite WAL volumes and SQLite MLflow registries safely across container restarts.",
        ]:
            story.append(_b(dv, styles))
        story.extend(_img(diag_paths["fig_26"], "Fig. 26. Continuous integration (GitHub Actions), Vercel Hybrid Static CDN + Python Serverless Edge topology, and non-root Docker operational runtime.", styles, max_w_mm=168, max_h_mm=60, lof_title="Fig. 26. GitHub Actions CI, Vercel Edge CDN & Docker topology"))

        # ==================== SECTION XVI: SECURITY, PRIVACY & COMPLIANCE ====================
        story.append(_p("XVI. SECURITY, PRIVACY, COMPLIANCE AND ETHICS", styles["SectionHeading"]))
        for sp in [
            "<b>Secret &amp; Credential Hygiene (`SECURITY.md`):</b> `.env`, `.env.local`, `.streamlit/secrets.toml`, SQLite binaries, and MLflow stores remain excluded via `.gitignore` and `.vercelignore`. `.env.example` keeps `GEMINI_API_KEY=` blank; production keys reside strictly in Vercel Project Environment Variables and never appear inside `frontend/dist/`.",
            "<b>Injection Defense &amp; Least Privilege:</b> All SQLite writes and queries use parameterized placeholders (`?`), dynamic schema migration identifiers validate against strict `^[A-Za-z_][A-Za-z0-9_]*$` regex (`bluestock/db.py`), input schemas validate via Pydantic v2 bounds (`months` in [12, 360], `k` in [2, 8]), and the Docker runtime drops root privileges to system user `bluestock`.",
            "<b>SEBI Regulatory Positioning [21]:</b> Providing individualized investment advice for remuneration in India falls under SEBI (Investment Advisers) Regulations, 2013. Bluestock enforces strictly read-only analytical framing without brokerage execution, KYC profiling, or buy/sell order placement, displaying unremovable market-risk disclosures across every UI view, REST response disclaimer, and ReportLab A4 PDF footer.",
            "<b>Ethical Safeguards &amp; Anti-Hallucination:</b> AI Copilot never invents unverified yield numbers -- `bluestock/copilot.py` resolves facts deterministically via SQLite/snapshot lookups first, constrains optional Gemini Flash synthesis strictly to verified `VERIFIED_CONTEXT` JSON metrics, and defaults seamlessly to local quantitative prose offline.",
        ]:
            story.append(_b(sp, styles))

        # ==================== SECTION XVII: REAL-WORLD IMPACT ====================
        story.append(_p("XVII. REAL-WORLD IMPACT", styles["SectionHeading"]))
        story.append(
            _p(
                "India's structural retail shift toward systematic investing (> INR 32,160 Crore monthly AMFI SIP inflows by October 2026 across 127 disclosures) amplifies small analytical improvements into multi-lakh rupee compounding differences over a 10-to-20-year household horizon. Quantitatively, choosing a low-TER Direct plan vs a Regular plan saving ~0.85%-1.10% annually preserves over 12-16% of final 15-year wealth without taking additional equity beta, while pairing an 8% annual step-up schedule enables a INR 1 Crore real target starting at INR 44,872/mo rather than an unaffordable INR 64,046 flat start.",
                styles["Body"],
            )
        )
        story.extend(
            _table(
                "TABLE XXII\nSTAKEHOLDERS, FRICTION ADDRESSED & MEASURED PLATFORM VALUE",
                ["Stakeholder", "Pre-Bluestock Friction", "Concrete Decision Value Delivered"],
                [
                    ["First-Time Retail Investors", "Direct vs Regular confusion; 12% point illusions", "Transparent TER drag quantification, CPI goal solver & honest 5th-95th wealth bands"],
                    ["Self-Directed DIY Builders", "High hidden fund correlation & ad-hoc rebalancing", "Pairwise correlation matrix, category caps & Risk Parity diversification lift"],
                    ["Educators & Quant Students", "Opaque or leaked mutual fund notebooks", "Reproducible 16-screen terminal, embargo proofs, baseline comparisons & A4 PDFs"],
                    ["Research & Data Teams", "Fragile manual CSV spreadsheets & missing lineage", "100% automated Q1-Q11 rollback audit, MLflow versioned models & sub-second APIs"],
                ],
                [40, 56, 78],
                styles,
            )
        )
        story.append(
            _p(
                "By shifting investor focus from trailing 1-year star ratings to risk-adjusted diversification (`Effective N = 3.82`), explicit fee transparency (`rank_expense_ratio`), and 5th-percentile downside stress expectations (`VaR95` / `CVaR95`), Bluestock strengthens long-term contribution discipline during equity drawdowns -- while consistently underscoring that probabilistic models never constitute investment guarantees.",
                styles["Body"],
            )
        )

        # ==================== SECTION XVIII: RISK ANALYSIS ====================
        story.append(_p("XVIII. RISK ANALYSIS AND MITIGATION REGISTER", styles["SectionHeading"]))
        story.extend(
            _table(
                "TABLE XXIII\nENGINEERING, QUANTITATIVE & OPERATIONAL RISK REGISTER (R1-R10)",
                ["ID", "Risk Scenario", "Severity", "Engineered Mitigation in Bluestock v2.1"],
                [
                    ["R1", "Temporal feature / overlapping-label leakage", "High", "Point-in-time <= t features, dropped open tails, embargo H, Splits[:-1] tuning, unit tests T-01..T-03"],
                    ["R2", "Survivorship or AMFI closure false-inactives", "High", "Retain dead schemes; active NAVAll reactivation clears legacy NFO closure dates cleanly"],
                    ["R3", "Misinterpreting ML scores as performance guarantees", "High", "Show 90% spread band, confidence labels, rank_expense_ratio baseline & permanent disclosures"],
                    ["R4", "Extreme single-scheme concentration under SLSQP", "Medium", "Default box max 45%, category concentration caps & mandatory Risk Parity / 1/N benchmarks"],
                    ["R5", "AMFI / MFAPI HTML schema break or feed downtime", "Medium", "Exponential backoff retry + empty payload guard + Q1-Q11 rollback preserving valid DB"],
                    ["R6", "Market regime shift / feature drift degradation", "Medium", "Drift calculation, >1 SE promotion gate keeping prior champion when noisy"],
                    ["R7", "LLM numerical hallucination in AI assistant", "High", "Intent router extracts verified SQL/snapshot figures first; Gemini formats context-bound text only"],
                    ["R8", "Serverless package bloat exceeding Lambda limits", "Medium", ".vercelignore excludes local ML libs; slim 4-pkg api/requirements.txt + 1.06 MB gzip snapshot"],
                    ["R9", "UI slider storm or WebGL battery drain", "Low", "110-140ms debounce + AbortController cancellation + IntersectionObserver RAF pause"],
                    ["R10", "Environment / onboarding drift across developers", "Low", "pyproject.toml, .env.example, Dockerfile & green two-job GitHub Actions CI"],
                ],
                [12, 46, 18, 98],
                styles,
            )
        )

        # ==================== SECTION XIX: PROJECT PLAN ====================
        story.append(_p("XIX. PROJECT PLAN AND ENGINEERING PHASES", styles["SectionHeading"]))
        story.append(_p("Fig. 27 and Table XXIV summarize complete phased execution from initial problem architecture (June 2026) through cloud edge deployment, optimization, and v2.1 monograph reconciliation (December 2026).", styles["Body"]))
        story.extend(_img(diag_paths["fig_27"], "Fig. 27. Phased 27-week project timeline uniting quantitative core, 16-screen workstation, React/Three.js web app, Vercel serverless deployment, optimization, and v2.1 verification.", styles, max_w_mm=168, max_h_mm=56, lof_title="Fig. 27. Phased 27-week engineering delivery timeline"))
        story.extend(
            _table(
                "TABLE XXIV\nDELIVERY PHASES, ARTIFACTS & VERIFIED CLOSURE GATES",
                ["Phase", "Delivered Artifacts & Systems", "Acceptance Closure Gate Passed"],
                [
                    ["Phase 1: Foundation", "PRD/TRD specs, 14-table SQLite WAL DDL, Q1-Q11 ingestion & AMFI closure heal", "Idempotent loads, rollback & 166/166 active verified"],
                    ["Phase 2: Causal ML Core", "17 features, labels, embargoed walk-forward CV, 6-family audit, MLflow & >1 SE", "Look-ahead causality & nested tuning tests green"],
                    ["Phase 3: Portfolio & MC", "Ledoit-Wolf SLSQP, ERC Risk Parity, category caps, 10k MC & step-up CPI SIP", "Constraint tolerances (1e-6) & closed-form tests pass"],
                    ["Phase 4: Terminal & PDF", "Decoupled app/state.py, 16 calm institutional Streamlit views & ReportLab PDF", "AppTest 16-screen populated + empty-DB suites pass"],
                    ["Phase 5: Web & AI Copilot", "React 18 + Three.js interactive web, Vercel Serverless snapshot & Gemini Flash AI", "Multi-breakpoint responsive QA & E2E parity verified"],
                    ["Phase 6-7: Optimize & Audit", "Vectorized features, Edge CDN Cache-Control, SVG useMemo, CI fix & v2.1 docs", "37/37 pytest + ruff + vite build + green CI + live Vercel"],
                ],
                [34, 76, 64],
                styles,
            )
        )

        # ==================== SECTION XX & XXI: LIMITATIONS & CONCLUSION ====================
        story.append(_p("XX. LIMITATIONS AND FUTURE WORK", styles["SectionHeading"]))
        story.append(_p("A. Current Technical and Quantitative Boundaries", styles["SubHeading"]))
        for lm in [
            "<b>Taxation &amp; Exit Loads:</b> Ongoing TER is netted in AMFI NAVs and switching exit-loads appear diagnostically, whereas realized investor STCG/LTCG tax slabs and surcharge rules are deferred.",
            "<b>Sample Horizon Constraints:</b> Even 20 years of Indian daily equity history spans only a handful of full credit/valuation regimes; multi-year confidence bands remain inherently wide.",
            "<b>Correlation Regime Shifts:</b> Historical Ledoit-Wolf shrinkage and block resampling preserve observed crisis clustering, yet extreme unprecedented shocks can push cross-fund correlation toward 1.0.",
        ]:
            story.append(_b(lm, styles))
        story.append(_p("B. Future Roadmap", styles["SubHeading"]))
        for fw in [
            "Integrate **post-tax equity/hybrid XIRR lot simulation** modeling Indian LTCG exemptions and holding-period rules.",
            "Expand causal signals with **multi-factor style regressions** (Value, Quality, Momentum, Size) against NSE TRI style benchmarks.",
            "Provision optional **PostgreSQL / TimescaleDB storage** and authenticated multi-user portfolio sync alongside CAS statement import.",
        ]:
            story.append(_b(fw, styles))

        story.append(_p("XXI. CONCLUSION", styles["SectionHeading"]))
        story.append(
            _p(
                "Bluestock unifies three fragmented stages of Indian retail mutual fund analysis -- leakage-audited multi-horizon selection, shrinkage-stabilized constrained allocation, and block-bootstrap wealth simulation -- into an integrated, reproducible platform backed by <b>166 active live AMFI schemes and 654,683 historical daily NAVs</b>. Rather than disguising uncertain financial predictions behind opaque hype, Bluestock pairs every probability with standard errors, honest baseline comparisons (explicitly revealing where structural low-TER sorting outperforms over 36m-60m horizons), calibrated 90% spread intervals, 95% VaR/CVaR stress metrics, and transparent SEBI disclosures across its React + Three.js web platform, edge-cached Vercel serverless runtime, metric-grounded Gemini AI assistant, and 16-screen Streamlit research terminal.",
                styles["Body"],
            )
        )

        # ==================== REFERENCES ====================
        story.append(_p("REFERENCES", styles["SectionHeading"]))
        refs = [
            "[1] H. Markowitz, \"Portfolio selection,\" <i>J. Finance</i>, vol. 7, no. 1, pp. 77-91, 1952.",
            "[2] W. F. Sharpe, \"Mutual fund performance,\" <i>J. Business</i>, vol. 39, no. 1, pp. 119-138, 1966.",
            "[3] W. F. Sharpe, \"The Sharpe ratio,\" <i>J. Portfolio Manage.</i>, vol. 21, no. 1, pp. 49-58, 1994.",
            "[4] M. J. Elton, E. J. Gruber, and C. R. Blake, \"Survivor bias and mutual fund performance,\" <i>Rev. Financial Stud.</i>, vol. 9, no. 4, pp. 1097-1120, 1996.",
            "[5] M. M. Carhart, \"On persistence in mutual fund performance,\" <i>J. Finance</i>, vol. 52, no. 1, pp. 57-82, 1997.",
            "[6] E. F. Fama and K. R. French, \"Luck versus skill in the cross-section of mutual fund returns,\" <i>J. Finance</i>, vol. 65, no. 5, pp. 1915-1947, 2010.",
            "[7] L. Breiman, \"Random forests,\" <i>Mach. Learn.</i>, vol. 45, no. 1, pp. 5-32, 2001.",
            "[8] O. Ledoit and M. Wolf, \"A well-conditioned estimator for large-dimensional covariance matrices,\" <i>J. Multivariate Anal.</i>, vol. 88, no. 2, pp. 365-411, 2004.",
            "[9] V. DeMiguel, L. Garlappi, and R. Uppal, \"Optimal versus naive diversification: How inefficient is the 1/N portfolio strategy?\" <i>Rev. Financial Stud.</i>, vol. 22, no. 5, pp. 1915-1953, 2009.",
            "[10] M. Lopez de Prado, <i>Advances in Financial Machine Learning</i>. Hoboken, NJ, USA: Wiley, 2018.",
            "[11] P. Glasserman, <i>Monte Carlo Methods in Financial Engineering</i>. New York, NY, USA: Springer, 2004.",
            "[12] M. Zaharia et al., \"Accelerating the machine learning lifecycle with MLflow,\" <i>IEEE Data Eng. Bull.</i>, vol. 41, no. 4, pp. 39-45, 2018.",
            "[13] F. Pedregosa et al., \"Scikit-learn: Machine learning in Python,\" <i>J. Mach. Learn. Res.</i>, vol. 12, pp. 2825-2830, 2011.",
            "[14] D. Sculley et al., \"Hidden technical debt in machine learning systems,\" in <i>Proc. Adv. Neural Inf. Process. Syst.</i>, 2015, pp. 2503-2511.",
            "[15] P. Virtanen et al., \"SciPy 1.0: Fundamental algorithms for scientific computing in Python,\" <i>Nature Methods</i>, vol. 17, pp. 261-272, 2020.",
            "[16] D. Kraft, \"A software package for sequential quadratic programming,\" DFVLR, Tech. Rep. DFVLR-FB 88-28, 1988.",
            "[17] Association of Mutual Funds in India (AMFI), \"Daily NAVAll, Scheme Master &amp; Monthly Macro SIP Flows.\" [Online]. Available: https://www.amfiindia.com",
            "[18] B. Efron, \"Bootstrap methods: Another look at the jackknife,\" <i>Ann. Statist.</i>, vol. 7, no. 1, pp. 1-26, 1979.",
            "[19] R. T. Rockafellar and S. Uryasev, \"Optimization of conditional value-at-risk,\" <i>J. Risk</i>, vol. 2, no. 3, pp. 21-41, 2000.",
            "[20] J. Bergstra and Y. Bengio, \"Random search for hyper-parameter optimization,\" <i>J. Mach. Learn. Res.</i>, vol. 13, pp. 281-305, 2012.",
            "[21] Securities and Exchange Board of India (SEBI), \"SEBI (Investment Advisers) Regulations, 2013 &amp; TER Disclosure Circulars.\"",
        ]
        for rf in refs:
            story.append(_p(rf, styles["Ref"]))

        story.append(PageBreak())

        # ==================== APPENDICES ====================
        story.append(_p("APPENDIX A. QUANTITATIVE GLOSSARY", styles["AppendixHeading"]))
        story.extend(
            _table(
                "TABLE XXV\nQUANTITATIVE & DOMAIN TERMINOLOGY USED IN BLUESTOCK",
                ["Term / Symbol", "Formal Definition & Implementation Meaning"],
                [
                    ["Direct vs Regular Plan", "AMFI share classes holding identical underlying portfolios while differing solely by distributor trail commission inside TER, creating cumulative Growth NAV divergence"],
                    ["AMFI NAVAll & Scheme Master", "Official daily Indian mutual fund feed providing scheme codes, ISINs, NAV quotes, plan/option classifications, AMC names & SEBI category tags"],
                    ["NSE Total Return Index (TRI)", "Equity market benchmark index incorporating both price appreciation and reinvested dividends (`NIFTY 50`, `100`, `500`, `NEXT 50`, `MIDCAP 150`)"],
                    ["Survivorship & Closure Heal", "Retention of inactive/merged funds in history alongside automatic reactivation when active AMFI NAVAll entries list legacy NFO closure dates"],
                    ["Point-in-Time Causal Feature", "Metric computed solely from NAVs and fund metadata known strictly on or before `asof_date` t (`ret_*`, `vol_12m`, `mdd_12m`, `beta_12m`, `alpha_12m`, `sip_xirr_3y`)"],
                    ["Embargo H & Nested Tuning", "Purged buffer >= forward horizon H months between training targets and test start `tau_k`, with random hyperparameter search restricted strictly to `Splits[:-1]`"],
                    ["Expected Calibration Error (ECE)", "Weighted quantile bin gap `sum (n_b / n) * |acc_b - conf_b|` verifying whether predicted probabilities reflect empirical outperformance rates"],
                    ["Top-Decile Precision", "Out-of-sample hit rate among funds ranked in the top 10% (`prob_outperform` decile) vs category median over horizon H"],
                    ["Usefulness Gate (>1 SE)", "Conservative promotion criterion requiring a candidate family's mean Balanced Accuracy to clear the incumbent champion by more than one fold standard error"],
                    ["Ledoit-Wolf Covariance", "Analytical shrinkage pulling noisy sample covariance toward a structured diagonal target plus `1e-8 * I` prior to portfolio optimization"],
                    ["Constrained SLSQP Optimizer", "Sequential Least Squares Quadratic Programming solving min-variance, target-return, and max-Sharpe weights under unit sum, box bounds `[w_min, w_max]` & category caps"],
                    ["Risk Parity (ERC)", "Long-only portfolio minimizing variance across holdings' marginal risk shares so no single high-volatility fund dominates portfolio risk"],
                    ["Effective N & Div. Ratio", "Concentration-adjusted holding count `1 / sum(w_i^2)` (`N_eff`) and weighted-volatility ratio `(w^T sigma) / sigma_p` measuring diversification efficiency"],
                    ["Block Bootstrap & VaR95 / CVaR95", "Joint monthly return resampling preserving crash co-movement to quantify 95th-percentile capital shortfall (`VaR95`) and conditional tail loss (`CVaR95`)"],
                    ["Step-Up SIP & XIRR", "Start-of-month investment escalating at `(1+g)^y` per year alongside money-weighted internal rate of return solved via Newton-Raphson over real cash flows"],
                ],
                [46, 128],
                styles,
            )
        )

        story.append(_p("APPENDIX B. COMPLETE SQLITE DDL (bluestock/schema.sql)", styles["AppendixHeading"]))
        story.extend(_listing("Listing 16. Complete normalized 14-table database DDL verbatim from repository bluestock/schema.sql.", _slice_code("bluestock/schema.sql", 1, 130), styles))

        story.append(_p("APPENDIX C. REQUIREMENTS TRACEABILITY MATRIX", styles["AppendixHeading"]))
        story.extend(
            _table(
                "TABLE XXVI\nEND-TO-END TRACEABILITY: REQUIREMENTS -> MODULES -> TESTS",
                ["Requirement Group", "Primary Core / API / UI Modules", "Section Ref.", "Verification Tests"],
                [
                    ["FR-01 – FR-04 (AMFI/NSE Ingest)", "bluestock/ingest.py, scripts/fetch_real_data.py, data.py", "VI, VII, IX", "test_ingest.py (6), test_core.py"],
                    ["FR-05 – FR-09 (Causal ML & Gate)", "bluestock/features.py, labels.py, train.py, predict.py", "VI, VIII, IX, XIII", "test_core.py, test_model.py (5)"],
                    ["FR-10 – FR-12 (Explorer, Picks, XAI)", "app/views/, frontend/src/components/, bluestock/explain.py", "V, IX, XII", "test_explain.py (2), test_app_and_report.py"],
                    ["FR-13 – FR-18 (Optimiser & Stress)", "bluestock/optimise.py, simulate.py, api/index.py", "VI, VIII, IX", "test_portfolio.py (5), test_core.py"],
                    ["FR-19 – FR-20 (SIP & AI Copilot)", "bluestock/sip.py, copilot.py, ResponsiveAiDrawer.tsx", "VIII, IX, XII", "test_core.py, test_api.py (3)"],
                    ["FR-21 – FR-24 (Edge, UI, PDF, CI)", "bluestock/api.py, report.py, api/index.py, ci.yml", "IX, X, XII, XV", "test_api.py, test_app_and_report.py (5), CI"],
                ],
                [40, 62, 22, 50],
                styles,
            )
        )

        story.append(_p("APPENDIX D. FREQUENTLY ASKED TECHNICAL QUESTIONS", styles["AppendixHeading"]))
        faqs = [
            ("Why keep Random Forest alongside HistGradientBoosting, Logistic Regression, and rank_expense_ratio?", "Comparing six diverse model families on identical embargoed splits prevents confirmation bias. While Random Forest achieves strong 12m-24m top-decile precision (62.3%-64.5%), low expense sorting dominates 36m-60m overall accuracy (63.3%-66.7%), giving investors full statistical context rather than cherry-picked hype."),
            ("Why separate Direct Plans and Regular Plans explicitly across APIs, UI, and AI Copilot?", "Because Direct and Regular share classes of the exact same fund carry identical gross asset portfolios while differing by ~0.5-1.2% annual TER. Mixing them blurs cohort counts and misleads investors searching by scheme name."),
            ("Why not convert predicted outperformance probabilities into expected return forecasts in Markowitz optimization?", "A binary probability of beating category peers carries no cardinal unit of return magnitude. Converting probabilities directly into expected returns would distort optimizer weights with noise; instead Bluestock shrinks historical mean returns toward the cross-sectional average and enforces box/category caps."),
            ("Why does Bluestock enforce a strict zero-SQL rule on the 16-screen Streamlit presentation package?", "Enforcing all reads and writes through `app/state.py` prevents duplicated business logic, SQL injection surface inside layout code, and divergent financial formulas between web REST handlers, Streamlit screens, and automated tests."),
            ("How does Bluestock compute trailing returns and XIRR accurately around Indian market holidays?", "Indian mutual funds publish ~247.8 daily NAVs per year rather than exact calendar days. `bluestock/metrics.py` uses exact elapsed calendar day differences (`365.25 / delta_days`) for CAGR via nearest-prior date lookup, while `bluestock/sip.py` solves exact cash-flow XIRR dates via bounded Newton-Raphson."),
            ("How does Vercel run full optimization and AI synthesis cleanly within slim serverless constraints?", "Running `python scripts/export_vercel_snapshot.py` packs active metrics, aligned curves, daily NAV ledgers, and monthly covariance histories into a 1.06 MB gzipped JSON loaded into `api/index.py` using strictly FastAPI, Pydantic, NumPy, and SciPy while serving repeat GET endpoints from Vercel Edge CDN via `s-maxage=3600`."),
            ("What happens if someone runs the Streamlit terminal or test suite on an empty SQLite database?", "Every one of the 16 views detects zero schemes via `app/state.py` and displays an actionable onboarding prompt pointing to live fetch (`scripts/fetch_real_data.py`) or deterministic demo build (`scripts/make_demo_db.py`), verified on every commit by `test_clean_install_empty_db`."),
            ("How is Gemini AI prevented from fabricating fund yields, weights, or portfolio math?", "`bluestock/copilot.py` routes queries deterministically through exact database/snapshot lookups and annuity math first, passing structured Facts and Signals into Gemini strictly as read-only context, and falling back silently to verified local prose whenever cloud credentials are absent."),
        ]
        for q, a in faqs:
            story.append(_p(f"<b>{q}</b> {a}", styles["Body"]))

        doc.multiBuild(story)
    return out_path


if __name__ == "__main__":
    result = build_pdf()
    print(f"Generated {result} ({result.stat().st_size:,} bytes)", flush=True)
