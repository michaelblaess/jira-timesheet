"""PDF Export — Stundenzettel als signierbares PDF mit Unicode-Unterstuetzung."""

from __future__ import annotations

import contextlib
import os
from datetime import date
from pathlib import Path

from fpdf import FPDF

from ticketprofiler_tui.i18n import t
from ticketprofiler_tui.models.export_column import (
    ExportColumn,
    columns_for,
    default_columns,
    heading,
    pdf_column_widths,
)
from ticketprofiler_tui.models.export_format import PDF, suggested_name
from ticketprofiler_tui.models.timesheet import Timesheet, TimesheetDay, WorklogEntry
from ticketprofiler_tui.services.export_rows import entry_values, gap_values

# Schriften mit vollem Zeichensatz, normal und fett. Das erste vorhandene Paar
# gilt: Windows, macOS, dann die ueblichen Linux-Pakete.
_FONT_PAIRS: tuple[tuple[str, str], ...] = (
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ),
    (
        "/usr/share/fonts/liberation-sans/LiberationSans-Regular.ttf",
        "/usr/share/fonts/liberation-sans/LiberationSans-Bold.ttf",
    ),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
)
_FONT_NAME = "Unicode"
_FALLBACK_FONT = "Helvetica"
# Unterste Zeile, die noch auf die Seite passt (A4 quer, in mm).
_PAGE_BOTTOM = 190.0
_ELLIPSIS = "\u2026"
# Ohne passende Schrift kennt das PDF nur Latin-1. Die gaengigen Zeichen
# darueber hinaus bekommen einen lesbaren Ersatz, der Rest ein Fragezeichen.
_LATIN1_REPLACEMENTS = str.maketrans(
    {
        "\u2014": "-",
        "\u2013": "-",
        _ELLIPSIS: "...",
        "\u201e": '"',
        "\u201c": '"',
        "\u201d": '"',
        "\u2019": "'",
        "\u20ac": "EUR",
    }
)


class _TimesheetPdf(FPDF):
    """PDF, das ohne Unicode-Schrift Text ersetzt, statt abzubrechen."""

    def normalize_text(self, text: str) -> str:
        """Ersetzt bei den eingebauten Schriften alles ausserhalb von Latin-1."""
        if self.font_family.lower() == _FALLBACK_FONT.lower():
            text = text.translate(_LATIN1_REPLACEMENTS).encode("latin-1", "replace").decode("latin-1")
        normalized: str = super().normalize_text(text)
        return normalized


class PdfExporter:
    """Erzeugt eine PDF-Datei im gleichen Layout wie der Excel-Export."""

    def __init__(
        self,
        logo_path: str = "",
        jira_host: str = "",
        hours_per_day: float = 8.0,
        columns: list[ExportColumn] | None = None,
        default_customer: str = "",
        mark_manual: bool = True,
        category_labels: dict[str, str] | None = None,
        manual_color: str = "FF0000",
    ) -> None:
        self._logo_path = logo_path
        self._jira_host = jira_host.rstrip("/")
        self._hours_per_day = hours_per_day
        self._default_customer = default_customer
        # Anzeigenamen der Buchungsarten fuer die Spalte "Art".
        self._category_labels = dict(category_labels or {})
        self._mark_manual = mark_manual
        self._manual_rgb = self._hex_to_rgb(manual_color)
        source = columns if columns is not None else default_columns()
        self._all_columns = [c for c in source if c.enabled]
        self._columns = columns_for(self._all_columns, has_category=False)
        self._widths = pdf_column_widths(self._columns)
        # Rechtsbuendige Spalten (Zahlen).
        self._right_aligned = {"hours", "day_hours"}
        self._font_family = _FALLBACK_FONT

    @staticmethod
    def suggested_filename(timesheet: Timesheet) -> str:
        """Liefert einen vorgeschlagenen Dateinamen fuer den Speichern-Dialog.

        Args:
            timesheet: Der zu exportierende Stundenzettel.

        Returns:
            Der Dateiname, ohne Verzeichnis.
        """

        return suggested_name(PDF, timesheet.date_from, timesheet.date_to)

    def export(
        self,
        timesheet: Timesheet,
        missing_days: list[tuple[date, str]] | None = None,
        target_hours: float = 0.0,
        output_dir: str = "",
        output_path: str = "",
    ) -> str:
        """Exportiert den Timesheet als .pdf Datei.

        Ist ``output_path`` gesetzt, wird genau dieser Pfad verwendet (z.B. aus
        dem Speichern-Dialog). Andernfalls wird ein Name in ``output_dir`` bzw.
        auf dem Desktop erzeugt.
        """
        self._columns = columns_for(self._all_columns, timesheet.has_category)
        self._widths = pdf_column_widths(self._columns)
        if output_path:
            filepath = output_path
        else:
            if not output_dir:
                output_dir = str(Path.home() / "Desktop")
            filepath = os.path.join(output_dir, self.suggested_filename(timesheet))

        pdf = _TimesheetPdf(orientation="L", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.set_left_margin(10)
        pdf.set_right_margin(10)
        self._register_fonts(pdf)
        pdf.add_page()

        self._add_logo(pdf)
        self._add_header(pdf, timesheet, target_hours)
        self._add_table(pdf, timesheet, missing_days or [])
        self._add_footer(pdf)

        pdf.output(filepath)
        return str(Path(filepath).resolve())

    def _register_fonts(self, pdf: FPDF) -> None:
        """Bindet das erste vorhandene Schriftpaar ein."""
        self._font_family = _FALLBACK_FONT
        for regular, bold in _FONT_PAIRS:
            if os.path.isfile(regular) and os.path.isfile(bold):
                pdf.add_font(_FONT_NAME, "", regular)
                pdf.add_font(_FONT_NAME, "B", bold)
                self._font_family = _FONT_NAME
                return

    def _font(self, style: str = "", size: int = 10) -> tuple[str, str, int]:
        """Gibt das Font-Tupel der eingebundenen Schrift zurueck."""
        return (self._font_family, style, size)

    def _add_logo(self, pdf: FPDF) -> None:
        """Fuegt das Logo oben links ein."""
        logo = self._find_logo()
        if logo and os.path.isfile(logo):
            with contextlib.suppress(Exception):
                pdf.image(logo, x=10, y=8, w=45)

    def _find_logo(self) -> str:
        """Sucht das Logo: erst Settings-Pfad, dann assets/logo.png."""
        if self._logo_path and os.path.isfile(self._logo_path):
            return self._logo_path

        here = Path(__file__).resolve().parent.parent.parent.parent
        default_logo = here / "assets" / "logo.png"
        if default_logo.is_file():
            return str(default_logo)

        return ""

    def _add_header(self, pdf: FPDF, ts: Timesheet, target_hours: float) -> None:
        """Fuegt Titel, Entwickler, Zeitraum hinzu."""
        pdf.set_y(10)
        pdf.set_x(55)
        pdf.set_font(*self._font("B", 16))
        pdf.cell(0, 10, t("export.title"), new_x="LMARGIN", new_y="NEXT")

        pdf.ln(4)
        pdf.set_font(*self._font("B", 10))
        pdf.cell(30, 6, f"{t('export.developer')}:", new_x="END")
        pdf.set_font(*self._font("", 10))
        pdf.cell(0, 6, ts.developer, new_x="LMARGIN", new_y="NEXT")

        pdf.set_font(*self._font("B", 10))
        pdf.cell(30, 6, f"{t('export.period')}:", new_x="END")
        pdf.set_font(*self._font("", 10))
        date_range = f"{ts.date_from:%d.%m.%Y} - {ts.date_to:%d.%m.%Y}"
        pdf.cell(80, 6, date_range, new_x="END")

        pdf.set_font(*self._font("B", 10))
        pdf.cell(25, 6, f"{t('export.total')} (h):", new_x="END")
        pdf.cell(20, 6, f"{ts.total_hours:.2f}", new_x="LMARGIN", new_y="NEXT")

        if target_hours > 0:
            pdf.set_font(*self._font("", 9))
            pdf.set_x(145)
            diff = ts.work_hours - target_hours
            diff_sign = "+" if diff >= 0 else ""
            pdf.cell(
                0,
                5,
                f"{t('export.target')}: {target_hours:.0f}h  |  {t('export.difference')}: {diff_sign}{diff:.2f}h",
                new_x="LMARGIN",
                new_y="NEXT",
            )

        pdf.ln(4)

    def _add_table(
        self,
        pdf: FPDF,
        ts: Timesheet,
        missing_days: list[tuple[date, str]],
    ) -> None:
        """Fuegt die Daten-Tabelle hinzu."""
        self._add_table_header(pdf)

        day_map = {day.date: day for day in ts.days}
        gap_map = dict(missing_days)
        all_dates = sorted(set(day_map.keys()) | set(gap_map.keys()))

        pdf.set_font(*self._font("", 8))
        row_height = 5.5
        table_width = sum(self._widths)

        for d in all_dates:
            if d in gap_map and d not in day_map:
                self._break_if_needed(pdf, row_height)

                reason = gap_map[d]
                is_holiday = "—" not in reason

                y_pos = pdf.get_y()
                pdf.set_draw_color(180, 180, 180)
                pdf.line(10, y_pos, 10 + table_width, y_pos)

                if is_holiday:
                    pdf.set_text_color(150, 150, 150)
                else:
                    pdf.set_text_color(200, 0, 0)

                self._write_row(pdf, row_height, self._gap_values(d, reason))
                pdf.set_text_color(0, 0, 0)
                continue

            if d not in day_map:
                continue

            day = day_map[d]
            needed_height = row_height * len(day.entries) + 2
            self._break_if_needed(pdf, needed_height)

            for i, entry in enumerate(day.entries):
                is_first = i == 0
                # Ein Tag, der laenger ist als eine Seite, bricht je Zeile um.
                self._break_if_needed(pdf, row_height)

                if is_first:
                    y_pos = pdf.get_y()
                    pdf.set_draw_color(0, 0, 0)
                    pdf.line(10, y_pos, 10 + table_width, y_pos)

                mark = entry.manual and self._mark_manual
                if mark:
                    pdf.set_text_color(*self._manual_rgb)
                    pdf.set_font(*self._font("B", 8))

                self._write_row(
                    pdf,
                    row_height,
                    self._entry_values(entry, day, is_first),
                    bold_last=is_first,
                )

                if mark:
                    pdf.set_text_color(0, 0, 0)
                    pdf.set_font(*self._font("", 8))

    def _break_if_needed(self, pdf: FPDF, height: float) -> None:
        """Beginnt eine neue Seite samt Tabellenkopf, wenn die Hoehe nicht mehr passt."""
        if pdf.get_y() + height <= _PAGE_BOTTOM:
            return
        pdf.add_page()
        self._add_table_header(pdf)
        pdf.set_font(*self._font("", 8))

    def _gap_values(self, d: date, reason: str) -> list[str]:
        """Zellwerte einer Luecken-/Feiertagszeile fuer die aktiven Spalten."""
        return gap_values(self._columns, d, reason)

    def _entry_values(self, entry: WorklogEntry, day: TimesheetDay, is_first: bool) -> list[str]:
        """Zellwerte eines Worklog-Eintrags fuer die aktiven Spalten."""
        return entry_values(self._columns, entry, day, is_first, self._default_customer, self._category_labels)

    @staticmethod
    def _hex_to_rgb(value: str) -> tuple[int, int, int]:
        """Wandelt RRGGBB in ein RGB-Tripel; Fallback Rot bei ungueltiger Eingabe."""
        raw = (value or "").strip().lstrip("#")
        if len(raw) != 6:
            return (255, 0, 0)
        try:
            return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))
        except ValueError:
            return (255, 0, 0)

    def _add_table_header(self, pdf: FPDF) -> None:
        """Zeichnet die Header-Zeile der Tabelle."""
        pdf.set_font(*self._font("B", 8))
        pdf.set_fill_color(200, 200, 200)
        pdf.set_draw_color(180, 180, 180)

        left = pdf.l_margin
        y = pdf.get_y()
        x = left
        for column, width in zip(self._columns, self._widths, strict=False):
            pdf.set_xy(x, y)
            align = "R" if column.key in self._right_aligned else "L"
            pdf.cell(width, 6, f" {heading(column)}", border=1, fill=True, align=align)
            x += width
        pdf.set_xy(left, y + 6)

    def _add_footer(self, pdf: FPDF) -> None:
        """Fuegt die Unterschriftszeile hinzu."""
        pdf.ln(10)
        y_pos = pdf.get_y()

        pdf.set_draw_color(0, 0, 0)
        pdf.line(55, y_pos, 250, y_pos)

        pdf.set_font(*self._font("", 9))
        pdf.set_x(55)
        pdf.cell(40, 6, t("export.confirmed"), new_x="END")
        pdf.cell(0, 6, t("export.signature"), new_x="LMARGIN", new_y="NEXT")

    def _write_row(
        self,
        pdf: FPDF,
        row_height: float,
        values: list[str],
        bold_last: bool = False,
    ) -> None:
        """Schreibt eine Zeile mit absoluten X-Positionen pro Spalte."""
        left = pdf.l_margin
        y = pdf.get_y()

        pdf.set_draw_color(220, 220, 220)

        x = left
        for i, (width, val) in enumerate(zip(self._widths, values, strict=False)):
            pdf.set_xy(x, y)

            is_right = self._columns[i].key in self._right_aligned
            is_last_col = i == len(self._widths) - 1

            # Text kuerzen bis er in die Spalte passt
            max_w = width - 3
            while val and pdf.get_string_width(val) > max_w:
                val = val[:-1]
                if not val:
                    break
                val_display = val + _ELLIPSIS
            else:
                val_display = val

            if is_last_col and bold_last and val_display:
                pdf.set_font(*self._font("B", 8))

            align = "R" if is_right else "L"
            pdf.cell(width, row_height, val_display, border="LR", align=align)

            if is_last_col and bold_last:
                pdf.set_font(*self._font("", 8))

            x += width

        pdf.set_xy(left, y + row_height)
