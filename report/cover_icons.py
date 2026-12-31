"""
# cover_icons.py
Íconos de portada: SVG incluidos en `report/icons/` o archivos SVG/PNG del usuario.

Los SVG se recolorean con el color del bloque. En el .docx se incrustan como vector
(Word 2016+) junto a un PNG de 600 ppp que usan las versiones anteriores y otros visores.
"""
from functools import lru_cache
from io import BytesIO
import os
import re
from typing import Optional

from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Pt
from PIL import Image

from report.image_utils import resolve_image_path

ICONS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
ICON_LABELS = {
    "norma": "Norma",
    "proyecto": "Proyecto",
    "ubicacion": "Ubicación",
    "fecha": "Fecha",
    "codigo": "Código",
    "ingeniero": "Ingeniero",
    "cliente": "Cliente",
}
PRINT_DPI = 600
MIN_PNG_DPI = 200

_SVG_EXT = (
    '<a:extLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
    '<a:ext uri="{96DAC541-7B7A-43D3-8B79-37D633B846F1}">'
    '<asvg:svgBlip xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:embed="%s"/>'
    "</a:ext></a:extLst>"
)


def icon_path(spec: str) -> Optional[str]:
    """Ruta del ícono: nombre incluido en la app o archivo del usuario. None si no existe."""
    spec = str(spec or "").strip()
    if not spec:
        return None
    if spec in ICON_LABELS:
        return os.path.join(ICONS_DIR, f"{spec}.svg")
    return resolve_image_path(spec)


def _is_svg(path: str) -> bool:
    return path.lower().endswith(".svg")


@lru_cache(maxsize=64)
def _svg_bytes(path: str, color_hex: str, builtin: bool) -> bytes:
    with open(path, "r", encoding="utf-8") as f:
        svg = f.read()
    if builtin:
        svg = re.sub(r'fill="#000000"', f'fill="{color_hex}"', svg, count=1)
    return svg.encode("utf-8")


@lru_cache(maxsize=128)
def _render_svg(svg: bytes, height_px: int) -> Image.Image:
    from PyQt6.QtCore import QByteArray, QRectF, Qt
    from PyQt6.QtGui import QImage, QPainter
    from PyQt6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(QByteArray(svg))
    if not renderer.isValid():
        raise ValueError("El archivo SVG no es válido.")
    size = renderer.defaultSize()
    width_px = max(1, round(height_px * size.width() / max(1, size.height())))
    img = QImage(width_px, height_px, QImage.Format.Format_RGBA8888)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, width_px, height_px))
    painter.end()
    bits = img.constBits()
    bits.setsize(img.sizeInBytes())
    return Image.frombuffer("RGBA", (width_px, height_px), bytes(bits), "raw", "RGBA", img.bytesPerLine(), 1)


def render_icon(spec: str, height_px: int, color_hex: str) -> Optional[Image.Image]:
    """Ícono RGBA con la altura pedida, o None si no se puede leer."""
    path = icon_path(spec)
    if not path:
        return None
    height_px = max(1, int(height_px))
    try:
        if _is_svg(path):
            return _render_svg(_svg_bytes(path, color_hex, spec in ICON_LABELS), height_px)
        with Image.open(path) as raw:
            img = raw.convert("RGBA")
        width_px = max(1, round(img.width * height_px / img.height))
        return img.resize((width_px, height_px), Image.Resampling.LANCZOS)
    except Exception as e:
        print(f"[WARN] No se pudo leer el ícono '{spec}': {e}")
        return None


def icon_problem(spec: str, height_pt: float) -> str:
    """Motivo por el que un ícono saldría mal impreso; '' si está bien."""
    if not str(spec or "").strip():
        return ""
    path = icon_path(spec)
    if not path:
        return f"No se encontró el ícono: {spec}"
    if _is_svg(path):
        return "" if render_icon(spec, 32, "#000000") is not None else f"SVG no válido: {path}"
    try:
        with Image.open(path) as img:
            dpi = img.height / (height_pt / 72.0)
    except Exception as e:
        return f"No se pudo leer el ícono {path}: {e}"
    if dpi < MIN_PNG_DPI:
        return (
            f"El ícono {os.path.basename(path)} tiene baja resolución ({dpi:.0f} ppp al tamaño usado). "
            "Use un SVG o un PNG más grande."
        )
    return ""


def add_icon_to_run(run, spec: str, height_pt: float, color_hex: str) -> bool:
    """Inserta el ícono en el .docx: PNG a 600 ppp y, si la fuente es SVG, también el vector."""
    path = icon_path(spec)
    img = render_icon(spec, round(height_pt / 72.0 * PRINT_DPI), color_hex)
    if img is None:
        return False
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    buf.seek(0)
    shape = run.add_picture(buf, height=Pt(height_pt))
    shape._inline.docPr.set("descr", f"Ícono: {ICON_LABELS.get(spec, os.path.basename(path))}")

    if _is_svg(path):
        part = run.part
        n = 1 + sum(1 for r in part.rels.values()
                    if not r.is_external and str(r.target_part.partname).endswith(".svg"))
        svg_part = Part(
            PackURI(f"/word/media/cover_icon{n}.svg"), "image/svg+xml",
            _svg_bytes(path, color_hex, spec in ICON_LABELS), part.package,
        )
        blip = shape._inline.graphic.graphicData.pic.blipFill.find(qn("a:blip"))
        blip.append(parse_xml(_SVG_EXT % part.relate_to(svg_part, RT.IMAGE)))
    return True
