"""Shared accessible Qt Widgets styling."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet("""
        QWidget { color: #172b4d; font-size: 11pt; }
        QMainWindow, QDialog { background: #f4f6fa; }
        QPushButton {
            background: #1769aa; color: white; border: 0; border-radius: 5px;
            min-height: 44px; padding: 6px 16px; font-weight: 600;
        }
        QPushButton:hover { background: #12558b; }
        QPushButton:disabled { background: #9aa9b8; color: #f4f6fa; }
        QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {
            background: white; border: 1px solid #aab6c3; border-radius: 4px;
            min-height: 34px; padding: 3px 6px;
        }
        QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {
            border: 2px solid #1769aa;
        }
        QSlider::groove:horizontal { height: 6px; background: #c9d3de; }
        QSlider::handle:horizontal { width: 18px; margin: -7px 0; border-radius: 9px; background: #1769aa; }
    """)
