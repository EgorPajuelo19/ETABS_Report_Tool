"""
# welcome_dialog.py
Pantalla de bienvenida: logo y nombre del programa, datos del desarrollador y botón de inicio.
"""
import os

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QPixmap
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from config.normativa_e030 import NORMA_LABEL

_ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
LOGO_PATH = os.path.join(_ASSETS_DIR, "logo.png")
DEVELOPER_PATH = os.path.join(_ASSETS_DIR, "developer.png")

LINKS = (
    ("LinkedIn", "https://www.linkedin.com/in/egor-lelis-pajuelo-solis-81a3b4332"),
    ("GitHub", "https://github.com/EgorPajuelo19"),
)


def _label(text, size, color="#ffffff", bold=False, extra=""):
    lbl = QLabel(text)
    lbl.setFont(QFont("Segoe UI", size, QFont.Weight.Bold if bold else QFont.Weight.Normal))
    lbl.setStyleSheet(f"color: {color}; {extra}")
    return lbl


def _image(path, size, style, fallback):
    """Imagen escalada dentro de un marco; si el archivo falta, muestra `fallback`."""
    lbl = QLabel(fallback)
    lbl.setFixedSize(size, size)
    lbl.setStyleSheet(f"QLabel {{ background-color: #2d2d2d; color: #ffffff; {style} }}")
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    pixmap = QPixmap(path)
    if not pixmap.isNull():
        ratio = lbl.devicePixelRatioF()
        side = round((size - 6) * ratio)  # deja libre el borde del marco
        pixmap = pixmap.scaled(
            side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        pixmap.setDevicePixelRatio(ratio)
        lbl.setPixmap(pixmap)
    return lbl


class WelcomeDialog(QDialog):
    """Se acepta con "Iniciar Programa" (o Enter) y se rechaza con Esc."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ETABS Report Tool")
        self.setFixedSize(650, 420)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)  # esquinas redondeadas

        container = QFrame()
        container.setObjectName("WelcomeContainer")
        container.setStyleSheet(
            "#WelcomeContainer { background-color: #1e1e1e; border: 1px solid #4d4d4d; border-radius: 12px; }"
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(container)

        lay = QVBoxLayout(container)
        lay.setContentsMargins(40, 40, 40, 30)
        lay.setSpacing(25)
        lay.addLayout(self._row(
            _image(LOGO_PATH, 90, "border-radius: 12px; border: 2px solid #555555;", "LOGO"), 5,
            _label("ETABS REPORT TOOL", 16, bold=True),
            _label(f"Espectro, verificación y memoria de cálculo\nNorma {NORMA_LABEL}", 12, "#b3b3b3"),
        ))

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background-color: #3d3d3d;")
        lay.addWidget(line)

        lay.addLayout(self._row(
            _image(DEVELOPER_PATH, 120, "border-radius: 60px; border: 1px solid #4d4d4d;", "FOTO"), 4,
            _label("Desarrollado por:", 10, "#0098ff", bold=True, extra="letter-spacing: 1px;"),
            _label("EGOR LELIS PAJUELO SOLIS", 14, bold=True),
            _label("Bachiller en Ingeniería Civil\nUniversidad Nacional de Barranca", 11, "#cccccc"),
        ))
        lay.addStretch()
        lay.addLayout(self._footer())

    @staticmethod
    def _row(image, spacing, *labels):
        row = QHBoxLayout()
        row.setSpacing(25)
        row.addWidget(image)
        col = QVBoxLayout()
        col.setSpacing(spacing)
        for lbl in labels:
            col.addWidget(lbl)
        col.addStretch()
        row.addLayout(col)
        row.addStretch()
        return row

    def _footer(self):
        footer = QHBoxLayout()
        footer.setSpacing(15)
        for name, url in LINKS:
            link = QLabel(f'<a href="{url}" style="color: #4db8ff;">{name}</a>')
            link.setOpenExternalLinks(True)
            link.setStyleSheet("font-family: 'Segoe UI'; font-size: 13px;")
            footer.addWidget(link)
        footer.addStretch()

        self.btn_continue = QPushButton("Iniciar Programa")
        self.btn_continue.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_continue.setFixedSize(180, 42)
        self.btn_continue.setDefault(True)
        self.btn_continue.clicked.connect(self.accept)
        self.btn_continue.setStyleSheet("""
            QPushButton {
                background-color: #0078d4; color: white; border: 1px solid #006cbe; border-radius: 6px;
                font-family: "Segoe UI"; font-weight: bold; font-size: 14px;
            }
            QPushButton:hover { background-color: #0086f0; border: 1px solid #0078d4; }
            QPushButton:pressed { background-color: #006cbe; }
        """)
        footer.addWidget(self.btn_continue)
        return footer
