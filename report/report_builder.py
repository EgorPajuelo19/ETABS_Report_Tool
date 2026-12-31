"""
# report_builder.py
Generador de reportes Word/PDF con formato profesional "Consultora de Ingeniería".
Soporta 4 plantillas de portada personalizables (todas con vista 3D extruida centrada),
normalización segura de imágenes/logos en memoria (BytesIO), paginación limpia de
tablas/títulos y exportación unificada (.docx / .pdf / ambos).
"""
import os
import shutil
import tempfile
import zipfile
from typing import Dict, List, Optional

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.enum.table import WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from config.normativa_e030 import NORMA_LABEL, NORMA_REFERENCIA
from config.report_config import (
    CoverConfig,
    ExportConfig,
    ReportConfigManager,
    spanish_date_today,
)
from report.cover_icons import add_icon_to_run
from report.cover_layout import BAR_GAP, CM, LOGO_GAP, SPACER_H, compute_cover_layout
from report.cover_preview import images_in_story_order, resolve_block_text
from report.image_utils import (
    normalize_image_for_docx,
    render_structure_placeholder,
    resolve_image_path,
)
from report.pdf_exporter import PdfExporter
from utils.atomic_io import atomic_target
from utils.paths import REPORTS_DIR


def _hex_to_rgb_tuple(hex_color: str, fallback=(0, 51, 102)):
    try:
        h = str(hex_color or "").lstrip("#")
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        pass
    return fallback


def _hex_clean(hex_color: str, fallback="003366") -> str:
    h = str(hex_color or "").lstrip("#")
    return h.upper() if len(h) == 6 else fallback


def _remove_table_borders(table):
    """Elimina todos los bordes de una tabla usada para maquetación de portada."""
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "none")
        el.set(qn("w:sz"), "0")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "auto")
        borders.append(el)
    tblPr.append(borders)


def _set_cell_border(cell, **kwargs):
    """Aplica bordes específicos a una celda (ej. left={'val':'single','sz':'48','color':'6B7280'})."""
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = tcPr.find(qn("w:tcBorders"))
    if tcBorders is None:
        tcBorders = OxmlElement("w:tcBorders")
        tcPr.append(tcBorders)
    for edge, spec in kwargs.items():
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), spec.get("val", "single"))
        el.set(qn("w:sz"), str(spec.get("sz", "6")))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), _hex_clean(spec.get("color", "003366")))
        tcBorders.append(el)


def _set_cell_shading(cell, fill_hex: str):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), _hex_clean(fill_hex))
    tcPr.append(shd)


def _set_fixed_table_widths(table, widths_cm: List[float], cell_margins: Optional[dict] = None):
    """
    Fija anchos exactos en OOXML (w:tblW, w:tblLayout=fixed, w:tblGrid/w:gridCol, w:tcW)
    para evitar que Microsoft Word redistribuya tablas de maquetación (ej. barra lateral 50/50).
    """
    table.autofit = False
    dxa_widths = [max(1, int(round(w * 567))) for w in widths_cm]
    total_dxa = sum(dxa_widths)

    tblPr = table._tbl.tblPr
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        tblPr.append(tblW)
    tblW.set(qn("w:w"), str(total_dxa))
    tblW.set(qn("w:type"), "dxa")

    tblLayout = tblPr.find(qn("w:tblLayout"))
    if tblLayout is None:
        tblLayout = OxmlElement("w:tblLayout")
        tblPr.append(tblLayout)
    tblLayout.set(qn("w:type"), "fixed")

    tblGrid = table._tbl.tblGrid
    if tblGrid is None:
        tblGrid = OxmlElement("w:tblGrid")
        table._tbl.insert(1, tblGrid)
    for child in list(tblGrid):
        tblGrid.remove(child)
    for w_dxa in dxa_widths:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w_dxa))
        tblGrid.append(gc)

    for row in table.rows:
        for idx, w_dxa in enumerate(dxa_widths):
            if idx >= len(row.cells):
                break
            tcPr = row.cells[idx]._tc.get_or_add_tcPr()
            tcW = tcPr.find(qn("w:tcW"))
            if tcW is None:
                tcW = OxmlElement("w:tcW")
                tcPr.append(tcW)
            tcW.set(qn("w:w"), str(w_dxa))
            tcW.set(qn("w:type"), "dxa")
            if cell_margins is not None:
                spec = cell_margins.get(idx, cell_margins.get("default"))
                if spec:
                    old_mar = tcPr.find(qn("w:tcMar"))
                    if old_mar is not None:
                        tcPr.remove(old_mar)
                    tcMar = OxmlElement("w:tcMar")
                    for side in ("top", "bottom", "left", "right"):
                        m = OxmlElement(f"w:{side}")
                        m.set(qn("w:w"), str(spec.get(side, 0)))
                        m.set(qn("w:type"), "dxa")
                        tcMar.append(m)
                    tcPr.append(tcMar)


def _set_exact_row_height(row, height_pt: float):
    row.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
    row.height = Pt(height_pt)


def _compact_paragraph(paragraph):
    """Párrafo sin espacios cuya marca mide 1 pt, para que solo cuente la imagen."""
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    if fmt.space_after is None:
        fmt.space_after = Pt(0)
    fmt.line_spacing = 1.0
    pPr = paragraph._p.get_or_add_pPr()
    rPr = pPr.find(qn("w:rPr"))
    if rPr is None:
        rPr = OxmlElement("w:rPr")
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), "2")
        rPr.append(sz)
        pPr.append(rPr)


def _set_bottom_border(paragraph, size_eighths: int, color_hex: str):
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size_eighths))
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), color_hex)
    pbdr.append(bottom)
    # El esquema OOXML exige pBdr antes de spacing/ind/jc
    paragraph._p.get_or_add_pPr().insert_element_before(
        pbdr, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
        "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi",
        "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing",
        "w:mirrorIndents", "w:suppressOverlap", "w:jc", "w:textDirection",
        "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle",
        "w:rPr", "w:sectPr", "w:pPrChange",
    )


def _apply_table_pagination(table):
    """Evita que las filas se partan y repite el encabezado al cambiar de página."""
    if not table.rows:
        return
    # Repetir fila de encabezado
    hdr_trPr = table.rows[0]._tr.get_or_add_trPr()
    hdr_trPr.append(OxmlElement("w:tblHeader"))
    # No partir filas entre páginas
    for row in table.rows:
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))


def _check_docx(path: str):
    """Comprueba que el .docx se pueda abrir completo antes de entregarlo."""
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
    if bad:
        raise ValueError(f"El documento generado está dañado ({bad}).")
    Document(path)


class ReportBuilder:
    def __init__(
        self,
        metadata,
        cover_config: Optional[CoverConfig] = None,
        export_config: Optional[ExportConfig] = None,
    ):
        """
        Inicializa el reporte recibiendo ProjectMetadata y opcionalmente CoverConfig/ExportConfig.
        """
        self.meta = metadata
        if export_config is not None:
            self.export_config = export_config
            self.cover = (cover_config or export_config.cover).normalized()
        elif cover_config is not None:
            self.export_config = ExportConfig(cover=cover_config)
            self.cover = cover_config.normalized()
        else:
            loaded = ReportConfigManager.load()
            self.export_config = loaded
            self.cover = loaded.cover.normalized()

        self.warnings: List[str] = []
        self.document = Document()
        self._chapter_num = 0

        # Colores corporativos (acento configurable desde editor de portada)
        rgb = _hex_to_rgb_tuple(self.cover.accent_color, (0, 51, 102))
        self.COLOR_PRIMARY = RGBColor(*rgb)
        self.HEX_PRIMARY = _hex_clean(self.cover.accent_color, "003366")
        self.HEX_SIDEBAR = _hex_clean(self.cover.sidebar_color, "6B7280")
        self.COLOR_HEADER_BG = "D9E2F3"

        self._setup_page_and_styles()
        self._create_cover_page()
        self._setup_header_footer()

    # ------------------------------------------------------------------
    #  CONFIGURACIÓN DE PÁGINA Y ESTILOS
    # ------------------------------------------------------------------
    def _setup_page_and_styles(self):
        section = self.document.sections[0]
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.0)
        section.right_margin = Cm(2.0)
        section.different_first_page_header_footer = True

        style = self.document.styles["Normal"]
        style.font.name = "Calibri"
        style.font.size = Pt(10.5)

        h1 = self.document.styles["Heading 1"]
        h1.font.name = "Calibri Light"
        h1.font.size = Pt(15)
        h1.font.color.rgb = self.COLOR_PRIMARY
        h1.font.bold = True
        h1.paragraph_format.space_before = Pt(6)
        h1.paragraph_format.space_after = Pt(10)
        h1.paragraph_format.keep_with_next = True

        h2 = self.document.styles["Heading 2"]
        h2.font.name = "Calibri"
        h2.font.size = Pt(12)
        h2.font.color.rgb = RGBColor(50, 50, 50)
        h2.font.bold = True
        h2.paragraph_format.space_before = Pt(8)
        h2.paragraph_format.space_after = Pt(4)
        h2.paragraph_format.keep_with_next = True

    def _next_chapter(self, title: str) -> int:
        self._chapter_num += 1
        p = self.document.add_heading(f"{self._chapter_num}. {title}", level=1)
        p.paragraph_format.keep_with_next = True
        return self._chapter_num

    def _insert_image_safe(self, paragraph, path: str, max_w_cm: float, max_h_cm: float,
                           label: str = "imagen", trim_whitespace: bool = False) -> bool:
        """Inserta una imagen normalizada en memoria preservando aspecto; registra warning si falla."""
        if not path:
            return False
        resolved = resolve_image_path(path)
        if not resolved:
            self.warnings.append(f"No se encontró {label}: {path}")
            return False
        try:
            buf, w_cm, h_cm = normalize_image_for_docx(
                resolved, max_w_cm, max_h_cm, trim_whitespace=trim_whitespace
            )
            run = paragraph.add_run()
            run.add_picture(buf, width=Cm(w_cm), height=Cm(h_cm))
            return True
        except Exception as e:
            self.warnings.append(f"Error al insertar {label} ({resolved}): {e}")
            return False

    def _resolve_cover_texts(self) -> dict:
        project_name = getattr(self.meta, "project_name", "") or "Proyecto Estructural"
        engineer_name = getattr(self.meta, "engineer_name", "") or "Ing. Responsable"
        loc_default = self.meta.get_full_location() if hasattr(self.meta, "get_full_location") else ""
        return {
            "title": self.cover.title.strip() or "MEMORIA DE CÁLCULO ESTRUCTURAL",
            "subtitle": self.cover.subtitle.strip() or project_name,
            "institution": self.cover.institution_header.strip() or self.cover.company_name.strip() or project_name,
            "company": self.cover.company_name.strip() or engineer_name,
            "author_label": self.cover.author_label.strip() or "Preparado por:",
            "author": self.cover.author_name.strip() or engineer_name,
            "reviewer_label": self.cover.reviewer_label.strip() or "Revisa:",
            "reviewer": self.cover.reviewer_name.strip(),
            "location": self.cover.location_text.strip() or loc_default,
            "date": self.cover.date_text.strip() or spanish_date_today(),
        }

    def _ensure_structure_image(self) -> str:
        """Retorna la ruta de imagen 3D extruida (o genera un placeholder arquitectónico)."""
        resolved = resolve_image_path(self.cover.structure_image_path)
        if resolved:
            return resolved
        tmp_ph = os.path.join(tempfile.gettempdir(), "etabs_report_cover_placeholder.png")
        render_structure_placeholder(tmp_ph, getattr(self.meta, "project_name", ""))
        self.warnings.append(
            "Portada generada con vista 3D esquemática placeholder (capture ETABS o cargue una imagen)."
        )
        return tmp_ph

    # ------------------------------------------------------------------
    #  PORTADA PERSONALIZABLE (3 REFERENCIAS + PERSONALIZADA)
    # ------------------------------------------------------------------
    def _create_cover_page(self):
        t = self._resolve_cover_texts()
        struct_img = self._ensure_structure_image()
        tid = self.cover.template_id

        if tid == "ejecutiva_centrada":
            self._build_cover_ejecutiva_centrada(t, struct_img)
        elif tid == "institucional_barra":
            self._build_cover_institucional_barra(t, struct_img)
        elif tid == "personalizada":
            self._build_cover_personalizada(t, struct_img)
        else:
            self._build_cover_clasica_borde(t, struct_img)

        p_break = self.document.add_paragraph()
        _compact_paragraph(p_break)
        run_break = p_break.add_run()
        run_break.font.size = Pt(1)
        run_break.add_break(WD_BREAK.PAGE)

    def _build_cover_clasica_borde(self, t: dict, struct_img: str):
        """Ref 1: Logo izq + texto der + línea separadora + título + 3D centrado + proyecto/fecha."""
        tbl = self.document.add_table(rows=1, cols=2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _remove_table_borders(tbl)
        _set_fixed_table_widths(tbl, [3.8, 13.2])

        c0, c1 = tbl.cell(0, 0), tbl.cell(0, 1)
        c0.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        c1.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p0 = c0.paragraphs[0]
        p0.alignment = WD_ALIGN_PARAGRAPH.LEFT
        self._insert_image_safe(p0, self.cover.primary_logo_path, 3.2, 2.2, "logo principal")

        p1 = c1.paragraphs[0]
        p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_hdr = p1.add_run(t["institution"].upper())
        r_hdr.font.size = Pt(9.5)
        r_hdr.font.color.rgb = RGBColor(60, 60, 60)

        self._add_horizontal_line(thick=True)

        p_title = self.document.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_title.paragraph_format.space_before = Pt(14)
        p_title.paragraph_format.space_after = Pt(12)
        rt = p_title.add_run(t["title"].upper())
        rt.bold = True
        rt.font.size = Pt(22)
        rt.font.color.rgb = self.COLOR_PRIMARY

        # Pieza focal obligatoria: edificio 3D extruido centrado
        p_img = self.document.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(8)
        p_img.paragraph_format.space_after = Pt(16)
        self._insert_image_safe(p_img, struct_img, 15.8, 13.8, "estructura 3D extruida", trim_whitespace=True)

        p_lbl = self.document.add_paragraph()
        p_lbl.paragraph_format.space_before = Pt(6)
        p_lbl.paragraph_format.space_after = Pt(4)
        rl = p_lbl.add_run("PROYECTO:")
        rl.bold = True
        rl.font.size = Pt(11.5)
        rl.font.color.rgb = self.COLOR_PRIMARY

        p_proj = self.document.add_paragraph()
        p_proj.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_proj.paragraph_format.space_after = Pt(28)
        rp = p_proj.add_run(f"“{t['subtitle']}”")
        rp.bold = True
        rp.font.size = Pt(14)

        p_meta = self.document.add_table(rows=1, cols=2)
        _remove_table_borders(p_meta)
        p_meta.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_fixed_table_widths(p_meta, [8.5, 8.5])
        p_left = p_meta.cell(0, 0).paragraphs[0]
        p_left.add_run(f"{t['author_label']} {t['author']}").font.size = Pt(10)
        p_right = p_meta.cell(0, 1).paragraphs[0]
        p_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        loc_date = f"{t['location']}  •  {t['date']}" if t["location"] else t["date"]
        rr = p_right.add_run(loc_date)
        rr.bold = True
        rr.font.size = Pt(10.5)

    def _build_cover_ejecutiva_centrada(self, t: dict, struct_img: str):
        """Ref 2: Logo sutil arriba izq + jerarquía centrada limpia + 3D centrado + autoría abajo."""
        p_logo = self.document.add_paragraph()
        p_logo.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p_logo.paragraph_format.space_after = Pt(18)
        if not self._insert_image_safe(p_logo, self.cover.primary_logo_path, 5.5, 1.8, "logo principal"):
            if self.cover.company_name:
                r = p_logo.add_run(self.cover.company_name)
                r.bold = True
                r.font.color.rgb = self.COLOR_PRIMARY

        p_proj = self.document.add_paragraph()
        p_proj.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_proj.paragraph_format.space_after = Pt(8)
        rp = p_proj.add_run(t["subtitle"].upper())
        rp.bold = True
        rp.font.size = Pt(22)

        if t["location"]:
            p_loc = self.document.add_paragraph()
            p_loc.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_loc.paragraph_format.space_after = Pt(12)
            rl = p_loc.add_run(t["location"].upper())
            rl.bold = True
            rl.font.size = Pt(14)
            rl.font.color.rgb = RGBColor(70, 75, 85)

        p_title = self.document.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_title.paragraph_format.space_after = Pt(20)
        rt = p_title.add_run(t["title"].upper())
        rt.bold = True
        rt.font.size = Pt(16)
        rt.font.color.rgb = self.COLOR_PRIMARY

        # Pieza focal obligatoria: edificio 3D extruido centrado
        p_img = self.document.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_after = Pt(26)
        self._insert_image_safe(p_img, struct_img, 16.0, 13.5, "estructura 3D extruida", trim_whitespace=True)

        p_auth = self.document.add_paragraph()
        p_auth.paragraph_format.space_before = Pt(28)
        r1 = p_auth.add_run(f"{t['author_label']}\n")
        r1.bold = True
        r1.font.size = Pt(11)
        r2 = p_auth.add_run(f"{t['company']}\n")
        r2.bold = True
        r2.font.size = Pt(11.5)
        r2.font.color.rgb = self.COLOR_PRIMARY
        r3 = p_auth.add_run(f"{t['author']}  •  {t['date']}")
        r3.font.size = Pt(10)
        r3.font.color.rgb = RGBColor(90, 95, 105)

    def _build_cover_institucional_barra(self, t: dict, struct_img: str):
        """Ref 3: Doble logo superior + barra lateral vertical + metadatos estructurados + 3D centrado."""
        hdr_tbl = self.document.add_table(rows=1, cols=3)
        hdr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _remove_table_borders(hdr_tbl)
        _set_fixed_table_widths(hdr_tbl, [3.0, 11.0, 3.0])

        p_l = hdr_tbl.cell(0, 0).paragraphs[0]
        p_l.alignment = WD_ALIGN_PARAGRAPH.LEFT
        hdr_tbl.cell(0, 0).vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        self._insert_image_safe(p_l, self.cover.primary_logo_path, 2.5, 2.3, "logo principal")

        p_c = hdr_tbl.cell(0, 1).paragraphs[0]
        p_c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        hdr_tbl.cell(0, 1).vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        rc = p_c.add_run(t["institution"].upper())
        rc.bold = True
        rc.font.size = Pt(11)
        rc.font.color.rgb = self.COLOR_PRIMARY

        p_r = hdr_tbl.cell(0, 2).paragraphs[0]
        p_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hdr_tbl.cell(0, 2).vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        if self.cover.secondary_logo_path:
            self._insert_image_safe(p_r, self.cover.secondary_logo_path, 2.5, 2.3, "logo secundario")

        self.document.add_paragraph()

        # Tabla principal con barra lateral vertical izquierda
        body_tbl = self.document.add_table(rows=1, cols=2)
        body_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _remove_table_borders(body_tbl)
        _set_fixed_table_widths(
            body_tbl,
            [0.55, 16.45],
            cell_margins={
                0: {"top": 0, "bottom": 0, "left": 0, "right": 0},
                1: {"top": 20, "bottom": 20, "left": 100, "right": 40},
            },
        )

        bar_cell = body_tbl.cell(0, 0)
        _set_cell_border(bar_cell, left={"val": "single", "sz": "54", "color": self.HEX_SIDEBAR})
        content_cell = body_tbl.cell(0, 1)

        p = content_cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(6)
        rt = p.add_run(f"{t['title'].upper()}\n")
        rt.bold = True
        rt.font.size = Pt(15)
        rs = p.add_run(t["subtitle"])
        rs.bold = True
        rs.font.size = Pt(13)
        rs.font.color.rgb = self.COLOR_PRIMARY

        p_au = content_cell.add_paragraph()
        p_au.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_au.paragraph_format.space_before = Pt(10)
        p_au.paragraph_format.space_after = Pt(10)
        r_al = p_au.add_run(f"{t['author_label'].upper()}\n")
        r_al.font.size = Pt(9.5)
        r_al.font.color.rgb = RGBColor(100, 105, 115)
        r_an = p_au.add_run(t["author"])
        r_an.bold = True
        r_an.font.size = Pt(11.5)

        # Pieza focal obligatoria: edificio 3D extruido centrado
        p_img = content_cell.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(6)
        p_img.paragraph_format.space_after = Pt(12)
        self._insert_image_safe(p_img, struct_img, 12.8, 11.2, "estructura 3D extruida")

        p_meta = content_cell.add_paragraph()
        p_meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_meta.paragraph_format.space_before = Pt(6)
        if t["location"]:
            p_meta.add_run("Ubicación del proyecto:\n").bold = True
            p_meta.add_run(f"{t['location']}\n\n").font.size = Pt(10.5)
        if t["reviewer"]:
            p_meta.add_run(f"{t['reviewer_label']}\n").bold = True
            p_meta.add_run(f"{t['reviewer']}\n").font.size = Pt(10.5)

        p_date = content_cell.add_paragraph()
        p_date.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p_date.paragraph_format.space_before = Pt(14)
        rd = p_date.add_run(t["date"])
        rd.bold = True
        rd.font.size = Pt(10.5)

    def _build_cover_personalizada(self, t: dict, struct_img: str):
        """Portada libre: aplica las alturas, saltos de línea y espacios de `cover_layout`."""
        layout = compute_cover_layout(
            self.cover, lambda txt: resolve_block_text(txt, self.cover, self.meta), struct_img
        )
        self.warnings.extend(layout.warnings)
        align_map = {
            "left": WD_ALIGN_PARAGRAPH.LEFT,
            "center": WD_ALIGN_PARAGRAPH.CENTER,
            "right": WD_ALIGN_PARAGRAPH.RIGHT,
        }
        no_margins = {"default": {"top": 0, "bottom": 0, "left": 0, "right": 0}}

        # 1) Cabecera de logos
        if layout.logos:
            hdr_tbl = self.document.add_table(rows=1, cols=3)
            hdr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _remove_table_borders(hdr_tbl)
            _set_fixed_table_widths(hdr_tbl, [5.6, 5.8, 5.6], cell_margins=no_margins)
            _set_exact_row_height(hdr_tbl.rows[0], layout.header_h)
            used = set()
            for align, img in layout.logos:
                cell = hdr_tbl.cell(0, ("left", "center", "right").index(align))
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = cell.paragraphs[0]
                p.alignment = align_map[align]
                _compact_paragraph(p)
                if align in used:
                    p.add_run("  ").font.size = Pt(LOGO_GAP)
                used.add(align)
                self._add_cover_picture(p, img, "logo")
            for cell in hdr_tbl.rows[0].cells:
                _compact_paragraph(cell.paragraphs[0])

        # 2) Línea separadora (o separador mínimo: Word une tablas contiguas)
        p_sep = self.document.add_paragraph()
        p_sep.paragraph_format.space_before = Pt(0)
        p_sep.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p_sep.paragraph_format.line_spacing = Pt(SPACER_H)
        p_sep.paragraph_format.space_after = Pt(8 if layout.divider_y is not None else 0)
        if layout.divider_y is not None:
            _set_bottom_border(p_sep, 24, self.HEX_PRIMARY)

        # 3) Contenedor (celda junto a la barra lateral, o el propio documento)
        container, reuse_first = self.document, False
        if layout.bar_w:
            bt = self.document.add_table(rows=1, cols=2)
            bt.alignment = WD_TABLE_ALIGNMENT.CENTER
            _remove_table_borders(bt)
            bar_cm = layout.bar_w / CM
            _set_fixed_table_widths(
                bt, [bar_cm, 17.0 - bar_cm],
                cell_margins={
                    0: no_margins["default"],
                    1: {"top": 0, "bottom": 0, "left": int(BAR_GAP * 20), "right": 0},
                },
            )
            _set_exact_row_height(bt.rows[0], layout.body_h)
            _set_cell_shading(bt.cell(0, 0), self.HEX_SIDEBAR)
            _compact_paragraph(bt.cell(0, 0).paragraphs[0])
            container, reuse_first = bt.cell(0, 1), True

        def _paragraph():
            nonlocal reuse_first
            p = container.paragraphs[0] if reuse_first else container.add_paragraph()
            reuse_first = False
            p.paragraph_format.space_before = Pt(0)
            return p

        def _add_block(placed):
            blk = placed.block
            p = _paragraph()
            p.alignment = align_map[blk.align]
            p.paragraph_format.space_after = Pt(blk.space_after)
            if placed.image is not None:
                _compact_paragraph(p)
                self._add_cover_picture(p, placed.image, "imagen de portada")
                return
            color = self._cover_block_rgb(blk.color)
            p.paragraph_format.line_spacing_rule = (
                WD_LINE_SPACING.AT_LEAST if placed.icon_h else WD_LINE_SPACING.EXACTLY
            )
            p.paragraph_format.line_spacing = Pt(placed.line_height)
            if placed.icon_h:
                run_icon = p.add_run()
                run_icon.font.size = Pt(blk.font_size)
                if add_icon_to_run(run_icon, blk.icon, placed.icon_h, f"#{color}"):
                    p.add_run("\u00a0\u00a0").font.size = Pt(blk.font_size)
            r = p.add_run("\n".join(placed.lines))
            r.bold = bool(blk.bold)
            r.italic = bool(blk.italic)
            r.font.size = Pt(blk.font_size)
            r.font.color.rgb = color

        for placed in layout.top:
            _add_block(placed)
        p_img = _paragraph()
        p_img.alignment = align_map[self.cover.structure_align]
        _compact_paragraph(p_img)
        p_img.paragraph_format.space_before = Pt(layout.gap)
        p_img.paragraph_format.space_after = Pt(layout.gap)
        self._add_cover_picture(p_img, layout.structure, "estructura 3D extruida")
        for placed in layout.bottom:
            _add_block(placed)

    def _cover_block_rgb(self, color_spec: str) -> RGBColor:
        spec = str(color_spec or "dark").strip().lower()
        if spec == "accent":
            return self.COLOR_PRIMARY
        if spec == "muted":
            return RGBColor(75, 85, 99)
        if spec == "dark":
            return RGBColor(20, 24, 31)
        return RGBColor(*_hex_to_rgb_tuple(spec, (20, 24, 31)))

    def _add_cover_picture(self, paragraph, img, label: str):
        self._insert_image_safe(paragraph, img.path, img.w / CM, img.h / CM, label)

    def _add_horizontal_line(self, thick=False):
        p = self.document.add_paragraph()
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(10)
        _set_bottom_border(p, 24 if thick else 6, self.HEX_PRIMARY)

    # ------------------------------------------------------------------
    #  ENCABEZADO Y PIE DE PÁGINA (PÁGINAS 2+)
    # ------------------------------------------------------------------
    def _setup_header_footer(self):
        section = self.document.sections[0]
        header = section.header
        header.is_linked_to_previous = False
        for p in header.paragraphs:
            p.clear()

        p_header = header.paragraphs[0]
        p_header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        logo_ok = self._insert_image_safe(
            p_header, self.cover.primary_logo_path, 4.5, 1.3, "logo encabezado"
        )
        if not logo_ok and self.cover.company_name:
            run_name = p_header.add_run(self.cover.company_name)
            run_name.bold = True
            run_name.font.size = Pt(10)
            run_name.font.color.rgb = self.COLOR_PRIMARY

        p_sub = header.add_paragraph()
        p_sub.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        run_sub = p_sub.add_run(f"{self.meta.project_name} | Memoria de Cálculo E.030")
        run_sub.font.name = "Calibri Light"
        run_sub.font.size = Pt(8)
        run_sub.font.color.rgb = RGBColor(120, 120, 120)

        footer = section.footer
        footer.is_linked_to_previous = False
        p = footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER

        def _append_field(paragraph, field_name):
            run = paragraph.add_run()
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(110, 110, 110)
            fld1 = OxmlElement("w:fldChar")
            fld1.set(qn("w:fldCharType"), "begin")
            instr = OxmlElement("w:instrText")
            instr.set(qn("xml:space"), "preserve")
            instr.text = f" {field_name} "
            fld2 = OxmlElement("w:fldChar")
            fld2.set(qn("w:fldCharType"), "end")
            run._r.extend([fld1, instr, fld2])

        prefix = p.add_run(f"{self.meta.code_project}  |  Página ")
        prefix.font.size = Pt(9)
        prefix.font.color.rgb = RGBColor(110, 110, 110)
        _append_field(p, "PAGE")
        mid = p.add_run(" de ")
        mid.font.size = Pt(9)
        mid.font.color.rgb = RGBColor(110, 110, 110)
        _append_field(p, "NUMPAGES")

    def _format_table_header(self, row):
        for cell in row.cells:
            _set_cell_shading(cell, self.COLOR_HEADER_BG)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if p.runs:
                p.runs[0].bold = True
                p.runs[0].font.color.rgb = self.COLOR_PRIMARY

    # ------------------------------------------------------------------
    #  SECCIONES DEL REPORTE
    # ------------------------------------------------------------------
    def add_introduction_section(self):
        self._next_chapter("Introducción y Generalidades")
        ubicacion = self.meta.get_full_location()
        p_intro = self.document.add_paragraph()
        p_intro.paragraph_format.space_after = Pt(6)
        p_intro.add_run("El presente documento corresponde a la Memoria de Cálculo Estructural del proyecto ")
        run_proj = p_intro.add_run(f'"{self.meta.project_name}"')
        run_proj.bold = True
        p_intro.add_run(
            f", ubicado en {ubicacion}. El análisis sismorresistente se realiza de acuerdo con la "
            f"{NORMA_REFERENCIA} del Reglamento Nacional de Edificaciones del Perú."
        )
        self.document.add_paragraph(
            "Este informe presenta los parámetros de diseño sísmico adoptados, el espectro de respuesta, "
            "el análisis modal, la verificación de derivas laterales, el análisis de irregularidades en "
            "altura y planta, y la clasificación del sistema estructural conforme a la norma vigente."
        ).paragraph_format.space_after = Pt(12)

        ch_params = self._next_chapter("Parámetros de Diseño Sismorresistente (Norma E.030)")
        self.document.add_paragraph(
            "Los parámetros sísmicos se determinan según zonificación, perfil de suelo, categoría de "
            "edificación y sistema estructural del proyecto:"
        )
        s_note = " (EMS manual)" if getattr(self.meta, "s_manual", None) is not None else ""
        params_data = [
            ("Zona Sísmica", str(self.meta.seismic_zone)),
            ("Factor de Zona (Z)", str(self.meta.z_factor)),
            ("Categoría de Uso", str(self.meta.occupancy_category)),
            ("Factor de Uso (U)", str(self.meta.u_factor)),
            ("Perfil de Suelo", f"{self.meta.soil_profile}{s_note}"),
            ("Factor de Suelo (S)", str(self.meta.s_factor)),
            ("Periodo Tp (s)", str(self.meta.tp)),
            ("Periodo Tl (s)", str(self.meta.tl)),
            ("Límite de Deriva", f"{getattr(self.meta, 'drift_limit', 0.007):.4f}"),
        ]
        table = self.document.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.rows[0].cells[0].text = "Parámetro"
        table.rows[0].cells[1].text = "Valor"
        self._format_table_header(table.rows[0])
        for param_name, param_val in params_data:
            row_cells = table.add_row().cells
            row_cells[0].text = param_name
            row_cells[1].text = param_val
            row_cells[1].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _apply_table_pagination(table)

        self.document.add_paragraph()
        self.document.add_heading(f"{ch_params}.1. Factores de Reducción Sísmica", level=2)
        table2 = self.document.add_table(rows=3, cols=7)
        table2.style = "Table Grid"
        table2.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(["Dirección", "Sistema Estructural", "R₀", "Ia", "Ip", "R", "Sa máx (g)"]):
            table2.cell(0, i).text = h
        self._format_table_header(table2.rows[0])

        z, u, s = float(self.meta.z_factor), float(self.meta.u_factor), float(self.meta.s_factor)
        for row_idx, (lbl, sys_name, r0, ia, ip, rf) in enumerate([
            ("X-X", self.meta.system_x, self.meta.r0_x, self.meta.ia_x, self.meta.ip_x, self.meta.rx),
            ("Y-Y", self.meta.system_y, self.meta.r0_y, self.meta.ia_y, self.meta.ip_y, self.meta.ry),
        ], start=1):
            sa = (z * u * 2.5 * s / rf) if rf > 0 else 0.0
            vals = [lbl, str(sys_name), f"{r0:g}", f"{ia:.2f}", f"{ip:.2f}", f"{rf:.2f}", f"{sa:.4f}"]
            for c_idx, v in enumerate(vals):
                table2.cell(row_idx, c_idx).text = v
                table2.cell(row_idx, c_idx).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _apply_table_pagination(table2)
        self.document.add_page_break()

    def add_spectrum_section(self, image_path):
        ch = self._next_chapter(f"Espectro de Pseudo-Aceleraciones (NTE {NORMA_LABEL})")
        table = self.document.add_table(rows=2, cols=4)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(["Zona (Z)", "Uso (U)", "Suelo (S)", "Perfil"]):
            table.cell(0, i).text = h
        self._format_table_header(table.rows[0])
        for i, val in enumerate([
            str(self.meta.z_factor), str(self.meta.u_factor),
            str(self.meta.s_factor), str(self.meta.soil_profile),
        ]):
            table.cell(1, i).text = val
            table.cell(1, i).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _apply_table_pagination(table)

        self.document.add_paragraph()
        table2 = self.document.add_table(rows=3, cols=6)
        table2.style = "Table Grid"
        table2.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(["Dirección", "R₀", "Ia", "Ip", "R", "Sa máx (g)"]):
            table2.cell(0, i).text = h
        self._format_table_header(table2.rows[0])
        z, u, s = float(self.meta.z_factor), float(self.meta.u_factor), float(self.meta.s_factor)
        for r_idx, (label, r0, ia, ip, rf) in enumerate([
            ("X-X", self.meta.r0_x, self.meta.ia_x, self.meta.ip_x, self.meta.rx),
            ("Y-Y", self.meta.r0_y, self.meta.ia_y, self.meta.ip_y, self.meta.ry),
        ], start=1):
            sa = (z * u * 2.5 * s / rf) if rf > 0 else 0.0
            for c_idx, v in enumerate([label, f"{r0:g}", f"{ia:.2f}", f"{ip:.2f}", f"{rf:.2f}", f"{sa:.4f}"]):
                table2.cell(r_idx, c_idx).text = v
                table2.cell(r_idx, c_idx).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _apply_table_pagination(table2)

        p = self.document.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.add_run("Periodos definidos por el perfil de suelo:\n").bold = True
        p.add_run(f"Tp = {self.meta.tp} s   |   Tl = {self.meta.tl} s")

        self.document.add_heading(f"{ch}.1. Espectro de Pseudo-Aceleraciones", level=2)
        if image_path:
            p_pic = self.document.add_paragraph()
            p_pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
            self._insert_image_safe(p_pic, image_path, 15.5, 10.5, "espectro E.030")
        self.document.add_page_break()

    def add_modal_section(self, data, graph_image=None):
        if not data:
            return
        self._next_chapter("Análisis Modal")
        self.document.add_paragraph(
            "En la siguiente tabla se muestran los resultados del Porcentaje de Participación "
            "de Masa Modal extraídos de ETABS."
        )
        p_cap = self.document.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.add_run("Tabla. ").bold = True
        p_cap.add_run("Porcentajes de Participación de Masa Modal, PPMM.")

        df = data["df"]
        col_map = {
            "Mode": "Modo", "Period": "Periodo\nseg.",
            "UX": "UX\n%", "UY": "UY\n%", "RZ": "RZ\n%",
            "SumUX": "SumUX\n%", "SumUY": "SumUY\n%", "SumRZ": "SumRZ\n%",
        }
        cols = [c for c in col_map if c in df.columns]
        table = self.document.add_table(rows=1, cols=len(cols))
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, col in enumerate(cols):
            table.cell(0, i).text = col_map[col]
        self._format_table_header(table.rows[0])

        pct_cols = {"UX", "UY", "RZ", "SumUX", "SumUY", "SumRZ"}
        for _, row in df.iterrows():
            rc = table.add_row().cells
            for i, col in enumerate(cols):
                val = row[col]
                if col == "Mode":
                    text = str(int(val))
                elif col == "Period":
                    text = f"{val:.4f}"
                elif col in pct_cols:
                    text = f"{val * 100:.2f}"
                else:
                    text = f"{val:.3f}" if isinstance(val, float) else str(val)
                rc[i].text = text
                rc[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                for run in rc[i].paragraphs[0].runs:
                    run.font.size = Pt(9)
        _apply_table_pagination(table)

        self.document.add_paragraph()
        max_ux = float(data.get("max_ux", 0)) * 100
        max_uy = float(data.get("max_uy", 0)) * 100
        tx = float(data.get("period_x", 0))
        ty = float(data.get("period_y", 0))
        sum_ux = float(df["SumUX"].max()) * 100 if "SumUX" in df.columns and not df.empty else 0.0
        sum_uy = float(df["SumUY"].max()) * 100 if "SumUY" in df.columns and not df.empty else 0.0
        ok_90 = (sum_ux >= 90.0 and sum_uy >= 90.0)

        p_sum = self.document.add_paragraph()
        p_sum.add_run(
            f"El máximo PPMM en Dirección X es {max_ux:.2f}% (Tx = {tx:.4f} s) y en "
            f"Dirección Y es {max_uy:.2f}% (Ty = {ty:.4f} s). "
            f"Masa acumulada: SumUX = {sum_ux:.2f}%, SumUY = {sum_uy:.2f}% → "
        )
        r_ok = p_sum.add_run("CUMPLE ≥ 90% (E.030)" if ok_90 else "NO ALCANZA 90% (E.030)")
        r_ok.bold = True
        r_ok.font.color.rgb = RGBColor(0, 128, 0) if ok_90 else RGBColor(200, 0, 0)

        if graph_image:
            p_g = self.document.add_paragraph()
            p_g.alignment = WD_ALIGN_PARAGRAPH.CENTER
            self._insert_image_safe(p_g, graph_image, 16.0, 9.0, "gráfico modal")
        self.document.add_page_break()

    def _write_drift_block(self, data, graph_image=None, heading_text=None):
        if heading_text:
            self.document.add_heading(heading_text, level=2)

        case_name = data.get("case", "—")
        factor = float(data.get("factor", 1.0))
        p_info = self.document.add_paragraph()
        p_info.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_info.add_run(f"Caso ETABS: {case_name}   |   Factor aplicado: ×{factor:.3f}").font.size = Pt(9.5)

        p = self.document.add_paragraph()
        max_val = float(data["max_drift"])
        limit = float(data["limit"])
        status = "CUMPLE" if max_val <= limit else "NO CUMPLE"
        color = RGBColor(0, 128, 0) if status == "CUMPLE" else RGBColor(200, 0, 0)
        run = p.add_run(f"{status} (Máx: {max_val:.5f} vs Límite: {limit:.4f})")
        run.bold = True
        run.font.color.rgb = color
        run.font.size = Pt(13)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER

        img = graph_image if (graph_image and os.path.exists(graph_image)) else data.get("image_path")
        if img:
            p_g = self.document.add_paragraph()
            p_g.alignment = WD_ALIGN_PARAGRAPH.CENTER
            self._insert_image_safe(p_g, img, 14.5, 11.0, f"gráfico derivas {data.get('direction', '')}")

        df = data["df"]
        columns = [("Nivel", "Story", "{}"), ("Deriva", "Drift", "{:.5f}"),
                   ("Límite", "Limit", "{:.4f}"), ("Estado", "Verification", "{}")]
        if {"Deriva ETABS", "Factor"} <= set(df.columns):
            columns[1:1] = [("Deriva ETABS", "Deriva ETABS", "{:.5f}"), ("Factor", "Factor", "×{:.3f}")]
        table = self.document.add_table(rows=1, cols=len(columns))
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, (title, _, _) in enumerate(columns):
            table.cell(0, i).text = title
        self._format_table_header(table.rows[0])
        for _, row in df.iterrows():
            cells = table.add_row().cells
            for cell, (_, col, fmt) in zip(cells, columns):
                cell.text = fmt.format(row[col])
                cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            if row["Verification"] == "NO CUMPLE":
                cells[-1].paragraphs[0].runs[0].font.color.rgb = RGBColor(255, 0, 0)
                cells[-1].paragraphs[0].runs[0].bold = True
        _apply_table_pagination(table)

    def add_drifts_section(self, drift_results, graph_images=None):
        if not drift_results:
            return
        graph_images = graph_images or {}
        dirs = [d for d in ("X", "Y") if drift_results.get(d)]
        if not dirs:
            return
        ch = self._next_chapter("Control de Derivas Laterales")
        for idx, d in enumerate(dirs, start=1):
            self._write_drift_block(
                drift_results[d],
                graph_image=graph_images.get(f"derivas_{d}"),
                heading_text=f"{ch}.{idx}. Control de Derivas – Dirección {d}-{d}",
            )
            self.document.add_paragraph()
        self.document.add_page_break()

    def add_drift_section(self, data, graph_image=None):
        if not data:
            return
        self._next_chapter(f"Control de Derivas – Dirección {data['direction']}")
        self._write_drift_block(data, graph_image=graph_image)
        self.document.add_page_break()

    def add_irregularity_section(self, results, graph_images=None, cases_used=None):
        if not results:
            return
        graph_images = graph_images or {}
        cases_used = cases_used or {}
        valid_items = [(k, v) for k, v in results.items() if not str(k).startswith("_") and isinstance(v, dict)]
        if not valid_items:
            return

        ch = self._next_chapter("Verificación de Irregularidades Estructurales (E.030)")
        self.document.add_paragraph(
            "Verificación automática de irregularidades estructurales a partir de las tablas "
            "extraídas del modelo ETABS."
        )

        section_map = {
            "rigidez": "Irregularidad de Rigidez – Piso Blando",
            "masa": "Irregularidad de Masa o Peso",
            "Masa (Peso)": "Irregularidad de Masa o Peso",
            "torsion": "Irregularidad Torsional",
            "Torsion": "Irregularidad Torsional",
        }

        for sub_idx, (key, res) in enumerate(valid_items, start=1):
            tipo = res.get("type", key)
            direction = res.get("direction", "")
            has_irreg = res.get("has_irregularity", False)
            has_extreme = res.get("has_extreme", False)
            is_informative = res.get("is_informative", False)
            df = res.get("df")

            base_label = section_map.get(tipo, tipo)
            dir_label = f" – Dirección {direction}" if direction and direction not in base_label else ""
            self.document.add_heading(f"{ch}.{sub_idx}. {base_label}{dir_label}", level=2)

            # Trazabilidad del caso ETABS evaluado
            case_note = res.get("used_case")
            if not case_note:
                if key == "masa":
                    case_note = cases_used.get("peso")
                elif key.endswith("_X"):
                    case_note = cases_used.get("sismo_x")
                elif key.endswith("_Y"):
                    case_note = cases_used.get("sismo_y")
            if case_note:
                pc = self.document.add_paragraph()
                rc = pc.add_run(f"Caso ETABS evaluado: {case_note}")
                rc.font.size = Pt(9)
                rc.font.color.rgb = RGBColor(90, 95, 105)

            p = self.document.add_paragraph()
            if is_informative:
                status_text = "INFORMATIVO (Cortante de entrepiso — requiere capacidad resistente)"
                color = RGBColor(30, 64, 175)
            elif has_extreme:
                status_text = "IRREGULAR EXTREMO"
                color = RGBColor(200, 0, 0)
            elif res.get("no_data"):
                status_text = "SIN DATOS (el modelo no tiene losas para evaluar)"
                color = RGBColor(180, 83, 9)
            elif res.get("review_stories") and not has_irreg:
                status_text = "REVISAR (sección neta del diafragma menor que 50%)"
                color = RGBColor(180, 83, 9)
            elif has_irreg:
                status_text = "IRREGULAR"
                color = RGBColor(217, 119, 6)
            else:
                status_text = "REGULAR (Sin irregularidad)"
                color = RGBColor(0, 128, 0)
            run = p.add_run(f"Resultado: {status_text}")
            run.bold = True
            run.font.color.rgb = color
            run.font.size = Pt(11.5)

            img_path = graph_images.get(key)
            if img_path:
                p_g = self.document.add_paragraph()
                p_g.alignment = WD_ALIGN_PARAGRAPH.CENTER
                self._insert_image_safe(p_g, img_path, 15.0, 10.0, f"gráfico {key}")

            if df is not None and not df.empty:
                table = self.document.add_table(rows=1, cols=len(df.columns))
                table.style = "Table Grid"
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                for i, col_name in enumerate(df.columns):
                    table.cell(0, i).text = str(col_name)
                self._format_table_header(table.rows[0])
                for _, row_data in df.iterrows():
                    row_cells = table.add_row().cells
                    for i, val in enumerate(row_data):
                        val_str = str(val)
                        row_cells[i].text = val_str
                        row_cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                        for r in row_cells[i].paragraphs[0].runs:
                            r.font.size = Pt(9)
                        if "NO CUMPLE" in val_str and row_cells[i].paragraphs[0].runs:
                            row_cells[i].paragraphs[0].runs[0].font.color.rgb = RGBColor(255, 0, 0)
                            row_cells[i].paragraphs[0].runs[0].bold = True
                _apply_table_pagination(table)

            if key == "esquinas_entrantes":
                for pk, pv in images_in_story_order(graph_images, "planta_", results):
                    story_label = pk[len("planta_"):].replace("_", " ")
                    p_img = self.document.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    if self._insert_image_safe(p_img, pv, 14.0, 11.0, f"planta {story_label}"):
                        p_cap = self.document.add_paragraph(f"Planta estructural – {story_label}")
                        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        if p_cap.runs:
                            p_cap.runs[0].italic = True
                            p_cap.runs[0].font.size = Pt(9)
            elif key == "discontinuidad_diafragma":
                for pk, pv in images_in_story_order(graph_images, "diafragma_", results):
                    story_label = pk[len("diafragma_"):].replace("_", " ")
                    p_img = self.document.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    if self._insert_image_safe(p_img, pv, 14.0, 11.0, f"diafragma {story_label}"):
                        p_cap = self.document.add_paragraph(f"Diafragma y aberturas – {story_label}")
                        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        if p_cap.runs:
                            p_cap.runs[0].italic = True
                            p_cap.runs[0].font.size = Pt(9)

        self.document.add_page_break()

    def add_system_classification_section(self, system_results, graph_images=None, cases_used=None):
        if not system_results:
            return
        graph_images = graph_images or {}
        cases_used = cases_used or {}
        dirs = [d for d in ("X", "Y") if system_results.get(d)]
        if not dirs:
            return

        ch = self._next_chapter("Clasificación del Sistema Estructural (E.030)")
        self.document.add_paragraph(
            "Clasificación automática del sistema estructural según la distribución de cortante "
            "entre muros estructurales (Piers) y columnas en la base (NTE E.030, Tabla N°8)."
        )
        for idx, d in enumerate(dirs, start=1):
            res = system_results[d]
            self.document.add_heading(f"{ch}.{idx}. Dirección {d}-{d}", level=2)
            case_s = cases_used.get(f"sismo_{d.lower()}")
            if case_s:
                pc = self.document.add_paragraph()
                rc = pc.add_run(f"Caso ETABS evaluado: {case_s}")
                rc.font.size = Pt(9)
                rc.font.color.rgb = RGBColor(90, 95, 105)

            cls_disp = str(res.get("classification", "-")).replace("Porticos", "Pórticos")
            declared = self.meta.system_x if d == "X" else self.meta.system_y
            p = self.document.add_paragraph()
            r_sys = p.add_run(
                f"Sistema detectado: {cls_disp} (R₀ = {res.get('r0', '-')}) — "
                f"Muros en base: {res.get('pct_muros_base', 0):.1f}% | "
                f"Columnas: {res.get('pct_cols_base', 0):.1f}%\n"
            )
            r_sys.bold = True
            r_sys.font.color.rgb = self.COLOR_PRIMARY
            r_dec = p.add_run(f"Sistema declarado en configuración: {declared}")
            r_dec.font.size = Pt(9.5)
            if res.get("note"):
                r_note = p.add_run(f"\nNota: {res['note']}")
                r_note.font.size = Pt(9)
                r_note.italic = True

            img_path = graph_images.get(f"sistema_{d}")
            if img_path:
                p_g = self.document.add_paragraph()
                p_g.alignment = WD_ALIGN_PARAGRAPH.CENTER
                self._insert_image_safe(p_g, img_path, 15.0, 9.5, f"gráfico sistema {d}")

            df = res.get("df")
            if df is not None and not df.empty:
                table = self.document.add_table(rows=1, cols=len(df.columns))
                table.style = "Table Grid"
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                for i, col_name in enumerate(df.columns):
                    table.cell(0, i).text = str(col_name)
                self._format_table_header(table.rows[0])
                for _, row_data in df.iterrows():
                    rc = table.add_row().cells
                    for i, val in enumerate(row_data):
                        rc[i].text = str(val).replace("Porticos", "Pórticos")
                        rc[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                _apply_table_pagination(table)
            self.document.add_paragraph()
        self.document.add_page_break()

    def _add_clean_dataframe_table(self, df, font_size_pt: float = 8.0):
        """Renderiza un DataFrame con anchos proporcionales, márgenes compactos, encabezados repetibles y filas sin corte."""
        if df is None or df.empty:
            p = self.document.add_paragraph("Sin datos disponibles en el modelo.")
            if p.runs:
                p.runs[0].italic = True
                p.runs[0].font.size = Pt(9)
            return None

        col_weights = {
            "Sección": 1.35,
            "Tipo / Forma": 2.25,
            "Dimensiones": 2.45,
            "Material - Resistencia": 3.05,
            "Material": 2.05,
            "Resistencia": 1.55,
            "Recubr.": 1.40,
            "Cant.": 0.90,
            "Área (m²)": 1.30,
            "Peso (tonf)": 1.25,
            "Pisos": 2.10,
            "Categoría": 1.65,
            "Sección / Corte": 1.85,
            "Forma": 2.50,
            "Material / Resistencia": 3.55,
            "Niveles / Presencia": 3.10,
            "Piso / Nivel": 2.20,
            "Secciones Asignadas": 11.20,
        }
        cols = [str(c) for c in df.columns]
        raw_w = [col_weights.get(c, 1.5) for c in cols]
        total_w = sum(raw_w) or 1.0
        col_widths_cm = [17.0 * (w / total_w) for w in raw_w]

        table = self.document.add_table(rows=1, cols=len(cols))
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        # Fijar ancho total y por columna (tblLayout=fixed) para evitar truncamientos en Word/PDF
        tblPr = table._tbl.tblPr
        tblLayout = OxmlElement("w:tblLayout")
        tblLayout.set(qn("w:type"), "fixed")
        tblPr.append(tblLayout)
        tblGrid = table._tbl.tblGrid
        if tblGrid is not None:
            for child in list(tblGrid):
                tblGrid.remove(child)
            for w_cm in col_widths_cm:
                gc = OxmlElement("w:gridCol")
                gc.set(qn("w:w"), str(int(round(w_cm * 567))))
                tblGrid.append(gc)

        def _set_compact_cell_margins(cell, width_cm):
            tcPr = cell._tc.get_or_add_tcPr()
            tcW = tcPr.find(qn("w:tcW"))
            if tcW is None:
                tcW = OxmlElement("w:tcW")
                tcPr.append(tcW)
            tcW.set(qn("w:w"), str(int(round(width_cm * 567))))
            tcW.set(qn("w:type"), "dxa")
            tcMar = OxmlElement("w:tcMar")
            for side, val in (("top", "30"), ("bottom", "30"), ("left", "45"), ("right", "45")):
                m = OxmlElement(f"w:{side}")
                m.set(qn("w:w"), val)
                m.set(qn("w:type"), "dxa")
                tcMar.append(m)
            tcPr.append(tcMar)

        for i, col_name in enumerate(cols):
            cell = table.cell(0, i)
            cell.text = col_name
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            _set_compact_cell_margins(cell, col_widths_cm[i])
        self._format_table_header(table.rows[0])

        for r_idx, (_, row_data) in enumerate(df.iterrows()):
            row_cells = table.add_row().cells
            for i, val in enumerate(row_data):
                val_str = str(val)
                p = row_cells[i].paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                row_cells[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                _set_compact_cell_margins(row_cells[i], col_widths_cm[i])
                run = p.add_run(val_str)
                run.font.size = Pt(font_size_pt)
                low = val_str.lower()
                if "sin sección" in low or "sin propiedad" in low or "no encontrada" in low:
                    run.font.color.rgb = RGBColor(185, 28, 28)
                    run.bold = True
                elif val_str in ("N/D", "No asignado"):
                    run.font.color.rgb = RGBColor(110, 118, 129)
                elif val_str == "En uso":
                    run.font.color.rgb = RGBColor(4, 120, 87)
                    run.bold = True
                if r_idx % 2 == 1:
                    _set_cell_shading(row_cells[i], "F8FAFC")

        for cell in table.rows[0].cells:
            for run in cell.paragraphs[0].runs:
                run.font.size = Pt(max(7.0, font_size_pt))
        _apply_table_pagination(table)
        return table

    def _add_section_cuts_grid_table(self, category: str, items: List[dict], cols: int = 3):
        """Inserta una tabla Word dedicada de cortes gráficos 2D (sin aceros) para una categoría."""
        if not items:
            return None
        col_w_cm = 17.0 / cols
        table = self.document.add_table(rows=1, cols=cols)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        tblPr = table._tbl.tblPr
        tblLayout = OxmlElement("w:tblLayout")
        tblLayout.set(qn("w:type"), "fixed")
        tblPr.append(tblLayout)
        tblGrid = table._tbl.tblGrid
        if tblGrid is not None:
            for child in list(tblGrid):
                tblGrid.remove(child)
            for _ in range(cols):
                gc = OxmlElement("w:gridCol")
                gc.set(qn("w:w"), str(int(round(col_w_cm * 567))))
                tblGrid.append(gc)

        # Encabezado combinado
        hdr_cell = table.cell(0, 0).merge(table.cell(0, cols - 1))
        _set_cell_shading(hdr_cell, self.COLOR_HEADER_BG)
        hp = hdr_cell.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
        hp.paragraph_format.space_before = Pt(2)
        hp.paragraph_format.space_after = Pt(2)
        hr = hp.add_run(f"Cortes de Secciones — {category} ({len(items)})")
        hr.bold = True
        hr.font.size = Pt(9.5)
        hr.font.color.rgb = self.COLOR_PRIMARY

        # Filas de 3 cortes
        for i in range(0, len(items), cols):
            chunk = items[i:i + cols]
            row_cells = table.add_row().cells
            for j in range(cols):
                cell = row_cells[j]
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                tcPr = cell._tc.get_or_add_tcPr()
                tcW = tcPr.find(qn("w:tcW"))
                if tcW is None:
                    tcW = OxmlElement("w:tcW")
                    tcPr.append(tcW)
                tcW.set(qn("w:w"), str(int(round(col_w_cm * 567))))
                tcW.set(qn("w:type"), "dxa")
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(3)
                p.paragraph_format.space_after = Pt(3)
                if j < len(chunk):
                    item = chunk[j]
                    img_p = item.get("image_path", "")
                    if not self._insert_image_safe(p, img_p, col_w_cm - 0.45, 5.6, f"corte {item.get('section_name', '')}"):
                        r = p.add_run(f"{item.get('section_name', 'N/D')}\n{item.get('dimensions', 'N/D')}")
                        r.font.size = Pt(8)
        _apply_table_pagination(table)
        p_sp = self.document.add_paragraph()
        p_sp.paragraph_format.space_after = Pt(4)
        return table

    def add_structural_elements_section(self, elements_results, section_cut_images=None):
        """Agrega el capítulo de Metrado y Propiedades de Elementos Estructurales."""
        if elements_results is None:
            return
        ch = self._next_chapter("Metrado y Propiedades de Elementos Estructurales")

        units_note = str(getattr(elements_results, "units_note", "") or "")
        if units_note:
            pu = self.document.add_paragraph()
            ru = pu.add_run(units_note)
            ru.font.size = Pt(8.5)
            ru.italic = True
            ru.font.color.rgb = RGBColor(90, 95, 105)

        # 1. Materiales
        self.document.add_heading(f"{ch}.1. Propiedades de Materiales Estructurales", level=2)
        self._add_clean_dataframe_table(getattr(elements_results, "df_materials", None), font_size_pt=8.0)

        # 2. Cortes gráficos por categoría (sin aceros) o fallback tabular
        counts = getattr(elements_results, "summary_counts", {}) or {}
        df_ov = getattr(elements_results, "df_sections_overview", None)
        if section_cut_images:
            self.document.add_heading(f"{ch}.2. Cortes Gráficos de Secciones Estructurales (sin aceros)", level=2)
            for cat, items in section_cut_images.items():
                self._add_section_cuts_grid_table(cat, items, cols=3)
            if counts.get("Muros / Placas", 0) == 0:
                pm = self.document.add_paragraph()
                pm.paragraph_format.space_before = Pt(2)
                pm.paragraph_format.space_after = Pt(4)
                rm = pm.add_run("Nota: No se detectaron muros estructurales / placas asignados en el modelo.")
                rm.italic = True
                rm.font.size = Pt(8.0)
                rm.font.color.rgb = RGBColor(90, 95, 105)
        elif df_ov is not None and not df_ov.empty:
            self.document.add_heading(f"{ch}.2. Resumen de Secciones / Cortes del Modelo", level=2)
            self._add_clean_dataframe_table(df_ov, font_size_pt=7.5)
            if counts.get("Muros / Placas", 0) == 0:
                pm = self.document.add_paragraph()
                pm.paragraph_format.space_before = Pt(2)
                pm.paragraph_format.space_after = Pt(4)
                rm = pm.add_run("Nota: No se detectaron muros estructurales / placas asignados en el modelo.")
                rm.italic = True
                rm.font.size = Pt(8.0)
                rm.font.color.rgb = RGBColor(90, 95, 105)

        # 3. Elementos agrupados por categoría (sin columna ambigua Long. (m))
        df_by_cat = getattr(elements_results, "df_elements_by_category", {}) or {}
        len_notes = getattr(elements_results, "category_length_notes", {}) or {}
        if df_by_cat:
            self.document.add_heading(f"{ch}.3. Elementos Estructurales Agrupados por Categoría", level=2)
            for cat, df_cat in df_by_cat.items():
                cnt = counts.get(cat, len(df_cat))
                p_cat = self.document.add_paragraph()
                p_cat.paragraph_format.space_before = Pt(6)
                p_cat.paragraph_format.space_after = Pt(3)
                p_cat.paragraph_format.keep_with_next = True
                rc = p_cat.add_run(f"{cat} — {cnt} elemento(s) asignado(s)")
                rc.bold = True
                rc.font.size = Pt(10)
                rc.font.color.rgb = self.COLOR_PRIMARY
                self._add_clean_dataframe_table(df_cat, font_size_pt=7.0)
                if cat in len_notes:
                    pln = self.document.add_paragraph()
                    pln.paragraph_format.space_before = Pt(2)
                    pln.paragraph_format.space_after = Pt(4)
                    rln = pln.add_run(f"Nota de metrado: {len_notes[cat]}")
                    rln.italic = True
                    rln.font.size = Pt(8.0)
                    rln.font.color.rgb = RGBColor(90, 95, 105)

        # 4. Consolidado por piso / nivel
        df_story = getattr(elements_results, "df_story_summary", None)
        if df_story is not None and not df_story.empty:
            self.document.add_heading(f"{ch}.4. Distribución Consolidada por Piso / Nivel", level=2)
            self._add_clean_dataframe_table(df_story, font_size_pt=8.0)

        # Registrar advertencia interna en el borrador si existen elementos sin asignar
        df_un = getattr(elements_results, "df_unassigned", None)
        if df_un is not None and not df_un.empty:
            self.warnings.append(
                f"Metrado: {len(df_un)} elemento(s) sin sección o propiedad definida."
            )

        self.document.add_page_break()

    def add_conclusions_section(self, conclusiones):
        if not conclusiones:
            return
        ch = self._next_chapter("Conclusiones y Recomendaciones")
        sub = 0
        for key, label in (
            ("derivas", "Control de Derivas Laterales"),
            ("irregularidades", "Verificación de Irregularidades"),
            ("recomendaciones", "Recomendaciones"),
        ):
            items = conclusiones.get(key, [])
            if not items:
                continue
            sub += 1
            self.document.add_heading(f"{ch}.{sub}. {label}", level=2)
            for texto in items:
                p = self.document.add_paragraph(texto)
                p.paragraph_format.space_after = Pt(6)
                if "ADVERTENCIA CRÍTICA" in texto:
                    for run in p.runs:
                        run.font.color.rgb = RGBColor(200, 0, 0)
                        run.bold = True
                elif texto.startswith("ADVERTENCIA"):
                    for run in p.runs:
                        run.font.color.rgb = RGBColor(200, 100, 0)

    # ------------------------------------------------------------------
    #  EXPORTACIÓN UNIFICADA (.docx / .pdf / ambos)
    # ------------------------------------------------------------------
    def save_docx(self, docx_path: str) -> str:
        """Guarda de forma atómica: si algo falla, el archivo anterior queda intacto."""
        abs_path = os.path.abspath(docx_path)
        with atomic_target(abs_path) as tmp:
            self.document.save(tmp)
            _check_docx(tmp)
        return abs_path

    def export(self, output_dir: str, filename_base: str, fmt: str = "docx") -> Dict[str, object]:
        """
        Exporta el reporte en el formato solicitado ('docx', 'pdf' o 'both').
        Retorna {'docx': path|None, 'pdf': path|None, 'warnings': list, 'errors': list}.
        """
        result = {"docx": None, "pdf": None, "warnings": list(self.warnings), "errors": []}
        safe_base = ReportConfigManager.sanitize_filename(filename_base)
        ok_dir, dir_or_err = ReportConfigManager.validate_output_dir(output_dir)
        if not ok_dir:
            result["errors"].append(dir_or_err)
            return result

        target_docx = os.path.join(dir_or_err, f"{safe_base}.docx")
        target_pdf = os.path.join(dir_or_err, f"{safe_base}.pdf")
        fmt = (fmt or "docx").strip().lower()

        if fmt in ("docx", "both"):
            try:
                result["docx"] = self.save_docx(target_docx)
            except PermissionError:
                result["errors"].append(f"El archivo está abierto en otro programa:\n{target_docx}")
                return result
            except Exception as e:
                result["errors"].append(f"No se pudo guardar el archivo Word: {e}")
                return result

        if fmt in ("pdf", "both"):
            src_docx = result["docx"]
            tmp_docx = None
            if not src_docx:
                tmp_docx = os.path.join(tempfile.gettempdir(), f"{safe_base}_tmp.docx")
                try:
                    src_docx = self.save_docx(tmp_docx)
                except Exception as e:
                    result["errors"].append(f"No se pudo preparar borrador para PDF: {e}")
                    return result

            ok_pdf, pdf_or_err = PdfExporter.convert_docx_to_pdf(src_docx, target_pdf)
            if ok_pdf:
                result["pdf"] = pdf_or_err
            else:
                result["errors"].append(pdf_or_err)

            if tmp_docx and os.path.isfile(tmp_docx):
                try:
                    os.remove(tmp_docx)
                except Exception:
                    pass

        return result

    @staticmethod
    def export_from_draft_docx(
        draft_docx_path: str,
        output_dir: str,
        filename_base: str,
        fmt: str = "docx",
        draft_pdf_path: Optional[str] = None,
    ) -> Dict[str, object]:
        """
        Exporta desde un .docx borrador ya validado. Si `draft_pdf_path` es el PDF de la vista
        fiel del mismo borrador, se reutiliza en vez de convertir otra vez.
        """
        result = {"docx": None, "pdf": None, "warnings": [], "errors": []}
        if not draft_docx_path or not os.path.isfile(draft_docx_path):
            result["errors"].append("El archivo borrador no existe. Genere primero la vista previa.")
            return result

        ok_dir, dir_or_err = ReportConfigManager.validate_output_dir(output_dir)
        if not ok_dir:
            result["errors"].append(dir_or_err)
            return result

        safe_base = ReportConfigManager.sanitize_filename(filename_base)
        fmt = (fmt or "docx").strip().lower()
        target_docx = os.path.join(dir_or_err, f"{safe_base}.docx")
        target_pdf = os.path.join(dir_or_err, f"{safe_base}.pdf")

        if fmt in ("docx", "both"):
            try:
                with atomic_target(target_docx) as tmp:
                    shutil.copyfile(draft_docx_path, tmp)
                    _check_docx(tmp)
                result["docx"] = target_docx
            except PermissionError:
                result["errors"].append(f"Cierre el archivo antes de sobrescribir:\n{target_docx}")
                return result
            except Exception as e:
                result["errors"].append(f"No se pudo copiar el archivo Word: {e}")
                return result

        if fmt in ("pdf", "both"):
            if draft_pdf_path and os.path.isfile(draft_pdf_path):
                try:
                    with atomic_target(target_pdf) as tmp:
                        shutil.copyfile(draft_pdf_path, tmp)
                    ok_pdf, pdf_or_err = True, target_pdf
                except OSError as e:
                    ok_pdf, pdf_or_err = False, f"Cierre el archivo antes de sobrescribir:\n{target_pdf}\n({e})"
            else:
                ok_pdf, pdf_or_err = PdfExporter.convert_docx_to_pdf(draft_docx_path, target_pdf)
            if ok_pdf:
                result["pdf"] = pdf_or_err
            else:
                result["errors"].append(pdf_or_err)

        return result

    def save_and_convert(self, filename_base):
        """Compatibilidad legacy: guarda Word y PDF en REPORTS_DIR."""
        res = self.export(REPORTS_DIR, filename_base, fmt="both")
        if res["pdf"]:
            return res["pdf"]
        return res["docx"]
