"""
# pdf_exporter.py
Conversión robusta DOCX -> PDF usando Microsoft Word COM aislado (DispatchEx)
y renderizado de páginas PDF a PNG con PyMuPDF (fitz) cuando está disponible.
"""
import os
from typing import List, Tuple

from utils.atomic_io import atomic_target


class PdfExporter:
    """Exporta archivos .docx a .pdf y opcionalmente renderiza páginas."""

    @staticmethod
    def convert_docx_to_pdf(docx_path: str, pdf_path: str) -> Tuple[bool, str]:
        """
        Convierte `docx_path` a `pdf_path` utilizando una instancia aislada de MS Word.
        Garantiza cierre de documento, aplicación y COM en finally.
        """
        docx_abs = os.path.abspath(docx_path)
        pdf_abs = os.path.abspath(pdf_path)

        if not os.path.isfile(docx_abs):
            return False, f"No se encontró el archivo Word origen: {docx_abs}"

        parent = os.path.dirname(pdf_abs)
        if parent:
            os.makedirs(parent, exist_ok=True)

        try:
            import pythoncom
            import win32com.client
        except ImportError as e:
            return False, f"Módulos COM de Windows no disponibles: {e}"

        word = None
        doc = None
        coinit_done = False
        try:
            pythoncom.CoInitialize()
            coinit_done = True
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0
            doc = word.Documents.Open(docx_abs, ReadOnly=True)
            with atomic_target(pdf_abs) as tmp:
                doc.SaveAs(tmp, FileFormat=17)  # wdFormatPDF
                with open(tmp, "rb") as f:
                    if f.read(5) != b"%PDF-":
                        raise ValueError("Word no generó un PDF válido.")
        except PermissionError:
            return False, f"Cierre el archivo antes de sobrescribir:\n{pdf_abs}"
        except Exception as e:
            return False, f"No se pudo convertir a PDF mediante Microsoft Word: {e}"
        finally:
            if doc is not None:
                try:
                    doc.Close(False)
                except Exception:
                    pass
            if word is not None:
                try:
                    word.Quit()
                except Exception:
                    pass
            if coinit_done:
                try:
                    pythoncom.CoUninitialize()
                except Exception:
                    pass

        return True, pdf_abs

    @staticmethod
    def render_pdf_pages(pdf_path: str, dpi: int = 120) -> List[bytes]:
        """Renderiza cada página de un PDF a bytes PNG usando PyMuPDF (fitz)."""
        import fitz

        pages: List[bytes] = []
        with fitz.open(pdf_path) as doc:
            for page in doc:
                pix = page.get_pixmap(dpi=dpi, alpha=False)
                pages.append(pix.tobytes("png"))
        return pages
