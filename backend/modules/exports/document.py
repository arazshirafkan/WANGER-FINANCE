"""A report as plain data, and its three forms: CSV, XLSX and PDF."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any

from backend.core.money import plain

FONTS = Path(__file__).parent / "fonts"
TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n")


@dataclass(frozen=True, slots=True)
class Money:
    """An amount: exact in CSV and XLSX, with two decimals on paper."""

    value: Decimal | None


@dataclass(frozen=True, slots=True)
class Share:
    """A fraction that is shown as a percentage on paper."""

    value: Decimal | float | None


@dataclass(slots=True)
class Table:
    title: str
    columns: list[str]
    rows: list[list[Any]]
    note: str = ""


@dataclass(slots=True)
class Document:
    title: str
    lines: list[str]
    tables: list[Table] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unknown: str = "not available"
    empty: str = "nothing"
    page: str = "Page"
    rtl: bool = False


def safe(text: str) -> str:
    """A spreadsheet runs text that starts with one of these characters as a formula; a quote in front stops that."""
    return "'" + text if text.startswith(TRIGGERS) else text


def exact(value: Any, unknown: str) -> str:
    """Text for CSV. A missing figure is named as missing; it is never an empty cell or a zero."""
    if isinstance(value, Money | Share):
        value = value.value
    if value is None:
        return unknown
    if isinstance(value, Decimal):
        return plain(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, datetime):
        return f"{value:%Y-%m-%d %H:%M}"
    if isinstance(value, date):
        return value.isoformat()
    return safe(str(value))


def printed(value: Any, unknown: str) -> str:
    if isinstance(value, Money):
        return (
            unknown if value.value is None else f"{value.value.quantize(Decimal('0.01'), ROUND_HALF_EVEN):,}"
        )
    if isinstance(value, Share):
        return unknown if value.value is None else f"{float(value.value) * 100:,.2f}%"
    if value is None:
        return unknown
    if isinstance(value, Decimal):
        whole, _, rest = plain(value).partition(".")
        return f"{int(whole):,}".replace("-0", "0") + (f".{rest[:8]}" if rest else "") if abs(value) >= 1 else plain(value)[:14]  # fmt: skip
    if isinstance(value, datetime | date):
        return exact(value, unknown)
    return str(value)


def to_csv(doc: Document) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    for line in (doc.title, *doc.lines):
        w.writerow([safe(line)])
    for t in doc.tables:
        w.writerow([])
        w.writerow([safe(t.title)])
        w.writerow([safe(c) for c in t.columns])
        for row in t.rows:
            w.writerow([exact(v, doc.unknown) for v in row])
        if t.note:
            w.writerow([safe(t.note)])
    w.writerow([])
    for line in doc.notes:
        w.writerow([safe(line)])
    return b"\xef\xbb\xbf" + out.getvalue().encode()  # the mark tells Excel that the file is UTF-8


def to_xlsx(doc: Document) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = Workbook()
    first = book.active
    assert first is not None
    first.title = safe(doc.title)[:31].translate(str.maketrans("[]:*?/\\", "       "))
    first.sheet_view.rightToLeft = doc.rtl

    def text(sheet: Any, row: int, value: str, bold: bool = False) -> None:
        cell = sheet.cell(row, 1, value)
        cell.data_type = "s"  # text stays text: never a formula
        cell.font = Font(bold=bold)

    for n, line in enumerate((doc.title, *doc.lines, "", *doc.notes), 1):
        text(first, n, line, n == 1)
    first.column_dimensions["A"].width = 100
    for k, t in enumerate(doc.tables, 1):
        name = t.title.translate(str.maketrans("[]:*?/\\", "       "))[:27]
        sheet = book.create_sheet(f"{k} {name}")
        sheet.sheet_view.rightToLeft = doc.rtl
        for c, title in enumerate(t.columns, 1):
            cell = sheet.cell(1, c, title)
            cell.data_type = "s"
            cell.font = Font(bold=True)
            sheet.column_dimensions[get_column_letter(c)].width = max(14, min(40, len(title) + 4))
        for r, row in enumerate(t.rows, 2):
            for c, v in enumerate(row, 1):
                raw = v.value if isinstance(v, Money | Share) else v
                if isinstance(raw, Decimal | float | int) and not isinstance(raw, bool):
                    cell = sheet.cell(r, c, raw)
                    cell.number_format = "0.00%" if isinstance(v, Share) else "#,##0.00" if isinstance(v, Money) else "General"  # fmt: skip
                elif isinstance(raw, datetime):
                    cell = sheet.cell(r, c, raw.replace(tzinfo=None))
                    cell.number_format = "yyyy-mm-dd hh:mm"
                elif isinstance(raw, date):
                    cell = sheet.cell(r, c, raw)
                    cell.number_format = "yyyy-mm-dd"
                else:
                    cell = sheet.cell(r, c, doc.unknown if raw is None else str(raw))
                    cell.data_type = "s"
        sheet.freeze_panes = "A2"
        if t.note:
            text(sheet, len(t.rows) + 3, t.note)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def to_pdf(doc: Document) -> bytes:
    from fpdf import FPDF, FontFace

    class Paper(FPDF):
        def footer(self) -> None:
            self.set_y(-12)
            self.set_font("V", size=7)
            self.set_text_color(110)
            self.cell(0, 5, f"{doc.title}  ·  {doc.page} {self.page_no()} / {{nb}}", align="C")

    wide = any(len(t.columns) > 6 for t in doc.tables)
    pdf = Paper(orientation="landscape" if wide else "portrait", format="A4")
    pdf.set_title(doc.title)
    pdf.set_creator("Wanger Finance")
    pdf.set_lang("fa" if doc.rtl else "en")
    for style, name in (("", "Regular"), ("B", "Bold")):
        pdf.add_font("V", style, FONTS / f"Vazirmatn-{name}.ttf")
    pdf.set_text_shaping(True, direction="rtl" if doc.rtl else "ltr")
    pdf.set_margins(14, 14, 14)
    pdf.set_auto_page_break(True, 16)
    side = "R" if doc.rtl else "L"
    far = "L" if doc.rtl else "R"
    pdf.add_page()

    def write(text: str, size: float, style: str = "", tone: int = 20, height: float = 5) -> None:
        pdf.set_font("V", style, size)
        pdf.set_text_color(tone)
        pdf.multi_cell(0, height, text, align=side, new_x="LMARGIN", new_y="NEXT")

    write(doc.title, 17, "B", height=9)
    for line in doc.lines:
        write(line, 9, tone=80)
    for t in doc.tables:
        pdf.ln(4)
        if pdf.will_page_break(24):
            pdf.add_page()
        write(t.title, 11, "B", height=7)
        if not t.rows:
            write(doc.empty, 9, tone=80)
        else:
            pdf.set_font("V", size=8 if len(t.columns) <= 8 else 7)
            numeric = [all(not isinstance(r[c], str) for r in t.rows) for c in range(len(t.columns))]
            order = list(range(len(t.columns)))[:: -1 if doc.rtl else 1]
            widths = [
                max(
                    8,
                    min(34, max(len(t.columns[c]), *(len(printed(r[c], doc.unknown)) for r in t.rows[:200]))),
                )
                for c in order
            ]
            with pdf.table(
                borders_layout="HORIZONTAL_LINES", line_height=4.6, col_widths=tuple(widths),
                text_align=tuple(far if numeric[c] else side for c in order), padding=(0.8, 1),
                headings_style=FontFace(emphasis="BOLD", color=60, fill_color=(240, 242, 245)),
            ) as table:  # fmt: skip
                head = table.row()
                for c in order:
                    head.cell(t.columns[c])
                for r in t.rows:
                    line_ = table.row()
                    for c in order:
                        line_.cell(printed(r[c], doc.unknown))
        if t.note:
            pdf.ln(1)
            write(t.note, 8, tone=90, height=4.4)
    pdf.ln(5)
    for line in doc.notes:
        write(line, 8, tone=90, height=4.4)
    return bytes(pdf.output())


RENDER = {
    "csv": (to_csv, "text/csv; charset=utf-8"),
    "xlsx": (to_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "pdf": (to_pdf, "application/pdf"),
}
