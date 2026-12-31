"""
# main.py
# Punto de entrada de la aplicación — ETABS Report Tool v4.0 Premium UI.
"""
import sys
from PyQt6.QtWidgets import QApplication, QDialog
from PyQt6.QtGui import QFont, QIcon, QPalette, QColor
from PyQt6.QtCore import Qt
from gui.main_window import MainWindow
from gui.welcome_dialog import LOGO_PATH, WelcomeDialog


def _set_taskbar_id():
    """Windows agrupa la ventana con su propio ícono y no con el de Python."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("egor.etabsreporttool.app.4")
    except Exception:
        pass


def main():
    _set_taskbar_id()
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(LOGO_PATH))

    # Estilo Fusion para apariencia profesional multiplataforma
    app.setStyle('Fusion')

    # Global font
    app.setFont(QFont("Segoe UI", 10))

    # Dark palette for Fusion — full dark mode
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#0d1117"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#e6edf3"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0d1117"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#161b22"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#e6edf3"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#21262d"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#e6edf3"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#58a6ff"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1c2128"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#e6edf3"))
    app.setPalette(palette)

    if WelcomeDialog().exec() != QDialog.DialogCode.Accepted:
        sys.exit(0)

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == '__main__':
    main()
