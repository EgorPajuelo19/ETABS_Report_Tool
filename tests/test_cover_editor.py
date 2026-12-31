"""
test_cover_editor.py
Portada personalizada: maquetación única, íconos vectoriales, exportación atómica y editor.
"""
import io
import json
import os
import sys
import zipfile

import pytest
from docx import Document
from docx.shared import Pt
from PIL import Image, ImageChops

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.project_data import ProjectMetadata
from config.report_config import (
    BLOCK_STYLES, CoverConfig, CoverTextBlock, ExportConfig, ReportConfigManager, metadata_blocks,
)
from report import pdf_exporter, report_builder
from report.cover_icons import ICON_LABELS, icon_problem, render_icon
from report.cover_layout import CM, compute_cover_layout
from report.cover_preview import (
    apply_preview_theme, images_in_story_order, render_cover_preview_image, resolve_block_text,
)
from report.report_builder import ReportBuilder
from utils.atomic_io import atomic_target, atomic_write_json


@pytest.fixture
def img3d(tmp_path):
    p = tmp_path / "m3d.png"
    Image.new("RGB", (800, 600), (40, 90, 200)).save(p)
    return str(p)


@pytest.fixture
def sello(tmp_path):
    p = tmp_path / "sello.png"
    Image.new("RGB", (300, 300), (200, 30, 30)).save(p)
    return str(p)


def _layout(cover, meta=None):
    meta = meta or ProjectMetadata()
    cover = cover.normalized()
    return compute_cover_layout(cover, lambda t: resolve_block_text(t, cover, meta), cover.structure_image_path)


def _cover(img3d, blocks, **kw):
    return CoverConfig(template_id="personalizada", structure_image_path=img3d, custom_blocks=blocks, **kw)


# ── Maquetación ───────────────────────────────────────────────────────
def test_elementos_en_orden_sin_solaparse_y_dentro_de_la_pagina(img3d, sello):
    lay = _layout(_cover(img3d, [
        CoverTextBlock(text="Título", font_size=20), CoverTextBlock(text="Sub", font_size=12),
        CoverTextBlock(kind="image", image_path=sello, zone="bottom", image_height_cm=3.0),
        *metadata_blocks(),
    ], show_sidebar_bar=True, primary_logo_path=sello))
    ys = [(b.y, b.y + b.height) for b in lay.top]
    ys += [(lay.structure.y, lay.structure.y + lay.structure.h)]
    ys += [(b.y, b.y + b.height) for b in lay.bottom]
    for (_, fin), (ini, _) in zip(ys, ys[1:]):
        assert ini >= fin - 0.01
    assert ys[0][0] >= lay.body_y and ys[-1][1] <= lay.body_y + lay.body_h + 0.01
    assert not lay.overflow and lay.warnings == []


def test_imagen_3d_se_reduce_y_avisa_si_no_cabe(img3d):
    pocas = _layout(_cover(img3d, [CoverTextBlock(text="A")]))
    muchas = _layout(_cover(img3d, [CoverTextBlock(text="A", font_size=20) for _ in range(18)]))
    demasiadas = _layout(_cover(img3d, [CoverTextBlock(text="A", font_size=28) for _ in range(30)]))
    assert muchas.structure.h < pocas.structure.h and not muchas.overflow
    assert demasiadas.overflow and "no cabe en una página" in demasiadas.warnings[-1]


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_alineacion_independiente_de_la_imagen_3d(img3d, align):
    lay = _layout(_cover(img3d, [], structure_align=align))
    izq, der = lay.structure.x - lay.text_x, lay.text_x + lay.text_w - lay.structure.x - lay.structure.w
    assert {"left": izq == pytest.approx(0), "right": der == pytest.approx(0), "center": izq == pytest.approx(der)}[align]


def test_archivos_ausentes_se_informan(img3d):
    lay = _layout(_cover(img3d, [CoverTextBlock(kind="image", image_path="no.png"),
                                 CoverTextBlock(text="x", icon="no.svg")], primary_logo_path="tampoco.png"))
    assert len(lay.warnings) == 3 and len(lay.top) == 1


# ── Íconos ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", list(ICON_LABELS))
def test_iconos_incluidos_escalan_y_se_recolorean(name):
    for size in (16, 400):
        img = render_icon(name, size, "#5500ff")
        assert img.height == size and img.getchannel("A").getextrema()[1] == 255
    opacos = [c for n, c in img.getcolors(1 << 20) if c[3] == 255]
    assert opacos == [(85, 0, 255, 255)]


def test_iconos_del_usuario(tmp_path):
    chico, svg, roto = tmp_path / "c.png", tmp_path / "u.svg", tmp_path / "r.svg"
    Image.new("RGBA", (12, 12), (255, 0, 0, 255)).save(chico)
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 5"><rect width="10" height="5" fill="#00ff00"/></svg>')
    roto.write_text("esto no es svg")
    assert "baja resolución" in icon_problem(str(chico), 11)
    assert icon_problem(str(svg), 11) == "" and render_icon(str(svg), 50, "#000000").size == (100, 50)
    assert "SVG no válido" in icon_problem(str(roto), 11)


def test_docx_incrusta_vector_y_png_de_respaldo(tmp_path, img3d):
    out = tmp_path / "p.docx"
    rb = ReportBuilder(ProjectMetadata(), cover_config=_cover(img3d, metadata_blocks()))
    rb.save_docx(str(out))
    with zipfile.ZipFile(out) as z:
        svgs = [n for n in z.namelist() if n.endswith(".svg")]
        assert len(svgs) == 5 and b"<svg" in z.read(svgs[0])
        assert b'image/svg+xml' in z.read("[Content_Types].xml")
        assert z.read("word/document.xml").count(b"svgBlip") == 5
        pngs = [Image.open(io.BytesIO(z.read(n))) for n in z.namelist() if n.endswith(".png")]
    assert min(p.height for p in pngs) >= 80      # 11 pt a 600 ppp ≈ 92 px
    textos = [p.text for p in Document(str(out)).paragraphs]
    assert any("Norma: NTE E.030-2026" in t for t in textos)
    assert rb.warnings == []


# ── Vista previa = .docx ──────────────────────────────────────────────
def test_docx_usa_las_medidas_del_layout(tmp_path, img3d):
    largo = "Memoria de cálculo de un proyecto con un nombre muy largo que necesita varias líneas en la portada del informe"
    cover = _cover(img3d, [CoverTextBlock(text=largo, font_size=18), CoverTextBlock(text="Pie", zone="bottom")],
                   show_sidebar_bar=True, sidebar_width_pt=20, structure_align="right")
    lay = _layout(cover)
    rb = ReportBuilder(ProjectMetadata(), cover_config=cover)
    tabla = rb.document.tables[-1]
    assert tabla.rows[0].height.pt == pytest.approx(lay.body_h, abs=0.1)
    ps = tabla.cell(0, 1).paragraphs
    assert len(lay.top[0].lines) > 1 and ps[0].text.split("\n") == lay.top[0].lines
    assert ps[0].paragraph_format.line_spacing.pt == pytest.approx(lay.top[0].line_height, abs=0.1)
    assert ps[1].paragraph_format.space_before.pt == pytest.approx(lay.gap, abs=0.1)
    img = rb.document.inline_shapes[-1]
    assert (img.width.pt, img.height.pt) == pytest.approx((lay.structure.w, lay.structure.h), abs=0.5)


def test_vista_previa_escala_y_cambia_con_la_alineacion(img3d):
    def render(align, w=520):
        c = _cover(img3d, [CoverTextBlock(text="HOLA", align=align, font_size=28)])
        return render_cover_preview_image(c, ProjectMetadata(), w, int(w * 297 / 210))
    izq, der = render("left"), render("right")
    assert ImageChops.difference(izq, der).getbbox() is not None
    assert render("left", 1040).size == (1040, 1470)


def test_tema_claro_invierte_fondo_y_texto():
    src = '<td bgcolor="#0D1117" style="color:#e6edf3">x</td>'
    assert apply_preview_theme(src, "dark") == src
    claro = apply_preview_theme(src, "light")
    assert "#f6f8fa" in claro and "#1f2328" in claro and "0D1117" not in claro


def test_plantas_en_orden_de_piso():
    irreg = {"_plan_per_story": {"Piso 10": 1, "Piso 9": 1, "Piso 2": 1}}
    imgs = {"planta_Piso_2": "b", "planta_Piso_10": "a", "planta_Piso_9": "c", "derivas_X": "z"}
    assert [k for k, _ in images_in_story_order(imgs, "planta_", irreg)] == ["planta_Piso_10", "planta_Piso_9", "planta_Piso_2"]


# ── Persistencia ──────────────────────────────────────────────────────
def test_config_conserva_campos_nuevos_y_lee_v2(tmp_path):
    f, c = str(tmp_path / "r.json"), str(tmp_path / "c.json")
    cfg = ExportConfig(cover=CoverConfig(structure_align="right", custom_blocks=[
        CoverTextBlock(text="a", icon="fecha", space_after=9), CoverTextBlock(kind="image", image_path="s.png", image_height_cm=99)]))
    cfg.preview_theme = "light"
    ReportConfigManager.save(cfg, f, c)
    r = ReportConfigManager.load(f, c)
    assert r.preview_theme == "light" and r.cover.structure_align == "right"
    assert (r.cover.custom_blocks[0].icon, r.cover.custom_blocks[0].space_after) == ("fecha", 9)
    assert r.cover.custom_blocks[1].image_height_cm == 8.0
    v2 = ExportConfig.from_dict({"version": 2, "cover": {"custom_blocks": [{"text": "x", "zone": "top"}]}})
    assert v2.cover.custom_blocks[0].kind == "text" and v2.preview_theme == "dark"


# ── Escritura atómica ─────────────────────────────────────────────────
def test_fallo_al_escribir_conserva_el_archivo_anterior(tmp_path):
    f = tmp_path / "cfg.json"
    atomic_write_json(str(f), {"a": 1})
    with pytest.raises(TypeError):
        atomic_write_json(str(f), {"a": object()})
    with pytest.raises(RuntimeError):
        with atomic_target(str(f)) as tmp:
            open(tmp, "w").write("a medias")
            raise RuntimeError
    assert json.loads(f.read_text()) == {"a": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["cfg.json"]


def test_exportacion_no_reemplaza_con_un_borrador_danado(tmp_path):
    bueno, danado, out = tmp_path / "b.docx", tmp_path / "d.docx", tmp_path / "out"
    Document().save(str(bueno))
    danado.write_bytes(bueno.read_bytes()[:2000])
    r1 = ReportBuilder.export_from_draft_docx(str(bueno), str(out), "mc")
    original = (out / "mc.docx").read_bytes()
    r2 = ReportBuilder.export_from_draft_docx(str(danado), str(out), "mc")
    assert r1["docx"] and not r1["errors"]
    assert r2["errors"] and r2["docx"] is None
    assert (out / "mc.docx").read_bytes() == original
    assert [p.name for p in out.iterdir()] == ["mc.docx"]


def test_pdf_de_vista_fiel_se_reutiliza_y_error_parcial_se_informa(tmp_path, monkeypatch):
    docx, pdf = tmp_path / "b.docx", tmp_path / "b.pdf"
    Document().save(str(docx))
    pdf.write_bytes(b"%PDF-1.7 fiel")
    conv = pdf_exporter.PdfExporter
    monkeypatch.setattr(conv, "convert_docx_to_pdf", staticmethod(lambda *a: (False, "Word no disponible")))
    r = ReportBuilder.export_from_draft_docx(str(docx), str(tmp_path / "o1"), "mc", "both", str(pdf))
    assert not r["errors"] and (tmp_path / "o1" / "mc.pdf").read_bytes() == b"%PDF-1.7 fiel"
    r = ReportBuilder.export_from_draft_docx(str(docx), str(tmp_path / "o2"), "mc", "both")
    assert r["docx"] and r["pdf"] is None and r["errors"] == ["Word no disponible"]


# ── Editor ────────────────────────────────────────────────────────────
@pytest.fixture
def win(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    import gui.main_window as mw

    base = tmp_path / "app"
    base.mkdir()
    monkeypatch.setattr(mw, "LAST_SESSION_PATH", str(base / "s.json"))
    monkeypatch.setattr(mw, "COMPANY_PROFILE_PATH", str(base / "c.json"))
    monkeypatch.setattr(mw, "REPORT_CONFIG_PATH", str(base / "r.json"))
    monkeypatch.setattr(mw, "get_image_path", lambda f: str(base / f))
    app = QApplication.instance() or QApplication([])
    w = mw.MainWindow()
    w.mw = mw
    w.page_report.combo_template.setCurrentIndex(w.page_report.combo_template.findData("personalizada"))
    yield w
    w.close()
    app.processEvents()


def _elegir(monkeypatch, w, path):
    monkeypatch.setattr(w.mw.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(path), "")))


def test_editor_agrega_datos_estilo_icono_y_sello(win, monkeypatch, sello):
    pr, blocks = win.page_report, win.report_config.cover.custom_blocks
    n = len(blocks)
    pr.btn_block_add_meta.click()
    assert [b.icon for b in blocks[n:]] == ["norma", "proyecto", "ubicacion", "fecha", "codigo"]

    pr.combo_block_style.setCurrentIndex(pr.combo_block_style.findData("titulo"))
    pr.combo_block_style.activated.emit(0)
    assert (blocks[n].font_size, blocks[n].bold) == (BLOCK_STYLES["titulo"]["font_size"], True)
    pr.combo_block_icon.setCurrentIndex(pr.combo_block_icon.findData("cliente"))
    pr.combo_block_icon.activated.emit(0)
    assert blocks[n].icon == "cliente"
    pr.spin_block_space.setValue(12)
    assert blocks[n].space_after == 12

    _elegir(monkeypatch, win, sello)
    pr.btn_block_add_image.click()
    blocks = win.report_config.cover.custom_blocks
    assert blocks[-1].kind == "image" and not pr.block_image_row.isHidden() and pr.txt_block_text.isHidden()
    pr.spin_block_image_h.setValue(3.4)
    assert blocks[-1].image_height_cm == 3.4
    assert "página" in pr.lbl_cover_fit.text()


def test_logo_se_copia_junto_a_la_configuracion(win, monkeypatch, sello):
    _elegir(monkeypatch, win, sello)
    win.page_report.btn_select_logo.click()
    os.remove(sello)
    cfg = ReportConfigManager.load(win.mw.REPORT_CONFIG_PATH, win.mw.COMPANY_PROFILE_PATH)
    assert os.path.isfile(cfg.cover.primary_logo_path)
    assert os.path.join("data", "branding") in cfg.cover.primary_logo_path


def test_arrastrar_reordena_los_bloques(win):
    lw, blocks = win.page_report.list_cover_blocks, win.report_config.cover.custom_blocks
    antes = [b.text for b in blocks]
    from PyQt6.QtCore import QModelIndex
    assert lw.model().moveRow(QModelIndex(), 0, QModelIndex(), 3)
    assert [b.text for b in blocks] == [antes[1], antes[2], antes[0]] + antes[3:]


def test_exportar_confirma_destino_y_permite_cambiarlo(win, monkeypatch, tmp_path):
    infos = []
    monkeypatch.setattr(win.mw.QMessageBox, "information", staticmethod(lambda *a: infos.append(a[2])))
    win.report_config.default_output_dir = str(tmp_path / "uno")
    win.page_report.combo_export_format.setCurrentIndex(0)
    monkeypatch.setattr(win, "_confirm_export_target", lambda *a: "cancel")
    win.export_report_final()
    assert not (tmp_path / "uno").exists()

    respuestas = iter(["change", "ok"])
    monkeypatch.setattr(win, "_confirm_export_target", lambda *a: next(respuestas))
    monkeypatch.setattr(win.mw.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(tmp_path / "dos" / "Informe v1.2"), "")))
    win.export_report_final()
    assert (tmp_path / "dos" / "Informe v1.2.docx").is_file() and "Informe v1.2" in infos[0]


def test_tema_de_vista_previa_se_guarda(win):
    fondo = win.page_report.doc_preview_browser.styleSheet()
    win.page_report.btn_theme.click()
    assert win.page_report.doc_preview_browser.styleSheet() != fondo
    assert ReportConfigManager.load(win.mw.REPORT_CONFIG_PATH, win.mw.COMPANY_PROFILE_PATH).preview_theme == "light"


def test_vista_fiel_en_segundo_plano(win, monkeypatch):
    from PyQt6.QtWidgets import QApplication
    import time
    exp = pdf_exporter.PdfExporter

    def convierte(_docx, pdf):
        open(pdf, "wb").write(b"%PDF-")
        return True, pdf
    buf = io.BytesIO()
    Image.new("RGB", (50, 70), "white").save(buf, "PNG")
    monkeypatch.setattr(exp, "convert_docx_to_pdf", staticmethod(convierte))
    monkeypatch.setattr(exp, "render_pdf_pages", staticmethod(lambda *a, **k: [buf.getvalue()] * 2))
    win.page_report.btn_faithful.click()
    fin = time.time() + 10
    while win._pdf_worker is not None and time.time() < fin:
        QApplication.processEvents()
        time.sleep(0.01)
    assert win._draft_pdf_path and "2 páginas" in win.page_report.lbl_faithful.text()
    win.page_loc.txt_project.setText("cambio")
    assert win._draft_pdf_path is None
