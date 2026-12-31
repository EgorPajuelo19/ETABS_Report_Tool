"""
# widgets.py
Custom premium widgets for the ETABS Report Tool UI.
Reusable components: StyledCard, StatusBadge, SectionHeader, InfoBanner.
"""
from PyQt6.QtWidgets import (
    QFrame, QLabel, QVBoxLayout, QHBoxLayout, QWidget,
    QPushButton, QGraphicsDropShadowEffect, QSizePolicy
)
from PyQt6.QtCore import Qt, QPropertyAnimation, QEasingCurve, pyqtProperty
from PyQt6.QtGui import QFont, QColor


class StyledCard(QFrame):
    """
    A premium card widget with header (icon + title) and content area.
    Replaces QGroupBox for a more visually appealing grouping.
    """
    def __init__(self, title: str, icon: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("styled_card")
        self.setFrameShape(QFrame.Shape.NoFrame)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── Header ──
        header = QFrame()
        header.setObjectName("card_header")
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 8, 14, 8)
        header_layout.setSpacing(8)

        if icon:
            icon_label = QLabel(icon)
            icon_label.setObjectName("card_icon")
            header_layout.addWidget(icon_label)

        title_label = QLabel(title)
        title_label.setObjectName("card_title")
        header_layout.addWidget(title_label)
        header_layout.addStretch()

        main_layout.addWidget(header, 0)

        # ── Content area ──
        self.content_widget = QWidget()
        self.content_widget.setObjectName("card_content")
        self.content_widget.setStyleSheet("QWidget#card_content { background: transparent; }")
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(14, 10, 14, 10)
        self.content_layout.setSpacing(6)

        main_layout.addWidget(self.content_widget, 1)

    def get_content_layout(self):
        """Returns the layout inside the card for adding child widgets."""
        return self.content_layout

    def add_form_layout(self, form_layout):
        """Convenience to add a QFormLayout directly."""
        self.content_layout.addLayout(form_layout)

    def add_widget(self, widget):
        """Add a widget to the card content area."""
        self.content_layout.addWidget(widget)


class StatusBadge(QLabel):
    """
    Pill-shaped status indicator with color states:
    'connected', 'disconnected', 'warning', 'info', 'neutral'.
    """
    STATES = {
        "connected": {
            "bg": "#0d1117", "color": "#3fb950", "border": "#238636",
            "text": "CONECTADO"
        },
        "disconnected": {
            "bg": "#0d1117", "color": "#f85149", "border": "#da3633",
            "text": "DESCONECTADO"
        },
        "warning": {
            "bg": "#0d1117", "color": "#d29922", "border": "#bb8009",
            "text": "ADVERTENCIA"
        },
        "info": {
            "bg": "#0d1117", "color": "#58a6ff", "border": "#388bfd",
            "text": "INFO"
        },
        "neutral": {
            "bg": "#21262d", "color": "#8b949e", "border": "#30363d",
            "text": "--"
        },
    }

    def __init__(self, initial_state: str = "disconnected", parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(28)
        self.setMinimumWidth(120)
        self.set_state(initial_state)

    def set_state(self, state: str, custom_text: str = None):
        """Update the badge state and styling."""
        config = self.STATES.get(state, self.STATES["neutral"])
        text = custom_text if custom_text else config["text"]
        self.setText(text)
        self.setStyleSheet(
            f"background-color: {config['bg']}; "
            f"color: {config['color']}; "
            f"border: 1px solid {config['border']}; "
            f"border-radius: 14px; "
            f"padding: 4px 16px; "
            f"font-weight: bold; "
            f"font-size: 10px;"
        )


class SectionHeader(QLabel):
    """
    Styled section header with decorative accent underline.
    Used inside cards or at the top of sections.
    """
    def __init__(self, text: str, icon: str = "", parent=None):
        display = f"{icon}  {text}" if icon else text
        super().__init__(display, parent)
        self.setObjectName("section_header")
        self.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))


class InfoBanner(QLabel):
    """
    Information banner showing normative criteria.
    Blue-themed with left accent border.
    """
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("criteria_banner")
        self.setWordWrap(True)


class SummaryItem(QWidget):
    """
    A compact vertical item showing a label + value for the bottom summary bar.
    """
    def __init__(self, label: str, initial_value: str = "—", parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl = QLabel(label)
        self.lbl.setObjectName("summary_label")
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.val = QLabel(initial_value)
        self.val.setObjectName("summary_value")
        self.val.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self.lbl)
        layout.addWidget(self.val)

    def set_value(self, value: str):
        self.val.setText(value)

    def set_color(self, color: str):
        self.val.setStyleSheet(
            f"color: {color}; font-size: 14px; font-weight: bold; "
            f"font-family: 'Cascadia Code', 'Consolas', monospace; "
            f"background: transparent;"
        )


class SummaryDivider(QFrame):
    """Thin vertical divider for the summary bar."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("summary_divider")
        self.setFrameShape(QFrame.Shape.VLine)
        self.setFixedWidth(1)
        self.setStyleSheet("background-color: #e2e8f0; max-width: 1px;")
