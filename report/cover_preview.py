"""
# cover_preview.py
Renderiza:
  1) Previsualización fiel de la Portada A4 (PIL.Image) para las 4 variantes
     (clasica_borde, ejecutiva_centrada, institucional_barra, personalizada),
     manteniendo SIEMPRE el edificio 3D extruido centrado.
  2) Previsualización HTML completa del borrador del reporte para QTextBrowser.
"""
import html
import os
import re
import textwrap
from typing import Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont

from config.normativa_e030 import NORMA_LABEL, NORMA_REFERENCIA
from config.report_config import CoverConfig, spanish_date_today
from report.cover_icons import render_icon
from report.cover_layout import (
    BASELINE, ICON_GAP, MARGIN, PAGE_W, compute_cover_layout, cover_font, text_width,
)
from report.image_utils import (
    _flatten_to_rgb,
    resolve_image_path,
    render_structure_placeholder,
)
from report.report_models import ReportPayload


def _hex_to_rgb(hex_color: str, fallback=(0, 51, 102)):
    try:
        h = str(hex_color).lstrip("#")
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        pass
    return fallback


def _load_font(size: int, bold: bool = False, italic: bool = False):
    """Carga fuentes reales de Windows (Segoe UI / Calibri) con fallback seguro."""
    candidates = []
    if bold and italic:
        candidates = ["seguibz.ttf", "calibriz.ttf", "arialbi.ttf"]
    elif bold:
        candidates = ["segoeuib.ttf", "calibrib.ttf", "arialbd.ttf"]
    elif italic:
        candidates = ["segoeuii.ttf", "calibrii.ttf", "ariali.ttf"]
    else:
        candidates = ["segoeui.ttf", "calibri.ttf", "arial.ttf"]

    fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for fn in candidates:
        fp = os.path.join(fonts_dir, fn)
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _paste_fit(canvas: Image.Image, path: str, box: tuple, bg_rgb=(255, 255, 255)):
    """Pega una imagen centrada dentro de (x0, y0, x1, y1) respetando relación de aspecto."""
    resolved = resolve_image_path(path)
    if not resolved:
        return False
    x0, y0, x1, y1 = box
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    try:
        with Image.open(resolved) as raw:
            rgb = _flatten_to_rgb(raw, bg_rgb=bg_rgb)
        scale = min(bw / rgb.width, bh / rgb.height)
        nw, nh = max(1, int(rgb.width * scale)), max(1, int(rgb.height * scale))
        resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
        px = x0 + (bw - nw) // 2
        py = y0 + (bh - nh) // 2
        canvas.paste(resized, (px, py))
        return True
    except Exception:
        return False


def _draw_centered_wrapped(draw: ImageDraw.ImageDraw, text: str, cx: int, y: int,
                           font, fill, max_chars: int = 44, line_gap: int = 4) -> int:
    """Dibuja texto centrado con salto de línea y retorna la Y final."""
    lines = []
    for raw_line in str(text or "").splitlines():
        wrapped = textwrap.wrap(raw_line, width=max_chars) or [""]
        lines.extend(wrapped)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((cx - tw // 2, y), line, font=font, fill=fill)
        y += th + line_gap
    return y


def _draw_left_wrapped(draw: ImageDraw.ImageDraw, text: str, x: int, y: int,
                       font, fill, max_chars: int = 44, line_gap: int = 3) -> int:
    lines = []
    for raw_line in str(text or "").splitlines():
        wrapped = textwrap.wrap(raw_line, width=max_chars) or [""]
        lines.extend(wrapped)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        th = bbox[3] - bbox[1]
        draw.text((x, y), line, font=font, fill=fill)
        y += th + line_gap
    return y


def resolve_block_text(text: str, cover: CoverConfig, metadata) -> str:
    """Resuelve placeholders `{token}` de forma segura sin fallar con llaves desconocidas."""
    project_name = getattr(metadata, "project_name", "") or "Proyecto Estructural"
    code_project = getattr(metadata, "code_project", "") or ""
    client_name = getattr(metadata, "client_name", "") or ""
    engineer_name = getattr(metadata, "engineer_name", "") or "Ing. Responsable"
    location_default = metadata.get_full_location() if hasattr(metadata, "get_full_location") else ""
    tokens = {
        "{project}": cover.subtitle.strip() or project_name,
        "{code}": code_project,
        "{client}": client_name,
        "{engineer}": cover.author_name.strip() or engineer_name,
        "{location}": cover.location_text.strip() or location_default,
        "{date}": cover.date_text.strip() or spanish_date_today(),
        "{company}": cover.company_name.strip() or cover.institution_header.strip() or engineer_name,
        "{reviewer}": cover.reviewer_name.strip(),
        "{norm}": f"NTE {NORMA_LABEL} (RM N° 183-2026-VIVIENDA)",
    }
    out = str(text or "")
    had_empty_optional = False
    optional_keys = ("{reviewer}", "{location}", "{code}", "{client}")
    for key, val in tokens.items():
        if key in out and key in optional_keys and not str(val).strip():
            had_empty_optional = True
        out = out.replace(key, str(val))
    # Evitar etiquetas huérfanas como "Revisa:" cuando el token opcional está vacío
    if had_empty_optional and out.strip().endswith(":"):
        return ""
    return out


def _resolve_block_color(color_spec: str, accent_rgb, dark_rgb, muted_rgb):
    spec = str(color_spec or "dark").strip().lower()
    if spec == "accent":
        return accent_rgb
    if spec == "muted":
        return muted_rgb
    if spec == "dark":
        return dark_rgb
    return _hex_to_rgb(spec, dark_rgb)


def _draw_custom_layout(canvas, draw, layout, cover, accent, sidebar_rgb, dark_rgb, muted_rgb):
    """Dibuja un CoverLayout (en puntos) sobre el lienzo de la vista previa."""
    k = canvas.width / PAGE_W

    def px(v):
        return int(round(v * k))

    def paste(img):
        box = (px(img.x), px(img.y), px(img.x + img.w), px(img.y + img.h))
        if box[2] > box[0] and box[3] > box[1]:
            _paste_fit(canvas, img.path, box)

    for _align, img in layout.logos:
        paste(img)
    if layout.divider_y is not None:
        draw.line((px(MARGIN), px(layout.divider_y), px(PAGE_W - MARGIN), px(layout.divider_y)),
                  fill=accent, width=max(1, px(3)))
    if layout.bar_w:
        draw.rectangle((px(MARGIN), px(layout.body_y), px(MARGIN + layout.bar_w),
                        px(layout.body_y + layout.body_h)), fill=sidebar_rgb)
    paste(layout.structure)

    for placed in layout.top + layout.bottom:
        if placed.image is not None:
            paste(placed.image)
            continue
        blk = placed.block
        rgb = _resolve_block_color(blk.color, accent, dark_rgb, muted_rgb)
        font = cover_font(max(4, int(round(blk.font_size * k))), blk.bold, blk.italic)
        gap = blk.font_size * ICON_GAP if placed.icon_h else 0.0
        for n, line in enumerate(placed.lines):
            icon_w = placed.icon_w + gap if n == 0 else 0.0
            width = text_width(line, blk) + icon_w
            x = layout.text_x
            if blk.align == "right":
                x += layout.text_w - width
            elif blk.align == "center":
                x += (layout.text_w - width) / 2
            base = placed.y + placed.line_height * (n + BASELINE)
            if n == 0 and placed.icon_h:
                icon = render_icon(blk.icon, max(4, px(placed.icon_h)), "#%02x%02x%02x" % rgb)
                if icon is not None:
                    canvas.paste(icon, (px(x), px(base - placed.icon_h)), icon)
            draw.text((px(x + icon_w), px(base)), line, font=font, fill=rgb, anchor="ls")


def _resolve_cover_texts(cover: CoverConfig, metadata) -> dict:
    project_name = getattr(metadata, "project_name", "") or "Proyecto Estructural"
    engineer_name = getattr(metadata, "engineer_name", "") or "Ing. Responsable"
    location_default = ""
    if hasattr(metadata, "get_full_location"):
        location_default = metadata.get_full_location()
    return {
        "title": cover.title.strip() or "MEMORIA DE CÁLCULO ESTRUCTURAL",
        "subtitle": cover.subtitle.strip() or project_name,
        "institution": cover.institution_header.strip() or cover.company_name.strip() or project_name,
        "company": cover.company_name.strip() or engineer_name,
        "author_label": cover.author_label.strip() or "Preparado por:",
        "author": cover.author_name.strip() or engineer_name,
        "reviewer_label": cover.reviewer_label.strip() or "Revisa:",
        "reviewer": cover.reviewer_name.strip(),
        "location": cover.location_text.strip() or location_default,
        "date": cover.date_text.strip() or spanish_date_today(),
    }


def render_cover_preview_image(
    cover: CoverConfig,
    metadata,
    width_px: int = 480,
    height_px: int = 678,
    fallback_placeholder_path: Optional[str] = None,
) -> Image.Image:
    """
    Genera una imagen PIL de la portada A4 con proporciones reales.
    Mantiene SIEMPRE la estructura 3D extruida centrada en las 4 variantes.
    """
    cover = cover.normalized()
    t = _resolve_cover_texts(cover, metadata)
    accent = _hex_to_rgb(cover.accent_color, (0, 51, 102))
    sidebar_rgb = _hex_to_rgb(cover.sidebar_color, (107, 114, 128))
    dark_text = (20, 24, 31)
    muted_text = (75, 85, 99)

    canvas = Image.new("RGB", (width_px, height_px), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    # Sutil borde de hoja
    draw.rectangle((0, 0, width_px - 1, height_px - 1), outline=(210, 216, 224), width=1)

    sx = width_px / 480.0
    sy = height_px / 678.0
    def X(v): return int(v * sx)
    def Y(v): return int(v * sy)

    f_title = _load_font(max(12, int(20 * sx)), bold=True)
    f_sub = _load_font(max(10, int(13 * sx)), bold=True)
    f_hdr = _load_font(max(8, int(9 * sx)))
    f_body = _load_font(max(9, int(10.5 * sx)))
    f_body_b = _load_font(max(9, int(10.5 * sx)), bold=True)
    f_small = _load_font(max(8, int(9 * sx)))

    # Resolver imagen 3D (usuario/ETABS -> placeholder)
    struct_path = resolve_image_path(cover.structure_image_path)
    if not struct_path:
        if fallback_placeholder_path and os.path.isfile(fallback_placeholder_path):
            struct_path = fallback_placeholder_path
        else:
            import tempfile
            tmp_ph = os.path.join(tempfile.gettempdir(), "etabs_cover_placeholder.png")
            if not os.path.isfile(tmp_ph):
                render_structure_placeholder(tmp_ph, t["subtitle"])
            struct_path = tmp_ph

    tid = cover.template_id

    # ── REF 1: CLÁSICA CON ENCABEZADO ─────────────────────────────────
    if tid == "clasica_borde":
        # Logo superior izquierdo + texto encabezado derecha
        _paste_fit(canvas, cover.primary_logo_path, (X(36), Y(26), X(116), Y(82)))
        _draw_centered_wrapped(draw, t["institution"].upper(), X(290), Y(38), f_hdr, muted_text, max_chars=44)
        # Línea horizontal separadora
        draw.line((X(34), Y(92), X(446), Y(92)), fill=accent, width=max(2, int(2.5 * sy)))
        # Título principal centrado
        _draw_centered_wrapped(draw, t["title"].upper(), X(240), Y(112), f_title, accent, max_chars=30)
        # Edificio 3D extruido centrado (pieza focal obligatoria)
        _paste_fit(canvas, struct_path, (X(56), Y(168), X(424), Y(484)))
        # Bloque inferior: PROYECTO + nombre centrado + fecha derecha
        draw.text((X(42), Y(504)), "PROYECTO:", font=f_body_b, fill=accent)
        _draw_centered_wrapped(draw, f"“{t['subtitle']}”", X(240), Y(530), f_sub, dark_text, max_chars=40)
        # Fecha / ubicación abajo a la derecha
        loc_date = f"{t['location']}  •  {t['date']}" if t["location"] else t["date"]
        bbox = draw.textbbox((0, 0), loc_date, font=f_small)
        draw.text((X(440) - (bbox[2] - bbox[0]), Y(630)), loc_date, font=f_small, fill=dark_text)
        # Autor sutil abajo a la izquierda
        draw.text((X(42), Y(630)), t["author"], font=f_small, fill=muted_text)

    # ── REF 2: EJECUTIVA CENTRADA ─────────────────────────────────────
    elif tid == "ejecutiva_centrada":
        # Logo sutil arriba izquierda
        _paste_fit(canvas, cover.primary_logo_path, (X(42), Y(34), X(190), Y(76)))
        # Jerarquía centrada limpia
        y = Y(96)
        y = _draw_centered_wrapped(draw, t["subtitle"].upper(), X(240), y, f_title, dark_text, max_chars=28)
        y += Y(10)
        if t["location"]:
            y = _draw_centered_wrapped(draw, t["location"].upper(), X(240), y, f_sub, muted_text, max_chars=34)
            y += Y(12)
        _draw_centered_wrapped(draw, t["title"].upper(), X(240), y, f_sub, accent, max_chars=34)
        # Edificio 3D extruido centrado
        _paste_fit(canvas, struct_path, (X(38), Y(240), X(442), Y(542)))
        # Bloque de autoría abajo izquierda
        y_bot = Y(590)
        draw.text((X(42), y_bot), t["author_label"], font=f_body_b, fill=dark_text)
        draw.text((X(42), y_bot + Y(18)), t["company"], font=f_body_b, fill=accent)
        draw.text((X(42), y_bot + Y(36)), f"{t['author']}  •  {t['date']}", font=f_small, fill=muted_text)

    # ── REF 3: INSTITUCIONAL CON BARRA LATERAL ────────────────────────
    elif tid == "institucional_barra":
        # Doble logo superior + encabezado institucional centrado
        _paste_fit(canvas, cover.primary_logo_path, (X(28), Y(24), X(94), Y(88)))
        if cover.secondary_logo_path:
            _paste_fit(canvas, cover.secondary_logo_path, (X(386), Y(24), X(452), Y(88)))
        _draw_centered_wrapped(draw, t["institution"].upper(), X(240), Y(34), f_body_b, accent, max_chars=32)
        # Barra lateral vertical
        draw.rectangle((X(34), Y(112), X(46), Y(610)), fill=sidebar_rgb)
        cx = X(252)
        y = Y(120)
        y = _draw_centered_wrapped(draw, t["title"].upper(), cx, y, f_sub, dark_text, max_chars=34)
        y += Y(6)
        y = _draw_centered_wrapped(draw, t["subtitle"], cx, y, f_body_b, accent, max_chars=38)
        y += Y(10)
        draw.text((cx - X(44), y), t["author_label"].upper(), font=f_small, fill=muted_text)
        y += Y(16)
        _draw_centered_wrapped(draw, t["author"], cx, y, f_body_b, dark_text, max_chars=38)
        # Edificio 3D extruido centrado
        _paste_fit(canvas, struct_path, (X(82), Y(248), X(424), Y(500)))
        # Metadatos estructurados inferiores
        y_meta = Y(518)
        if t["location"]:
            y_meta = _draw_centered_wrapped(draw, f"Ubicación: {t['location']}", cx, y_meta, f_small, dark_text, max_chars=46)
            y_meta += Y(4)
        if t["reviewer"]:
            y_meta = _draw_centered_wrapped(draw, f"{t['reviewer_label']} {t['reviewer']}", cx, y_meta, f_small, dark_text, max_chars=46)
            y_meta += Y(4)
        bbox = draw.textbbox((0, 0), t["date"], font=f_small)
        draw.text((X(444) - (bbox[2] - bbox[0]), Y(638)), t["date"], font=f_small, fill=muted_text)

    # ── 4: PERSONALIZADA (misma maquetación que el .docx) ─────────────
    else:
        layout = compute_cover_layout(
            cover, lambda txt: resolve_block_text(txt, cover, metadata), struct_path
        )
        _draw_custom_layout(canvas, draw, layout, cover, accent, sidebar_rgb, dark_text, muted_text)

    return canvas


# Equivalencias del HTML oscuro para la vista previa en tema claro
_LIGHT_THEME = {
    "#0d1117": "#f6f8fa", "#161b22": "#ffffff", "#21262d": "#eaeef2", "#1f2a3a": "#dbeafe",
    "#30363d": "#d0d7de", "#2b323b": "#d8dee4", "#010409": "#ffffff",
    "#e6edf3": "#1f2328", "#c9d1d9": "#32383f", "#8b949e": "#57606a",
    "#58a6ff": "#0550ae", "#79c0ff": "#0a3069",
    "#3fb950": "#116329", "#0f2f1f": "#dafbe1",
    "#ff7b72": "#a40e26", "#3d1418": "#ffebe9",
    "#d29922": "#7d4e00", "#e3b341": "#7d4e00", "#f0c674": "#633c01", "#2d2208": "#fff8c5", "#9e6a03": "#d4a72c",
}
_LIGHT_RE = re.compile("|".join(_LIGHT_THEME), re.IGNORECASE)


def apply_preview_theme(html_doc: str, theme: str) -> str:
    """Convierte el HTML oscuro de la vista previa al tema claro; 'dark' lo deja igual."""
    if theme != "light":
        return html_doc
    return _LIGHT_RE.sub(lambda m: _LIGHT_THEME[m.group().lower()], html_doc)


def images_in_story_order(graph_images: dict, prefix: str, irreg_results: dict) -> list:
    """Imágenes por piso ordenadas de arriba hacia abajo según el modelo, no alfabéticamente."""
    stories = list(((irreg_results or {}).get("_plan_per_story") or {}).keys())
    order = {str(s).replace(" ", "_"): i for i, s in enumerate(stories)}
    items = [(k, v) for k, v in graph_images.items() if k.startswith(prefix)]
    return sorted(items, key=lambda kv: (order.get(kv[0][len(prefix):], len(order)), kv[0]))


def _file_url(path: str) -> str:
    return "file:///" + os.path.abspath(path).replace("\\", "/")


_HTML_COL_WEIGHTS = {
    "Sección": 9,
    "Tipo / Forma": 14,
    "Dimensiones": 15,
    "Material - Resistencia": 20,
    "Material": 13,
    "Resistencia": 10,
    "Recubr.": 9,
    "Cant.": 6,
    "Área (m²)": 9,
    "Peso (tonf)": 8,
    "Pisos": 13,
    "Categoría": 12,
    "Sección / Corte": 13,
    "Forma": 16,
    "Material / Resistencia": 24,
    "Niveles / Presencia": 20,
}
_HTML_NOWRAP_COLS = {"Sección", "Cant.", "Peso (tonf)", "Área (m²)"}


def _df_to_html_table(df) -> str:
    """Tabla HTML optimizada para QTextBrowser en Dark Mode (bgcolor explícito)."""
    if df is None or df.empty:
        return '<p style="color:#8b949e; font-size:11px;"><i>Sin datos disponibles.</i></p>'
    wide = len(df.columns) >= 9
    tbl_fs = "9.5px" if wide else "10.5px"
    cell_pad = "3px 4px" if wide else "4px 6px"
    hdr_pad = "4px 4px" if wide else "5px 6px"
    cols = [str(c) for c in df.columns]
    raw_weights = [_HTML_COL_WEIGHTS.get(c, 10) for c in cols]
    total_w = sum(raw_weights) or 1
    pct_widths = [max(5, round(w * 100 / total_w)) for w in raw_weights]
    # Ajustar redondeo para sumar 100%
    pct_widths[-1] = max(5, pct_widths[-1] + (100 - sum(pct_widths)))

    out = [
        f'<table width="100%" cellspacing="0" cellpadding="{3 if wide else 4}" '
        f'style="border-collapse:collapse; margin:8px 0; font-size:{tbl_fs}; border:1px solid #30363d;">'
    ]
    out.append("<tr>")
    for col_name, wp in zip(cols, pct_widths):
        nw = " white-space:nowrap;" if col_name in _HTML_NOWRAP_COLS else ""
        out.append(
            f'<th width="{wp}%" bgcolor="#1f2a3a" style="color:#79c0ff; border:1px solid #30363d; '
            f'padding:{hdr_pad}; text-align:center; font-weight:bold;{nw}">{html.escape(col_name)}</th>'
        )
    out.append("</tr>")
    for r_idx, (_, row) in enumerate(df.iterrows()):
        base_bg = "#0d1117" if (r_idx % 2 == 0) else "#161b22"
        out.append("<tr>")
        for col_name, val in zip(cols, row):
            s = f"{val:.6g}" if isinstance(val, float) else str(val)
            cell_bg = base_bg
            fg = "#e6edf3"
            extra = " white-space:nowrap;" if col_name in _HTML_NOWRAP_COLS else ""
            if "NO CUMPLE" in s or "sin sección" in s.lower() or "sin propiedad" in s.lower() or "no encontrada" in s.lower():
                cell_bg = "#3d1418"
                fg = "#ff7b72"
                extra += " font-weight:bold;"
            elif s in ("REVISAR", "SIN DATOS"):
                cell_bg = "#2d2208"
                fg = "#f0c674"
                extra += " font-weight:bold;"
            elif s == "CUMPLE" or s == "En uso":
                cell_bg = "#0f2f1f"
                fg = "#3fb950"
                extra += " font-weight:bold;"
            elif s in ("EXCLUIDO", "N/D", "No asignado") or s.startswith("NO APLICA"):
                cell_bg = "#21262d"
                fg = "#8b949e"
            out.append(
                f'<td bgcolor="{cell_bg}" style="color:{fg}; border:1px solid #2b323b; '
                f'padding:{cell_pad}; text-align:center;{extra}">{html.escape(s)}</td>'
            )
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def _img_tag(path: str, width_px: int = 480, caption: str = "", light_frame: bool = True) -> str:
    """Inserta gráfico centrado en marco limpio sin recortes horizontales ni franjas rotas."""
    if not path or not os.path.isfile(path):
        return ""
    frame_bg = "#ffffff" if light_frame else "#010409"
    cap_html = (
        f'<tr><td align="center" bgcolor="#161b22" style="color:#8b949e; font-size:10px; '
        f'padding:4px 6px; font-style:italic;">{html.escape(caption)}</td></tr>'
        if caption else ""
    )
    return (
        f'<table align="center" cellspacing="0" cellpadding="6" '
        f'style="border:1px solid #30363d; margin:8px auto;">'
        f'<tr><td align="center" bgcolor="{frame_bg}">'
        f'<img src="{_file_url(path)}" width="{width_px}" />'
        f'</td></tr>{cap_html}</table>'
    )


def render_document_preview_html(
    payload: ReportPayload,
    graph_images: Dict[str, str],
    conclusiones: dict,
    cover_png_path: Optional[str] = None,
    modal_img_path: Optional[str] = None,
    warnings: Optional[List[str]] = None,
) -> str:
    """
    Genera vista previa HTML autocontenida en Dark Mode para QTextBrowser.
    Usa tablas HTML con atributo `bgcolor` explícito para evitar franjas blancas
    partidas y texto oscuro ilegible propios del motor rich-text de Qt.
    """
    meta = payload.metadata
    sec = payload.sections
    warnings = warnings or []

    parts = [
        '<html><body bgcolor="#0d1117" text="#e6edf3" '
        'style="font-family:Segoe UI, Calibri, sans-serif; margin:0; padding:10px;">'
    ]

    if warnings:
        w_items = "".join(
            f'<li style="color:#f0c674; margin:2px 0;">{html.escape(w)}</li>' for w in warnings
        )
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="10" bgcolor="#2d2208" '
            'style="border:1px solid #9e6a03; margin-bottom:12px;">'
            '<tr><td bgcolor="#2d2208" style="color:#f0c674; font-size:11px;">'
            '<b>Advertencias detectadas en el borrador:</b>'
            f'<ul style="margin:4px 0 0 18px;">{w_items}</ul>'
            '</td></tr></table>'
        )

    def card_open():
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="12" bgcolor="#161b22" '
            'style="border:1px solid #30363d; margin-bottom:12px;">'
            '<tr><td bgcolor="#161b22" style="color:#e6edf3;">'
        )

    def card_close():
        parts.append("</td></tr></table>")

    # ── PORTADA ───────────────────────────────────────────────────────
    if cover_png_path and os.path.isfile(cover_png_path):
        card_open()
        parts.append(
            '<p align="center" style="color:#8b949e; font-size:10px; margin:0 0 8px 0;">'
            'PORTADA A4 (VISTA PREVIA DE IMPRESIÓN)</p>'
        )
        parts.append(_img_tag(cover_png_path, 380, light_frame=False))
        card_close()

    ch = 0

    def h1(title):
        nonlocal ch
        ch += 1
        parts.append(
            f'<h2 style="color:#58a6ff; margin:4px 0 4px 0; font-size:14px;">'
            f'{ch}. {html.escape(title)}</h2>'
            '<hr color="#30363d" size="1" />'
        )
        return ch

    def h3(text_html):
        parts.append(
            f'<h3 style="color:#c9d1d9; font-size:12px; margin:10px 0 4px 0;">{text_html}</h3>'
        )

    # ── 1 & 2: INTRODUCCIÓN Y PARÁMETROS ──────────────────────────────
    card_open()
    h1("Introducción y Generalidades")
    parts.append(
        f'<p style="color:#e6edf3; font-size:11px; line-height:1.45; margin:6px 0 10px 0;">'
        f'Memoria de Cálculo Estructural del proyecto '
        f'<b>&ldquo;{html.escape(str(meta.project_name))}&rdquo;</b> '
        f'({html.escape(str(meta.code_project))}), ubicado en '
        f'{html.escape(meta.get_full_location())}. Análisis sismorresistente conforme a '
        f'la {html.escape(NORMA_REFERENCIA)}.</p>'
    )
    ch_p = h1("Parámetros de Diseño Sismorresistente (Norma E.030)")
    import pandas as pd
    df_params = pd.DataFrame([
        {"Parámetro": "Zona Sísmica", "Valor": str(meta.seismic_zone)},
        {"Parámetro": "Factor de Zona (Z)", "Valor": str(meta.z_factor)},
        {"Parámetro": "Categoría / Uso (U)", "Valor": f"{meta.occupancy_category} (U={meta.u_factor})"},
        {"Parámetro": "Perfil de Suelo / S", "Valor": f"{meta.soil_profile} (S={meta.s_factor})"},
        {"Parámetro": "Periodos Tp / Tl (s)", "Valor": f"Tp={meta.tp} s | Tl={meta.tl} s"},
        {"Parámetro": "Límite de deriva / Material", "Valor": f"{payload.material} ({payload.drift_limit:.4f})"},
    ])
    parts.append(_df_to_html_table(df_params))
    h3(f"{ch_p}.1. Factores de Reducción Sísmica")
    df_red = pd.DataFrame([
        {"Dir": "X-X", "Sistema": meta.system_x, "R₀": meta.r0_x, "Ia": meta.ia_x, "Ip": meta.ip_x, "R": f"{meta.rx:.2f}"},
        {"Dir": "Y-Y", "Sistema": meta.system_y, "R₀": meta.r0_y, "Ia": meta.ia_y, "Ip": meta.ip_y, "R": f"{meta.ry:.2f}"},
    ])
    parts.append(_df_to_html_table(df_red))
    card_close()

    # ── METRADO Y PROPIEDADES DE ELEMENTOS ESTRUCTURALES ──────────────
    if sec.elements and payload.elements_results is not None:
        el = payload.elements_results
        card_open()
        ch_el = h1("Metrado y Propiedades de Elementos Estructurales")
        parts.append(
            f'<p style="color:#8b949e; font-size:10px; margin:2px 0 8px 0;">'
            f'{html.escape(str(getattr(el, "units_note", "")))}</p>'
        )
        h3(f"{ch_el}.1. Propiedades de Materiales Estructurales")
        parts.append(_df_to_html_table(getattr(el, "df_materials", None)))

        counts = getattr(el, "summary_counts", {}) or {}
        cut_imgs = getattr(payload, "section_cut_images", None) or {}
        df_ov = getattr(el, "df_sections_overview", None)
        if cut_imgs:
            h3(f"{ch_el}.2. Cortes Gráficos de Secciones Estructurales (sin aceros)")
            for cat, items in cut_imgs.items():
                parts.append(
                    '<table width="100%" cellspacing="0" cellpadding="5" '
                    'style="border-collapse:collapse; margin:6px 0 12px 0; border:1px solid #30363d;">'
                    f'<tr><th colspan="3" bgcolor="#1f2a3a" style="color:#79c0ff; border:1px solid #30363d; '
                    f'padding:5px 8px; text-align:left; font-size:11px;">'
                    f'Cortes de Secciones — {html.escape(str(cat))} ({len(items)})</th></tr>'
                )
                for i in range(0, len(items), 3):
                    chunk = items[i:i + 3]
                    parts.append("<tr>")
                    for item in chunk:
                        ip = item.get("image_path", "")
                        if ip and os.path.isfile(ip):
                            cell_inner = f'<img src="{_file_url(ip)}" width="156" />'
                        else:
                            cell_inner = f'<span style="color:#0f172a; font-size:10px;">{html.escape(str(item.get("section_name", "N/D")))}</span>'
                        parts.append(
                            '<td width="33%" align="center" bgcolor="#ffffff" '
                            f'style="border:1px solid #30363d; padding:6px;">{cell_inner}</td>'
                        )
                    for _ in range(3 - len(chunk)):
                        parts.append(
                            '<td width="33%" bgcolor="#161b22" style="border:1px solid #30363d;">&nbsp;</td>'
                        )
                    parts.append("</tr>")
                parts.append("</table>")
            if counts.get("Muros / Placas", 0) == 0:
                parts.append(
                    '<p style="color:#8b949e; font-size:9.5px; font-style:italic; margin:2px 0 6px 0;">'
                    'Nota: No se detectaron muros estructurales / placas asignados en el modelo.</p>'
                )
        elif df_ov is not None and not df_ov.empty:
            h3(f"{ch_el}.2. Resumen de Secciones / Cortes del Modelo")
            parts.append(_df_to_html_table(df_ov))
            if counts.get("Muros / Placas", 0) == 0:
                parts.append(
                    '<p style="color:#8b949e; font-size:9.5px; font-style:italic; margin:2px 0 6px 0;">'
                    'Nota: No se detectaron muros estructurales / placas asignados en el modelo.</p>'
                )

        df_by_cat = getattr(el, "df_elements_by_category", {}) or {}
        len_notes = getattr(el, "category_length_notes", {}) or {}
        if df_by_cat:
            h3(f"{ch_el}.3. Elementos Estructurales Agrupados por Categoría")
            for cat, df_cat in df_by_cat.items():
                cnt = counts.get(cat, len(df_cat))
                parts.append(
                    f'<p style="color:#79c0ff; font-size:11px; font-weight:bold; margin:8px 0 2px 0;">'
                    f'{html.escape(str(cat))} ({cnt} elem.)</p>'
                )
                parts.append(_df_to_html_table(df_cat))
                if cat in len_notes:
                    parts.append(
                        f'<p style="color:#8b949e; font-size:9.5px; font-style:italic; margin:2px 0 6px 0;">'
                        f'Nota de metrado: {html.escape(len_notes[cat])}</p>'
                    )

        df_story = getattr(el, "df_story_summary", None)
        if df_story is not None and not df_story.empty:
            h3(f"{ch_el}.4. Distribución Consolidada por Piso / Nivel")
            parts.append(_df_to_html_table(df_story))
        card_close()

    # ── ESPECTRO E.030 ────────────────────────────────────────────────
    if sec.spectrum and payload.spectrum_path and os.path.isfile(payload.spectrum_path):
        card_open()
        h1(f"Espectro de Pseudo-Aceleraciones (NTE {NORMA_LABEL})")
        parts.append(_img_tag(payload.spectrum_path, 480, "Espectro de Diseño E.030"))
        card_close()

    # ── ANÁLISIS MODAL ────────────────────────────────────────────────
    if sec.modal and payload.modal_results and payload.modal_results.get("df") is not None:
        card_open()
        h1("Análisis Modal")
        df_m = payload.modal_results["df"].copy()
        for col in ("UX", "UY", "RZ", "SumUX", "SumUY", "SumRZ"):
            if col in df_m.columns:
                df_m[col] = (df_m[col] * 100).round(2)
        if "Period" in df_m.columns:
            df_m["Period"] = df_m["Period"].round(4)
        parts.append(
            f'<p style="color:#e6edf3; font-size:11px; margin:4px 0 8px 0;">'
            f'<b>Tx = {payload.modal_results.get("period_x", 0):.4f} s</b> &nbsp;|&nbsp; '
            f'<b>Ty = {payload.modal_results.get("period_y", 0):.4f} s</b></p>'
        )
        parts.append(_df_to_html_table(df_m))
        if modal_img_path:
            parts.append(_img_tag(modal_img_path, 480, "Participación Modal y Masa Acumulada"))
        card_close()

    # ── DERIVAS ───────────────────────────────────────────────────────
    if sec.drifts and payload.drift_results:
        dirs = [d for d in ("X", "Y") if payload.drift_results.get(d)]
        if dirs:
            card_open()
            ch_d = h1("Control de Derivas Laterales")
            for idx, d in enumerate(dirs, start=1):
                res = payload.drift_results[d]
                mx, lim = float(res.get("max_drift", 0)), float(res.get("limit", payload.drift_limit))
                ok = mx <= lim
                color = "#3fb950" if ok else "#ff7b72"
                h3(
                    f'{ch_d}.{idx}. Dirección {d}-{d} '
                    f'<span style="color:{color};">({"CUMPLE" if ok else "NO CUMPLE"})</span>'
                )
                parts.append(
                    f'<p style="color:#8b949e; font-size:10px; margin:2px 0 6px 0;">'
                    f'Caso ETABS: <b style="color:#e6edf3;">{html.escape(str(res.get("case", "—")))}</b> '
                    f'| Factor: <b style="color:#e6edf3;">&times;{float(res.get("factor", 1.0)):.3f}</b> '
                    f'| Máx: <b style="color:#e6edf3;">{mx:.5f}</b> vs Límite: '
                    f'<b style="color:#e6edf3;">{lim:.4f}</b></p>'
                )
                if res.get("factor_note"):
                    parts.append(
                        f'<p style="color:#d29922; font-size:10px; margin:2px 0 6px 0;">'
                        f'{html.escape(res["factor_note"])}</p>'
                    )
                parts.append(_img_tag(graph_images.get(f"derivas_{d}", ""), 440))
                parts.append(_df_to_html_table(res.get("df")))
            card_close()

    # ── IRREGULARIDADES ───────────────────────────────────────────────
    if sec.irregularities and payload.irreg_results:
        valid = [(k, v) for k, v in payload.irreg_results.items() if not str(k).startswith("_") and isinstance(v, dict)]
        if valid:
            card_open()
            ch_i = h1("Verificación de Irregularidades Estructurales (E.030)")
            for idx, (key, res) in enumerate(valid, start=1):
                tipo = res.get("type", key)
                dir_lbl = res.get("direction", "")
                title = f"{tipo} – Dirección {dir_lbl}" if dir_lbl and dir_lbl not in tipo else tipo
                if res.get("is_informative"):
                    badge = '<span style="color:#58a6ff;">INFORMATIVO</span>'
                elif res.get("has_extreme"):
                    badge = '<span style="color:#ff7b72;">IRREGULAR EXTREMO</span>'
                elif res.get("no_data"):
                    badge = '<span style="color:#d29922;">SIN DATOS</span>'
                elif res.get("has_irregularity"):
                    badge = '<span style="color:#d29922;">IRREGULAR</span>'
                else:
                    badge = '<span style="color:#3fb950;">REGULAR</span>'
                h3(f"{ch_i}.{idx}. {html.escape(title)} — {badge}")
                if res.get("used_case"):
                    parts.append(
                        f'<p style="color:#8b949e; font-size:10px; margin:2px 0 6px 0;">'
                        f'Caso evaluado: <b style="color:#e6edf3;">{html.escape(str(res["used_case"]))}</b></p>'
                    )
                parts.append(_img_tag(graph_images.get(key, ""), 420))
                parts.append(_df_to_html_table(res.get("df")))
                if key == "esquinas_entrantes":
                    for pk, pv in images_in_story_order(graph_images, "planta_", payload.irreg_results):
                        parts.append(_img_tag(pv, 400, pk.replace("_", " ")))
                elif key == "discontinuidad_diafragma":
                    for pk, pv in images_in_story_order(graph_images, "diafragma_", payload.irreg_results):
                        parts.append(_img_tag(pv, 400, pk.replace("_", " ")))
            card_close()

    # ── CLASIFICACIÓN DE SISTEMA ──────────────────────────────────────
    if sec.system and payload.system_results:
        dirs = [d for d in ("X", "Y") if payload.system_results.get(d)]
        if dirs:
            card_open()
            ch_s = h1("Clasificación del Sistema Estructural (E.030)")
            for idx, d in enumerate(dirs, start=1):
                res = payload.system_results[d]
                h3(
                    f'{ch_s}.{idx}. Dirección {d}-{d}: '
                    f'{html.escape(str(res.get("classification", "—")))} '
                    f'(R₀={res.get("r0", "—")})'
                )
                parts.append(_img_tag(graph_images.get(f"sistema_{d}", ""), 440))
                parts.append(_df_to_html_table(res.get("df")))
            card_close()

    # ── CONCLUSIONES ──────────────────────────────────────────────────
    if conclusiones:
        card_open()
        ch_c = h1("Conclusiones y Recomendaciones")
        sub = 0
        for key, label in (
            ("derivas", "Control de Derivas Laterales"),
            ("irregularidades", "Verificación de Irregularidades"),
            ("recomendaciones", "Recomendaciones"),
        ):
            items = conclusiones.get(key, [])
            if items:
                sub += 1
                h3(f"{ch_c}.{sub}. {label}")
                for txt in items:
                    if "ADVERTENCIA CRÍTICA" in txt:
                        clr = "#ff7b72"
                    elif txt.startswith("ADVERTENCIA"):
                        clr = "#e3b341"
                    else:
                        clr = "#e6edf3"
                    parts.append(
                        f'<p style="color:{clr}; font-size:11px; line-height:1.45; margin:3px 0;">'
                        f'{html.escape(txt)}</p>'
                    )
        card_close()

    parts.append("</body></html>")
    return "".join(parts)
