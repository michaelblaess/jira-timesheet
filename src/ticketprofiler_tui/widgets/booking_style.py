"""Darstellung von Buchungsarten in Tabelle, Kalender und Statusleiste."""

from __future__ import annotations

import contextlib

from textual.widget import Widget

from ticketprofiler_tui.i18n import format_number, t
from ticketprofiler_tui.models.booking_category import BookingCategory, format_percent

# Rueckfall, wenn weder die Art noch das Theme eine Farbe liefern.
_FALLBACK_COLOR = "magenta"


def category_color(widget: Widget, category: BookingCategory) -> str:
    """Kennfarbe einer Buchungsart als Rich-Farbe.

    Eine eigene Farbe der Art gewinnt. Sonst die Sekundaerfarbe des Themes -
    nicht die Warnfarbe, die steht schon fuer Mehrarbeit.

    Args:
        widget: Widget, ueber das das aktuelle Theme erreichbar ist.
        category: Die Buchungsart.

    Returns:
        Farbe fuer einen Rich-Style.
    """
    if category.color:
        return f"#{category.color.lstrip('#')}"
    with contextlib.suppress(Exception):
        secondary = widget.app.current_theme.secondary
        if secondary:
            return str(secondary)
    return _FALLBACK_COLOR


def compact_hours(value: float) -> str:
    """Stunden ohne ueberfluessige Nachkommastellen fuer enge Kacheln (8 -> "8h", 12.5 -> "12,5h")."""
    return f"{round(value, 2):g}h".replace(".", ",")


def category_tag(category: BookingCategory, booked: float) -> str:
    """Kurzes Kennzeichen eines Eintrags: Name, Faktor und tatsaechliche Zeit.

    Args:
        category: Die Buchungsart.
        booked: In Jira gebuchte Stunden des Eintrags.

    Returns:
        Zum Beispiel "Rufbereitschaft (25 %, 8,00h)".
    """
    return t(
        "booking.tag",
        label=category.label,
        percent=format_percent(category.factor),
        hours=format_number(category.actual_hours(booked)),
    )
