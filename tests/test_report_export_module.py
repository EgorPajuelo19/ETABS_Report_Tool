"""
test_report_export_module.py
Pruebas unitarias y headless GUI para el módulo rediseñado de exportación y portada:
- ReportConfigManager (JSON, bootstrap desde company_profile.json, validación rutas/nombres)
- image_utils (RGBA -> RGB BytesIO sin temporales, relación de aspecto, rutas relativas, 3D/placeholder)
- ReportBuilder (4 plantillas de portada con 3D centrado, paginación tablas/títulos, formatos docx/pdf/both)
- Traceability matrix (OK / FALLBACK / OMITIDO / SIN DATOS / ADVERTENCIA)
- ReportPage PyQt6 headless (log separado en diálogo, vista previa en vivo, borrador -> exportar)
"""
import os
import sys
import pandas as pd
import pytest
from PIL import Image
from docx import Document
from docx.oxml.ns import qn

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.company_profile import CompanyProfile
from config.project_data import ProjectMetadata
from config.report_config import (
    CoverConfig,
    CoverTextBlock,
    ExportConfig,
    ReportConfigManager,
    VALID_TEMPLATES,
    preset_blocks_from_template,
)
from report.image_utils import (
    capture_etabs_viewport,
    find_etabs_windows,
    normalize_image_for_docx,
    render_structure_placeholder,
    resolve_image_path,
)
from report.report_builder import ReportBuilder
from report.report_models import (
    ReportPayload,
    ReportSectionsSelection,
    build_traceability_matrix,
)
from report.cover_preview import (
    render_cover_preview_image,
    render_document_preview_html,
    resolve_block_text,
)


def _make_logo_png(path, size=(400, 100), color=(20, 80, 160, 180)):
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    for x in range(10, size[0] - 10):
        for y in range(10, size[1] - 10):
            img.putpixel((x, y), color)
    img.save(path, format="PNG")
    return str(path)


def test_report_config_roundtrip_and_bootstrap(tmp_path):
    cfg_file = tmp_path / "report_config.json"
    cp_file = tmp_path / "company_profile.json"

    # Bootstrap from existing company_profile.json
    cp = CompanyProfile()
    cp.company_name = "Estructuras Perú S.A.C."
    cp.logo_path = str(tmp_path / "logo.png")
    cp.save_to_file(str(cp_file))

    loaded = ReportConfigManager.load(str(cfg_file), str(cp_file))
    assert loaded.cover.company_name == "Estructuras Perú S.A.C."
    assert loaded.cover.primary_logo_path == str(tmp_path / "logo.png")

    # Modify and save
    loaded.default_output_dir = str(tmp_path / "mis_reportes")
    loaded.default_format = "both"
    loaded.ask_folder_on_export = True
    loaded.cover.template_id = "institucional_barra"
    loaded.cover.accent_color = "#123456"
    loaded.cover.sidebar_color = "#334155"
    loaded.cover.show_secondary_logo = True
    loaded.cover.show_sidebar_bar = True
    assert ReportConfigManager.save(loaded, str(cfg_file), str(cp_file)) is True

    reloaded = ReportConfigManager.load(str(cfg_file), str(cp_file))
    assert reloaded.default_format == "both"
    assert reloaded.ask_folder_on_export is True
    assert reloaded.cover.template_id == "institucional_barra"
    assert reloaded.cover.accent_color == "#123456"
    assert reloaded.cover.show_secondary_logo is True

    # Validate output directory & sanitize filenames
    ok, resolved = ReportConfigManager.validate_output_dir(str(tmp_path / "nueva_carpeta"))
    assert ok is True and os.path.isdir(resolved)
    assert ReportConfigManager.sanitize_filename('PROY:01*Test/A?<>|.docx') == "PROY_01_Test_A____.docx"
    assert ReportConfigManager.sanitize_filename("   ") == "Reporte_Estructural"


def test_image_utils_normalizes_transparent_logo_and_preserves_aspect(tmp_path):
    # Wide RGBA logo (6:1)
    wide = _make_logo_png(tmp_path / "wide.png", size=(600, 100))
    buf, w_cm, h_cm = normalize_image_for_docx(wide, max_width_cm=4.5, max_height_cm=2.0)
    assert buf.getbuffer().nbytes > 0
    assert w_cm == pytest.approx(4.5, rel=0.02)
    assert h_cm == pytest.approx(0.75, rel=0.02)
    with Image.open(buf) as norm_img:
        assert norm_img.mode == "RGB"

    # Tall RGBA logo (1:3)
    tall = _make_logo_png(tmp_path / "tall.png", size=(100, 300))
    _buf2, w2, h2 = normalize_image_for_docx(tall, max_width_cm=3.0, max_height_cm=2.1)
    assert h2 == pytest.approx(2.1, rel=0.02)
    assert w2 == pytest.approx(0.7, rel=0.02)

    # Missing file
    assert resolve_image_path(str(tmp_path / "nope.png")) is None

    # Placeholder generation
    ph = render_structure_placeholder(str(tmp_path / "placeholder.png"), "Demo")
    assert os.path.isfile(ph)


@pytest.mark.parametrize("template_id", VALID_TEMPLATES)
def test_all_cover_templates_build_valid_docx_with_3d_center_and_pagination(tmp_path, template_id):
    logo1 = _make_logo_png(tmp_path / "logo1.png", size=(200, 100))
    logo2 = _make_logo_png(tmp_path / "logo2.png", size=(120, 120), color=(150, 30, 50, 220))
    struct_img = render_structure_placeholder(str(tmp_path / "struct3d.png"))

    meta = ProjectMetadata()
    meta.project_name = "Edificio Prueba 4 Pisos"
    meta.code_project = "PROY-100"
    meta.engineer_name = "Ing. Test"

    cov = CoverConfig(
        template_id=template_id,
        title="MEMORIA DE CÁLCULO ESTRUCTURAL",
        subtitle="Edificio Prueba",
        institution_header="CONSULTORA ESTRUCTURAL SAC",
        company_name="Consultora Test",
        primary_logo_path=logo1,
        secondary_logo_path=logo2,
        show_secondary_logo=True,
        show_sidebar_bar=True,
        accent_color="#0f4c75",
        sidebar_color="#6b7280",
        structure_image_path=struct_img,
        reviewer_name="Ing. Revisor",
    )
    rb = ReportBuilder(meta, cover_config=cov)
    rb.add_introduction_section()

    # Check preview image generation succeeds cleanly
    pil_prev = render_cover_preview_image(cov, meta, width_px=360, height_px=508)
    assert pil_prev.size == (360, 508)

    out_docx = tmp_path / f"report_{template_id}.docx"
    rb.save_docx(str(out_docx))
    doc = Document(str(out_docx))

    # First page has separate header/footer (no page 1 header/number)
    assert doc.sections[0].different_first_page_header_footer is True
    # Cover + header images embedded
    assert len(doc.inline_shapes) >= 2
    # Headings have keep_with_next
    h1s = [p for p in doc.paragraphs if p.style.name == "Heading 1"]
    assert len(h1s) >= 2
    assert all(p.paragraph_format.keep_with_next or doc.styles["Heading 1"].paragraph_format.keep_with_next for p in h1s)
    # Content tables have tblHeader + cantSplit
    content_tbl = [t for t in doc.tables if len(t.rows) >= 3 and t.cell(0, 0).text == "Parámetro"][0]
    assert content_tbl.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
    assert content_tbl.rows[0]._tr.trPr.find(qn("w:cantSplit")) is not None


def test_export_formats_and_no_mismatch(tmp_path, monkeypatch):
    from report import pdf_exporter as pe_mod

    def fake_convert(docx_path, pdf_path):
        with open(pdf_path, "wb") as f:
            f.write(b"%PDF-1.4 dummy")
        return True, pdf_path

    monkeypatch.setattr(pe_mod.PdfExporter, "convert_docx_to_pdf", staticmethod(fake_convert))

    meta = ProjectMetadata()
    cov = CoverConfig(structure_image_path=render_structure_placeholder(str(tmp_path / "s.png")))
    rb = ReportBuilder(meta, cover_config=cov)
    rb.add_introduction_section()

    # Only DOCX
    r_docx = rb.export(str(tmp_path / "out_docx"), "test_mc", fmt="docx")
    assert r_docx["docx"] and r_docx["docx"].endswith(".docx") and os.path.isfile(r_docx["docx"])
    assert r_docx["pdf"] is None and not r_docx["errors"]

    # Only PDF
    r_pdf = rb.export(str(tmp_path / "out_pdf"), "test_mc", fmt="pdf")
    assert r_pdf["pdf"] and r_pdf["pdf"].endswith(".pdf") and os.path.isfile(r_pdf["pdf"])
    assert r_pdf["docx"] is None and not r_pdf["errors"]

    # Both
    r_both = rb.export(str(tmp_path / "out_both"), "test_mc", fmt="both")
    assert r_both["docx"] and os.path.isfile(r_both["docx"])
    assert r_both["pdf"] and os.path.isfile(r_both["pdf"])
    assert not r_both["errors"]


def test_traceability_matrix_reports_statuses(tmp_path):
    meta = ProjectMetadata()
    spec_path = tmp_path / "Espectro_E030.png"
    Image.new("RGB", (50, 50), (255, 255, 255)).save(spec_path)
    cfg = ExportConfig(cover=CoverConfig(primary_logo_path=str(tmp_path / "missing_logo.png")))
    payload = ReportPayload(
        metadata=meta,
        export_config=cfg,
        sections=ReportSectionsSelection(spectrum=True, modal=False, drifts=True, irregularities=True, system=True),
        spectrum_path=str(spec_path),
        drift_results={
            "X": {
                "case": "DERIVA XX", "factor": 1.0, "max_drift": 0.005, "limit": 0.007,
                "df": pd.DataFrame([{"Story": "P1", "Drift": 0.005, "Limit": 0.007, "Verification": "CUMPLE"}]),
            }
        },
        irreg_results={
            "rigidez_X": {
                "used_case": "Estatico Dx-x", "has_irregularity": False,
                "df": pd.DataFrame([{"Story": "P1"}]),
            }
        },
        cases_used={"sismo_x": "SXDIN", "deriva_x": "DERIVA XX"},
        structure_image_kind="placeholder",
    )
    rows = build_traceability_matrix(payload, {"derivas_X": str(spec_path)})
    by_key = {(r.section, r.field): r for r in rows}
    assert by_key[("Portada", "Logo Principal")].status == "ADVERTENCIA"
    assert by_key[("Portada", "Estructura 3D Extruida")].status == "ADVERTENCIA"
    assert by_key[("Análisis Modal", "PPMM y gráfico")].status == "OMITIDO"
    assert by_key[("Derivas", "Dirección X-X")].status == "OK"
    assert by_key[("Derivas", "Dirección Y-Y")].status == "SIN DATOS"
    assert by_key[("Irregularidades", "Rigidez (Piso Blando) X")].status == "FALLBACK"


def test_gui_redesigned_report_page_flow(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    import gui.main_window as mw_mod
    import config.project_data as pd_mod
    import config.company_profile as cp_mod

    session_file = tmp_path / "last_session.json"
    company_file = tmp_path / "company_profile.json"
    report_cfg_file = tmp_path / "report_config.json"
    img_dir = tmp_path / "images"
    out_dir = tmp_path / "exports"
    img_dir.mkdir()
    out_dir.mkdir()

    monkeypatch.setattr(mw_mod, "LAST_SESSION_PATH", str(session_file))
    monkeypatch.setattr(mw_mod, "COMPANY_PROFILE_PATH", str(company_file))
    monkeypatch.setattr(mw_mod, "REPORT_CONFIG_PATH", str(report_cfg_file))
    monkeypatch.setattr(mw_mod, "IMAGES_DIR", str(img_dir))
    monkeypatch.setattr(pd_mod, "LAST_SESSION_PATH", str(session_file))
    monkeypatch.setattr(cp_mod, "COMPANY_PROFILE_PATH", str(company_file))
    monkeypatch.setattr(mw_mod, "get_image_path", lambda fn: str(img_dir / fn))

    app = QApplication.instance() or QApplication([])
    win = mw_mod.MainWindow()
    try:
        pr = win.page_report
        # System Output log is separated into secondary dialog, NOT inside main splitter
        assert pr.splitter.isAncestorOf(pr.txt_log) is False
        assert pr.log_dialog.isAncestorOf(pr.txt_log) is True

        # Live cover preview updates when switching templates
        pr.combo_template.setCurrentIndex(2)  # institucional_barra
        app.processEvents()
        assert pr.lbl_cover_preview.pixmap() is not None
        assert not pr.lbl_cover_preview.pixmap().isNull()

        # Set default output dir and format to docx
        win.report_config.default_output_dir = str(out_dir)
        pr.txt_output_dir.setText(str(out_dir))
        pr.combo_export_format.setCurrentIndex(0)  # docx
        pr.chk_ask_folder.setChecked(False)

        # Generate draft -> preview HTML + traceability table populated
        ok_draft = win.generate_report_draft()
        assert ok_draft is True
        assert win._draft_docx_path and os.path.isfile(win._draft_docx_path)
        assert pr.table_traceability.rowCount() >= 8
        assert "Introducción" in pr.doc_preview_browser.toPlainText()

        # Export final DOCX cleanly (mock QMessageBox to avoid blocking)
        monkeypatch.setattr(mw_mod.QMessageBox, "information", staticmethod(lambda *a, **k: None))
        monkeypatch.setattr(win, "_confirm_export_target", lambda *a: "ok")
        win.export_report_final()
        exported = list(out_dir.glob("*.docx"))
        assert len(exported) == 1
        assert exported[0].stat().st_size > 10000
    finally:
        win.close()


def test_custom_cover_blocks_roundtrip_and_v1_compat(tmp_path):
    cfg_file = tmp_path / "report_config.json"
    cp_file = tmp_path / "company_profile.json"

    # Compatibilidad con JSON v1 sin custom_blocks ni nuevos campos
    v1 = {
        "version": 1,
        "default_output_dir": str(tmp_path),
        "default_format": "docx",
        "cover": {
            "template_id": "personalizada",
            "title": "TITULO V1",
            "accent_color": "#112233",
        },
    }
    cfg_file.write_text(__import__("json").dumps(v1), encoding="utf-8")
    loaded_v1 = ReportConfigManager.load(str(cfg_file), str(cp_file))
    assert loaded_v1.cover.template_id == "personalizada"
    assert len(loaded_v1.cover.custom_blocks) >= 5  # seeded por defecto
    assert loaded_v1.cover.show_primary_logo is True
    assert loaded_v1.cover.primary_logo_scale == pytest.approx(1.0)
    assert loaded_v1.cover.structure_scale == pytest.approx(1.0)

    # Round-trip v2 con bloques personalizados y clamps de rango
    loaded_v1.cover.primary_logo_align = "center"
    loaded_v1.cover.primary_logo_scale = 2.5  # clamped a 1.8
    loaded_v1.cover.secondary_logo_align = "left"
    loaded_v1.cover.secondary_logo_scale = 0.2  # clamped a 0.5
    loaded_v1.cover.show_divider_line = False
    loaded_v1.cover.sidebar_width_pt = 40  # clamped a 24
    loaded_v1.cover.structure_scale = 1.5  # clamped a 1.3
    loaded_v1.cover.custom_blocks = [
        CoverTextBlock(text="ENCABEZADO IZQ", zone="top", align="left", font_size=9, bold=True, color="muted"),
        CoverTextBlock(text="TÍTULO {project}", zone="top", align="right", font_size=34, italic=True, uppercase=True, color="accent"),
        CoverTextBlock(text="PIE {date}", zone="bottom", align="right", font_size=10, color="dark"),
    ]
    assert ReportConfigManager.save(loaded_v1, str(cfg_file), str(cp_file)) is True

    raw = __import__("json").loads(cfg_file.read_text(encoding="utf-8"))
    assert raw["version"] == 2
    reloaded = ReportConfigManager.load(str(cfg_file), str(cp_file))
    c = reloaded.cover
    assert c.primary_logo_align == "center"
    assert c.primary_logo_scale == pytest.approx(1.8)
    assert c.secondary_logo_align == "left"
    assert c.secondary_logo_scale == pytest.approx(0.5)
    assert c.show_divider_line is False
    assert c.sidebar_width_pt == 24
    assert c.structure_scale == pytest.approx(1.3)
    assert len(c.custom_blocks) == 3
    assert c.custom_blocks[1].font_size == 28  # clamped
    assert c.custom_blocks[1].align == "right"
    assert c.custom_blocks[1].uppercase is True

    # Presets de las 3 referencias
    for ref_id in ("clasica_borde", "ejecutiva_centrada", "institucional_barra"):
        blocks = preset_blocks_from_template(ref_id)
        assert any(b.zone == "top" for b in blocks)
        assert any(b.zone == "bottom" for b in blocks)


def test_capture_etabs_strictly_excludes_app_and_ide(tmp_path, monkeypatch):
    import types
    import report.image_utils as iu_mod

    fake_windows = [
        (1001, 500, "python.exe", "ETABS Report Tool – Suite v4.0 | E.030-2025", (0, 0, 1380, 820), False),
        (1002, 600, "Antigravity IDE.exe", "ETABS_Report_Tool - Antigravity IDE - main.py", (0, 0, 1500, 900), False),
        (1003, 700, "ETABS.exe", "ETABS Ultimate 22.1.0 - Modelo.EDB", (-32000, -32000, -31801, -31966), True),
    ]
    win_map = {w[0]: w for w in fake_windows}

    fake_win32gui = types.SimpleNamespace(
        IsWindowVisible=lambda h: True,
        GetWindowText=lambda h: win_map[h][3],
        IsIconic=lambda h: win_map[h][5],
        GetWindowRect=lambda h: win_map[h][4],
        EnumWindows=lambda cb, _: [cb(w[0], None) for w in fake_windows],
    )
    fake_win32process = types.SimpleNamespace(
        GetWindowThreadProcessId=lambda h: (1, win_map[h][1]),
    )
    fake_win32ui = types.SimpleNamespace()

    monkeypatch.setitem(sys.modules, "win32gui", fake_win32gui)
    monkeypatch.setitem(sys.modules, "win32process", fake_win32process)
    monkeypatch.setitem(sys.modules, "win32ui", fake_win32ui)
    monkeypatch.setattr(iu_mod, "_get_process_exe_name", lambda pid: next((w[2] for w in fake_windows if w[1] == pid), ""))

    # 1) Solo ETABS.exe debe ser detectado (nunca python.exe ni IDE)
    found = find_etabs_windows(exclude_pid=999, exclude_hwnd=1001)
    assert len(found) == 1
    assert found[0]["exe"] == "ETABS.exe"
    assert found[0]["hwnd"] == 1003
    assert found[0]["minimized"] is True

    # 2) Con ETABS minimizado, retorna mensaje claro sin capturar ninguna otra ventana
    out_png = tmp_path / "cap.png"
    ok, msg = capture_etabs_viewport(str(out_png), exclude_hwnd=1001)
    assert ok is False
    assert "minimizado" in msg.lower()
    assert not out_png.exists()

    # 3) Sin ETABS.exe abierto, retorna mensaje claro y NO captura la app ni el IDE
    fake_windows.pop()
    ok2, msg2 = capture_etabs_viewport(str(out_png), exclude_hwnd=1001)
    assert ok2 is False
    assert "etabs.exe" in msg2.lower()
    assert not out_png.exists()


def test_personalizada_blocks_rendered_in_preview_and_docx(tmp_path):
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    logo1 = _make_logo_png(tmp_path / "l1.png", size=(180, 90))
    struct_img = render_structure_placeholder(str(tmp_path / "st.png"))
    meta = ProjectMetadata()
    meta.project_name = "Edificio Horizonte"
    meta.engineer_name = "Ing. Ana Pérez"
    meta.code_project = "PRY-77"

    cov = CoverConfig(
        template_id="personalizada",
        primary_logo_path=logo1,
        show_primary_logo=True,
        primary_logo_align="center",
        primary_logo_scale=1.2,
        show_secondary_logo=False,
        show_divider_line=True,
        show_sidebar_bar=True,
        sidebar_width_pt=14,
        sidebar_color="#3b82f6",
        structure_image_path=struct_img,
        structure_scale=0.95,
        custom_blocks=[
            CoverTextBlock(text="CABECERA LIBRE", zone="top", align="left", font_size=10, bold=True, color="muted"),
            CoverTextBlock(text="MEMORIA {project}", zone="top", align="right", font_size=18, bold=True, uppercase=True, color="accent"),
            CoverTextBlock(text="AUTOR: {engineer}", zone="bottom", align="left", font_size=10, italic=True, color="dark"),
        ],
    )
    assert resolve_block_text("MEMORIA {project} {desconocido}", cov, meta) == "MEMORIA Edificio Horizonte {desconocido}"
    assert resolve_block_text("Revisa: {reviewer}", cov, meta) == ""

    pil_prev = render_cover_preview_image(cov, meta, width_px=400, height_px=565)
    assert pil_prev.size == (400, 565)

    rb = ReportBuilder(meta, cover_config=cov)
    out_docx = tmp_path / "custom_cover.docx"
    rb.save_docx(str(out_docx))
    doc = Document(str(out_docx))

    # Con barra lateral activa, la tabla de cuerpo DEBE tener tblLayout=fixed y anchos explícitos en dxa
    body_tbl = [t for t in doc.tables if len(t.columns) == 2][-1]
    tblPr = body_tbl._tbl.tblPr
    layout_el = tblPr.find(qn("w:tblLayout"))
    assert layout_el is not None and layout_el.get(qn("w:type")) == "fixed"
    grid_cols = body_tbl._tbl.tblGrid.findall(qn("w:gridCol"))
    assert len(grid_cols) == 2
    assert int(grid_cols[0].get(qn("w:w"))) <= 570       # <= 1.0 cm (barra lateral)
    assert int(grid_cols[1].get(qn("w:w"))) >= 8950      # >= 15.8 cm (contenido centrado)
    tcW0 = body_tbl.cell(0, 0)._tc.tcPr.find(qn("w:tcW"))
    tcW1 = body_tbl.cell(0, 1)._tc.tcPr.find(qn("w:tcW"))
    assert int(tcW0.get(qn("w:w"))) <= 570
    assert int(tcW1.get(qn("w:w"))) >= 8950
    paras = body_tbl.cell(0, 1).paragraphs
    texts = [p.text for p in paras if p.text.strip()]
    assert "CABECERA LIBRE" in texts
    assert "MEMORIA EDIFICIO HORIZONTE" in texts
    assert "AUTOR: Ing. Ana Pérez" in texts

    align_by_text = {p.text: p.alignment for p in paras if p.text.strip()}
    assert align_by_text["CABECERA LIBRE"] == WD_ALIGN_PARAGRAPH.LEFT
    assert align_by_text["MEMORIA EDIFICIO HORIZONTE"] == WD_ALIGN_PARAGRAPH.RIGHT
    assert align_by_text["AUTOR: Ing. Ana Pérez"] == WD_ALIGN_PARAGRAPH.LEFT
    # Imagen 3D centrada obligatoria presente
    assert len(doc.inline_shapes) >= 2


def test_dark_mode_document_preview_html_contrast(tmp_path):
    meta = ProjectMetadata()
    meta.project_name = "Edificio Dark Mode"
    spec_path = tmp_path / "spec.png"
    Image.new("RGB", (400, 200), (255, 255, 255)).save(spec_path)
    payload = ReportPayload(
        metadata=meta,
        export_config=ExportConfig(),
        sections=ReportSectionsSelection(spectrum=True, modal=False, drifts=True, irregularities=False, system=False),
        spectrum_path=str(spec_path),
        drift_results={
            "X": {
                "case": "DX", "factor": 1.0, "max_drift": 0.0085, "limit": 0.007,
                "df": pd.DataFrame([
                    {"Piso": "P2", "Deriva": 0.0085, "Verificación": "NO CUMPLE"},
                    {"Piso": "P1", "Deriva": 0.0052, "Verificación": "CUMPLE"},
                ]),
            }
        },
        drift_limit=0.007,
        material="Concreto Armado",
    )
    html_out = render_document_preview_html(
        payload,
        graph_images={},
        conclusiones={"derivas": ["Se excede el límite.", "ADVERTENCIA: revisar rigidez."]},
        cover_png_path=str(spec_path),
    )
    assert 'bgcolor="#0d1117"' in html_out
    assert 'bgcolor="#161b22"' in html_out
    assert 'bgcolor="#1f2a3a"' in html_out
    assert "color:#e6edf3" in html_out
    assert "color:#ff7b72" in html_out
    assert "color:#3fb950" in html_out
    assert "color:#1e293b" not in html_out


def test_gui_custom_cover_block_editor_interactions(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    import gui.main_window as mw_mod
    import config.project_data as pd_mod
    import config.company_profile as cp_mod

    session_file = tmp_path / "last_session.json"
    company_file = tmp_path / "company_profile.json"
    report_cfg_file = tmp_path / "report_config.json"
    img_dir = tmp_path / "images"
    img_dir.mkdir()

    monkeypatch.setattr(mw_mod, "LAST_SESSION_PATH", str(session_file))
    monkeypatch.setattr(mw_mod, "COMPANY_PROFILE_PATH", str(company_file))
    monkeypatch.setattr(mw_mod, "REPORT_CONFIG_PATH", str(report_cfg_file))
    monkeypatch.setattr(mw_mod, "IMAGES_DIR", str(img_dir))
    monkeypatch.setattr(pd_mod, "LAST_SESSION_PATH", str(session_file))
    monkeypatch.setattr(cp_mod, "COMPANY_PROFILE_PATH", str(company_file))

    app = QApplication.instance() or QApplication([])
    win = mw_mod.MainWindow()
    try:
        pr = win.page_report
        # Cambiar a plantilla 4. Personalizada (muestra editor libre)
        idx_p = pr.combo_template.findData("personalizada")
        pr.combo_template.setCurrentIndex(idx_p)
        app.processEvents()
        assert pr.custom_cover_panel.isHidden() is False

        # Agregar una línea y editar alineación/tamaño/texto
        n_before = pr.list_cover_blocks.count()
        pr.btn_block_add.click()
        app.processEvents()
        assert pr.list_cover_blocks.count() == n_before + 1

        pr.txt_block_text.setText("LINEA PERSONALIZADA QA")
        pr.combo_block_align.setCurrentIndex(pr.combo_block_align.findData("right"))
        pr.spin_block_size.setValue(16)
        pr.chk_block_bold.setChecked(True)
        app.processEvents()

        last_blk = win.report_config.cover.custom_blocks[-1]
        assert last_blk.text == "LINEA PERSONALIZADA QA"
        assert last_blk.align == "right"
        assert last_blk.font_size == 16
        assert last_blk.bold is True

        # Reordenar hacia arriba
        pr.btn_block_up.click()
        app.processEvents()
        assert win.report_config.cover.custom_blocks[-2].text == "LINEA PERSONALIZADA QA"

        # Quitar línea
        pr.btn_block_remove.click()
        app.processEvents()
        assert pr.list_cover_blocks.count() == n_before

        # Verificar persistencia en JSON v2
        reloaded = ReportConfigManager.load(str(report_cfg_file), str(company_file))
        assert reloaded.cover.template_id == "personalizada"
        assert len(reloaded.cover.custom_blocks) == n_before
    finally:
        win.close()
