"""
# cover_layout.py
Maquetación única de la portada '4. Personalizada'.

`compute_cover_layout` calcula en puntos (1/72") la posición de cada elemento. La vista
previa dibuja esas posiciones y el .docx usa las mismas alturas, saltos de línea y
espacios, de modo que ambos resultados coinciden.
"""
from dataclasses import dataclass, field
from functools import lru_cache
import os
from typing import List, Optional, Tuple

from PIL import Image, ImageFont

from config.report_config import CoverConfig, CoverTextBlock
from report.cover_icons import icon_path, icon_problem, render_icon
from report.image_utils import resolve_image_path

CM = 72.0 / 2.54
PAGE_W, PAGE_H = 21.0 * CM, 29.7 * CM
MARGIN = 2.0 * CM
CONTENT_W = PAGE_W - 2 * MARGIN
CONTENT_H = PAGE_H - 2 * MARGIN

LEADING = 1.22          # interlínea natural de Calibri
ICON_LEADING = 1.45     # línea con ícono: el ícono se apoya en la línea base
ICON_SIZE = 1.10        # altura del ícono respecto al tamaño de letra
ICON_GAP = 0.45         # separación ícono-texto respecto al tamaño de letra
BASELINE = 0.80         # posición de la línea base dentro de una línea exacta
DIVIDER_H = 18.0        # línea separadora: 6 de línea + 1 + 3 de borde + 8 de espacio
SPACER_H = 6.0
BAR_GAP = 10.0
TAIL_H = 10.0           # reserva para el párrafo con el salto de página
IMAGE_EXTRA = 1.5       # línea de 1 pt que acompaña a toda imagen en línea
MIN_STRUCT_H = 4.0 * CM
LOGO_GAP = 8.0


@dataclass
class PlacedImage:
    path: str
    x: float
    y: float
    w: float
    h: float


@dataclass
class PlacedBlock:
    block: CoverTextBlock
    y: float
    height: float
    lines: List[str] = field(default_factory=list)
    line_height: float = 0.0
    icon_h: float = 0.0
    icon_w: float = 0.0
    image: Optional[PlacedImage] = None


@dataclass
class CoverLayout:
    header_h: float = 0.0
    logos: List[Tuple[str, PlacedImage]] = field(default_factory=list)   # (alineación, imagen)
    divider_y: Optional[float] = None
    body_y: float = 0.0
    body_h: float = 0.0
    bar_w: float = 0.0
    text_x: float = 0.0
    text_w: float = 0.0
    top: List[PlacedBlock] = field(default_factory=list)
    bottom: List[PlacedBlock] = field(default_factory=list)
    structure: Optional[PlacedImage] = None
    gap: float = 0.0
    warnings: List[str] = field(default_factory=list)
    overflow: bool = False


def _fonts_dir() -> str:
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


@lru_cache(maxsize=256)
def cover_font(size_px: int, bold: bool = False, italic: bool = False):
    """Calibri, la misma fuente del .docx, con alternativas si no está instalada."""
    suffix = {(False, False): "", (True, False): "b", (False, True): "i", (True, True): "z"}[(bold, italic)]
    arial = {"": "arial.ttf", "b": "arialbd.ttf", "i": "ariali.ttf", "z": "arialbi.ttf"}[suffix]
    for name in (f"calibri{suffix}.ttf", arial):
        path = os.path.join(_fonts_dir(), name)
        if os.path.isfile(path):
            return ImageFont.truetype(path, size_px)
    return ImageFont.load_default(size_px)


def text_width(text: str, block: CoverTextBlock) -> float:
    """Ancho en puntos (medido a 10x para no acumular redondeos)."""
    return cover_font(int(block.font_size) * 10, block.bold, block.italic).getlength(text) / 10.0


def wrap_text(text: str, block: CoverTextBlock, width: float) -> List[str]:
    """Divide el texto en líneas; corta palabras solo si no caben en una línea completa."""
    limit = width * 0.985
    lines: List[str] = []
    for raw in text.splitlines():
        cur = ""
        for word in raw.split():
            trial = f"{cur} {word}" if cur else word
            if text_width(trial, block) <= limit:
                cur = trial
                continue
            if cur:
                lines.append(cur)
            while text_width(word, block) > limit and len(word) > 1:
                n = len(word) - 1
                while n > 1 and text_width(word[:n], block) > limit:
                    n -= 1
                lines.append(word[:n])
                word = word[n:]
            cur = word
        lines.append(cur)
    return lines


def _fit(path: str, max_w: float, max_h: float) -> Optional[Tuple[float, float]]:
    try:
        with Image.open(path) as img:
            w, h = img.size
            if img.getexif().get(0x0112) in (5, 6, 7, 8):
                w, h = h, w
    except Exception:
        return None
    k = min(max_w / w, max_h / h)
    return w * k, h * k


def _aligned_x(align: str, x: float, width: float, w: float) -> float:
    if align == "left":
        return x
    if align == "right":
        return x + width - w
    return x + (width - w) / 2


def _measure_block(blk: CoverTextBlock, text: str, width: float, warnings: List[str]) -> Optional[PlacedBlock]:
    if blk.kind == "image":
        path = resolve_image_path(blk.image_path)
        size = _fit(path, width, blk.image_height_cm * CM) if path else None
        if size is None:
            warnings.append(f"Imagen de portada no encontrada o ilegible: {blk.image_path or '(sin archivo)'}")
            return None
        return PlacedBlock(blk, 0.0, size[1] + IMAGE_EXTRA + blk.space_after,
                           image=PlacedImage(path, 0.0, 0.0, *size))

    text = text.strip()
    if not text:
        return None
    if blk.uppercase:
        text = text.upper()
    placed = PlacedBlock(blk, 0.0, 0.0)
    leading = LEADING
    if blk.icon:
        icon_h = blk.font_size * ICON_SIZE
        problem = icon_problem(blk.icon, icon_h)
        if problem:
            warnings.append(problem)
        img = render_icon(blk.icon, 64, "#000000") if icon_path(blk.icon) else None
        if img is not None:
            placed.icon_h = icon_h
            placed.icon_w = icon_h * img.width / img.height
            leading = ICON_LEADING
    indent = placed.icon_w + blk.font_size * ICON_GAP if placed.icon_h else 0.0
    placed.lines = wrap_text(text, blk, width - indent)
    placed.line_height = round(blk.font_size * leading, 1)
    placed.height = placed.line_height * len(placed.lines) + blk.space_after
    return placed


def compute_cover_layout(cover: CoverConfig, resolve_text, structure_path: str) -> CoverLayout:
    """
    Calcula la portada. `resolve_text(str) -> str` reemplaza los tokens {project}, {date}, etc.
    La imagen 3D se reduce lo necesario para que la portada quepa en una página.
    """
    lay = CoverLayout()

    # 1) Logos
    logos = []
    for show, path, align, scale, label in (
        (cover.show_primary_logo, cover.primary_logo_path, cover.primary_logo_align, cover.primary_logo_scale, "principal"),
        (cover.show_secondary_logo, cover.secondary_logo_path, cover.secondary_logo_align, cover.secondary_logo_scale, "secundario"),
    ):
        if not show or not path:
            continue
        resolved = resolve_image_path(path)
        size = _fit(resolved, min(5.4, 3.2 * scale) * CM, min(3.8, 2.1 * scale) * CM) if resolved else None
        if size is None:
            lay.warnings.append(f"No se encontró o no se pudo leer el logo {label}: {path}")
            continue
        logos.append((align, PlacedImage(resolved, 0.0, 0.0, *size)))
    lay.header_h = max((img.h for _, img in logos), default=0.0)
    if logos:
        lay.header_h += 2.0
    for align in ("left", "center", "right"):
        group = [img for a, img in logos if a == align]
        total = sum(i.w for i in group) + LOGO_GAP * max(0, len(group) - 1)
        x = _aligned_x(align, MARGIN, CONTENT_W, total)
        tallest = max((i.h for i in group), default=0.0)
        for img in group:
            # Varios logos en la misma posición comparten línea base, como en Word
            img.x, img.y = x, MARGIN + (lay.header_h + tallest) / 2 - img.h
            x += img.w + LOGO_GAP
            lay.logos.append((align, img))

    # 2) Separador, barra lateral y área de texto
    y = MARGIN + lay.header_h
    if cover.show_divider_line:
        lay.divider_y = y + 8.5
        y += DIVIDER_H
    else:
        y += SPACER_H
    lay.body_y = y
    lay.body_h = MARGIN + CONTENT_H - TAIL_H - y
    if cover.show_sidebar_bar:
        lay.bar_w = float(cover.sidebar_width_pt)
    offset = lay.bar_w + BAR_GAP if lay.bar_w else 0.0
    lay.text_x, lay.text_w = MARGIN + offset, CONTENT_W - offset

    # 3) Bloques
    for blk in cover.custom_blocks:
        placed = _measure_block(blk, resolve_text(blk.text), lay.text_w, lay.warnings)
        if placed is not None:
            (lay.top if blk.zone == "top" else lay.bottom).append(placed)
    top_h, bot_h = sum(p.height for p in lay.top), sum(p.height for p in lay.bottom)

    # 4) Edificio 3D en el espacio restante
    free = lay.body_h - top_h - bot_h - IMAGE_EXTRA
    scale = cover.structure_scale
    size = _fit(structure_path, min(lay.text_w, 13.8 * CM * scale), max(min(10.6 * CM * scale, free), MIN_STRUCT_H))
    if size is None:
        size = (0.0, 0.0)
        lay.warnings.append(f"No se pudo leer la imagen 3D de la portada: {structure_path}")
    if size[1] > free + 0.5:
        lay.overflow = True
        lay.warnings.append(
            "La portada no cabe en una página: quite líneas o reduzca tamaños de letra, imágenes o espacios."
        )
    lay.gap = max(0.0, (free - size[1]) / 2)

    # 5) Posiciones finales
    y = lay.body_y
    for p in lay.top:
        p.y = y
        y += p.height
    y += lay.gap
    lay.structure = PlacedImage(
        structure_path, _aligned_x(cover.structure_align, lay.text_x, lay.text_w, size[0]), y, *size
    )
    y += size[1] + IMAGE_EXTRA + lay.gap
    for p in lay.bottom:
        p.y = y
        y += p.height
    for p in lay.top + lay.bottom:
        if p.image is not None:
            p.image.x = _aligned_x(p.block.align, lay.text_x, lay.text_w, p.image.w)
            p.image.y = p.y
    return lay
