"""Display choices shared by setup and settings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from PySide6.QtGui import QGuiApplication, QScreen


@dataclass(frozen=True)
class DisplayOption:
    key: str
    label: str


def display_options(screens: Iterable[QScreen] | None = None) -> tuple[DisplayOption, ...]:
    """Return stable display keys with readable names and resolutions."""
    available = tuple(QGuiApplication.screens() if screens is None else screens)
    options = []
    for index, screen in enumerate(available, 1):
        geometry = screen.geometry()
        name = screen.name().strip() or f"Display {index}"
        key = f"{name}|{geometry.x()},{geometry.y()}|{geometry.width()}x{geometry.height()}"
        options.append(DisplayOption(key, f"{name} — {geometry.width()} × {geometry.height()}"))
    return tuple(options)
