"""
# pdf_worker.py
Conversión del borrador a PDF en segundo plano para la "Vista fiel (Word)".
"""
from PyQt6.QtCore import QThread, pyqtSignal

from report.pdf_exporter import PdfExporter


class PdfPreviewWorker(QThread):
    """Convierte un .docx con Microsoft Word y emite las páginas como PNG."""
    done = pyqtSignal(str, list)   # ruta del PDF, páginas PNG (bytes)
    failed = pyqtSignal(str)

    def __init__(self, docx_path: str, pdf_path: str, dpi: int = 100, parent=None):
        super().__init__(parent)
        self._docx, self._pdf, self._dpi = docx_path, pdf_path, dpi

    def run(self):
        try:
            ok, msg = PdfExporter.convert_docx_to_pdf(self._docx, self._pdf)
            if not ok:
                self.failed.emit(msg)
                return
            self.done.emit(self._pdf, PdfExporter.render_pdf_pages(self._pdf, dpi=self._dpi))
        except Exception as e:
            self.failed.emit(f"No se pudo mostrar la vista fiel: {e}")
