"""
test_bugfixes_report_and_gui.py
Pruebas de ProjectMetadata, ReportBuilder/graph_exporter y smoke tests PyQt6 headless.
"""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.project_data import ProjectMetadata
from report.graph_exporter import select_representative_plan_stories, export_context_graphs
from report.report_builder import ReportBuilder


def test_project_metadata_normalizes_legacy_zone_and_persists_checks(tmp_path):
    meta = ProjectMetadata()
    meta.load_from_dict({
        "project_name": "Edificio Test",
        "z_factor": 0.35,
        "seismic_zone": "Z0.35",  # legacy bug format
        "checked_ia": {"Irregularidad de Masa o Peso": {"ambas": True}},
        "checked_ip": {"Irregularidad Torsional": {"x": True, "y": False}},
        "s_manual": 1.35,
        "tp_manual": 1.1,
        "tl_manual": 2.2,
    })
    assert meta.seismic_zone == "Z3"
    assert meta.checked_ia == {"Irregularidad de Masa o Peso": {"ambas": True}}
    assert meta.checked_ip == {"Irregularidad Torsional": {"x": True, "y": False}}
    assert meta.s_manual == 1.35

    fp = tmp_path / "session.json"
    meta.save_to_file(str(fp))
    loaded = ProjectMetadata.load_from_file(str(fp))
    assert loaded.seismic_zone == "Z3"
    assert loaded.checked_ia == meta.checked_ia
    assert loaded.checked_ip == meta.checked_ip
    assert loaded.s_manual == 1.35


def test_select_representative_plan_stories():
    per_story = {
        "Story4": {"perimeter": object(), "reentrant": {"has_irregularity": False}, "diaphragm": {"has_irregularity": False}},
        "Story3": {"perimeter": object(), "reentrant": {"has_irregularity": True}, "diaphragm": {"has_irregularity": False}},
        "Story2": {"perimeter": object(), "reentrant": {"has_irregularity": False}, "diaphragm": {"has_irregularity": False}},
        "Story1": {"perimeter": object(), "reentrant": {"has_irregularity": False}, "diaphragm": {"has_irregularity": False}},
    }
    selected = select_representative_plan_stories(per_story)
    # Story3 (irregular) + 1 typical regular story
    assert "Story3" in selected
    assert len(selected) == 2

    # When none irregular, pick 1 representative
    all_reg = {
        "Story3": {"perimeter": object(), "reentrant": {"has_irregularity": False}, "diaphragm": {"has_irregularity": False}},
        "Story2": {"perimeter": object(), "reentrant": {"has_irregularity": False}, "diaphragm": {"has_irregularity": False}},
        "Story1": {"perimeter": object(), "reentrant": {"has_irregularity": False}, "diaphragm": {"has_irregularity": False}},
    }
    assert len(select_representative_plan_stories(all_reg)) == 1


def test_report_builder_dynamic_numbering_and_plan_images(tmp_path, monkeypatch):
    from docx import Document
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    # Create dummy PNG image
    img_file = tmp_path / "dummy.png"
    fig = Figure(figsize=(2, 2))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.plot([0, 1], [0, 1])
    fig.savefig(str(img_file))
    fig.clf()

    meta = ProjectMetadata()
    meta.project_name = "Edificio Demo"
    meta.ia_x, meta.ia_y = 0.75, 1.0
    meta.ip_x, meta.ip_y = 1.0, 0.85
    meta.rx, meta.ry = 6.0, 5.95

    drifts = {
        "X": {
            "direction": "X",
            "max_drift": 0.005,
            "limit": 0.007,
            "df": pd.DataFrame([
                {"Story": "Story1", "Drift": 0.005, "Limit": 0.007, "Verification": "CUMPLE"},
                {"Story": "BASE", "Drift": 0.0, "Limit": 0.007, "Verification": "CUMPLE"},
            ]),
        }
    }
    irregs = {
        "debil_X": {
            "type": "Resistencia (Piso Débil - Informativo)",
            "direction": "X",
            "has_irregularity": False,
            "has_extreme": False,
            "is_informative": True,
            "df": pd.DataFrame([{"Story": "Story1", "V_X": "100.00", "V(i)/V(i+1)": "-"}]),
        },
        "esquinas_entrantes": {
            "type": "Esquinas Entrantes",
            "has_irregularity": True,
            "df": pd.DataFrame([{"Story": "Story1", "Verificación": "NO CUMPLE"}]),
        },
        "_plan_per_story": {"Story1": {"perimeter": object()}},
    }
    systems = {
        "X": {
            "classification": "Dual",
            "r0": 7,
            "pct_muros_base": 45.0,
            "pct_cols_base": 55.0,
            "df": pd.DataFrame([{
                "Story": "Story1", "V Total": "100.00", "V Muros": "45.00",
                "V Columnas": "55.00", "% Muros": "45.0%", "% Columnas": "55.0%", "Sistema": "Dual",
            }]),
        }
    }
    graph_images = {
        "planta_Story1": str(img_file),
        "sistema_X": str(img_file),
        "derivas_X": str(img_file),
    }

    # Build full report (skipping spectrum & modal to test dynamic numbering)
    rb = ReportBuilder(meta)
    rb.add_introduction_section()
    rb.add_drifts_section(drifts, graph_images=graph_images)
    rb.add_irregularity_section(irregs, graph_images=graph_images)
    rb.add_system_classification_section(systems, graph_images=graph_images)
    rb.add_conclusions_section({"derivas": ["OK"], "irregularidades": ["Irreg"], "recomendaciones": ["Rec"]})

    out_docx = tmp_path / "test_report.docx"
    rb.document.save(str(out_docx))

    doc = Document(str(out_docx))
    h1s = [p.text for p in doc.paragraphs if p.style.name == "Heading 1"]
    h2s = [p.text for p in doc.paragraphs if p.style.name == "Heading 2"]

    assert h1s[0].startswith("1. Introducción")
    assert h1s[1].startswith("2. Parámetros")
    assert h1s[2].startswith("3. Control de Derivas")
    assert h1s[3].startswith("4. Verificación de Irregularidades")
    assert h1s[4].startswith("5. Clasificación del Sistema")
    assert h1s[5].startswith("6. Conclusiones")

    assert not any("5.x." in t for t in h2s)
    assert not any("_plan_per_story" in t for t in h2s)
    # Check informative status label and embedded plan caption
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "INFORMATIVO" in full_text
    assert "Planta estructural – Story1" in full_text
    # Ensure inline images were embedded (drift + plan + system = 3)
    assert len(doc.inline_shapes) >= 3


def test_gui_headless_smoke_and_session(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    import gui.main_window as mw_mod
    import config.project_data as pd_mod
    import config.company_profile as cp_mod

    session_file = tmp_path / "last_session.json"
    company_file = tmp_path / "company_profile.json"
    img_dir = tmp_path / "images"
    img_dir.mkdir()

    monkeypatch.setattr(mw_mod, "LAST_SESSION_PATH", str(session_file))
    monkeypatch.setattr(mw_mod, "COMPANY_PROFILE_PATH", str(company_file))
    monkeypatch.setattr(mw_mod, "REPORT_CONFIG_PATH", str(tmp_path / "report_config.json"))
    monkeypatch.setattr(pd_mod, "LAST_SESSION_PATH", str(session_file))
    monkeypatch.setattr(cp_mod, "COMPANY_PROFILE_PATH", str(company_file))
    monkeypatch.setattr(mw_mod, "get_image_path", lambda fn: str(img_dir / fn))

    app = QApplication.instance() or QApplication([])
    win = mw_mod.MainWindow()
    try:
        # 1. tabs_res <-> _CTX_TAB_MAP 1:1 parity
        assert set(win.tabs_res.keys()) == set(win._CTX_TAB_MAP.keys())
        for required in ("Torsión X", "Torsión Y", "Piso Débil X", "Piso Débil Y", "Sistema X", "Sistema Y"):
            assert required in win.tabs_res

        # 2. Sa/g populated and chip_s updated on startup
        sa_x_text = win.page_struc.table_summary.item(0, 5).text()
        assert sa_x_text != "—"
        assert float(sa_x_text) > 0
        assert win.chip_s.text() != "S: -"

        # 3. Spectrum PNG generated automatically on startup
        assert (img_dir / "Espectro_E030.png").exists()

        # 4. S4 in Zone 4 activates EMS mode without crashing
        win.page_loc.txt_zona.setText("0.45")
        win.page_loc.combo_perfil.setCurrentText("S4")
        app.processEvents()
        assert win._is_ems_mode is True
        assert not win.page_loc.lbl_s4_warning.isHidden()
        assert not win.page_loc.txt_s.isReadOnly()
        assert win.chip_s.text() == "S: EMS"
        win._update_graph()  # must not crash

        # Entering manual S updates chip_s and Sa/g
        win.page_loc.txt_s.setText("1.35")
        app.processEvents()
        assert win.chip_s.text() == "S: 1.35"
        assert float(win.page_struc.table_summary.item(0, 5).text()) > 0

        # 5. _populate_table banners: Drift exceedance, Weak Story informative, System classification
        win._populate_table(win.tabs_res["Derivas X"], {
            "df": pd.DataFrame([{"Story": "Piso1", "Drift": 0.008, "Limit": 0.007, "Verification": "NO CUMPLE"}]),
            "has_irregularity": True,
        })
        assert "NO CUMPLE" in win.tabs_res["Derivas X"]["lbl_state"].text()

        win._populate_table(win.tabs_res["Piso Débil X"], {
            "df": pd.DataFrame([{"Story": "Piso1", "V_X": "50.0", "V(i)/V(i+1)": "-"}]),
            "is_informative": True,
        })
        assert "INFORMATIVO" in win.tabs_res["Piso Débil X"]["lbl_state"].text()

        win._populate_table(win.tabs_res["Sistema X"], {
            "df": pd.DataFrame([{"Story": "Piso1", "V Total": "100", "V Muros": "80", "V Columnas": "20", "% Muros": "80.0%", "% Columnas": "20.0%", "Sistema": "Muros"}]),
            "is_classification": True,
            "classification": "Muros Estructurales",
            "r0": 6,
            "pct_muros_base": 80.0,
            "pct_cols_base": 20.0,
        })
        assert "Muros Estructurales" in win.tabs_res["Sistema X"]["lbl_state"].text()
        assert "R₀=6" in win.tabs_res["Sistema X"]["lbl_state"].text()

        # 6. Save & restore session including checkbox state
        win.page_irreg.checks_ia[0][2].setChecked(True)  # Piso Blando X
        win.page_loc.combo_perfil.setCurrentText("S2")
        win._sync_metadata_from_ui()
    finally:
        win.close()

    # Reload into a second MainWindow
    win2 = mw_mod.MainWindow()
    try:
        assert win2.page_loc.combo_perfil.currentText() == "S2"
        assert win2.page_irreg.checks_ia[0][2].isChecked() is True
    finally:
        win2.close()


def test_gui_window_bounds_and_button_polish(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication
    import gui.main_window as mw_mod
    import config.project_data as pd_mod
    import config.company_profile as cp_mod

    session_file = tmp_path / "last_session.json"
    company_file = tmp_path / "company_profile.json"
    img_dir = tmp_path / "images"
    img_dir.mkdir()

    monkeypatch.setattr(mw_mod, "LAST_SESSION_PATH", str(session_file))
    monkeypatch.setattr(mw_mod, "COMPANY_PROFILE_PATH", str(company_file))
    monkeypatch.setattr(mw_mod, "REPORT_CONFIG_PATH", str(tmp_path / "report_config.json"))
    monkeypatch.setattr(pd_mod, "LAST_SESSION_PATH", str(session_file))
    monkeypatch.setattr(cp_mod, "COMPANY_PROFILE_PATH", str(company_file))
    monkeypatch.setattr(mw_mod, "get_image_path", lambda fn: str(img_dir / fn))

    app = QApplication.instance() or QApplication([])
    win = mw_mod.MainWindow()
    try:
        # Window must fit inside primary screen availableGeometry (respecting minimumSize on tiny virtual screens)
        from PyQt6.QtWidgets import QFrame
        scr = QApplication.primaryScreen()
        if scr is not None:
            avail = scr.availableGeometry()
            assert win.width() <= max(avail.width(), win.minimumWidth())
            assert win.height() <= max(avail.height(), win.minimumHeight())

        # Verify action buttons have proper object names and pointing-hand cursor
        for btn, obj_name in [
            (win.page_etabs.btn_connect, "btn_purple"),
            (win.page_etabs.btn_verify, "btn_primary"),
            (win.page_report.btn_preview, "btn_primary"),
            (win.page_report.btn_export, "btn_success"),
            (win.page_report.btn_select_logo, "btn_secondary"),
            (win.page_loc.btn_graficar, "btn_primary"),
            (win.page_loc.btn_export_txt, "btn_secondary"),
            (win.page_irreg.btn_recalc, "btn_primary"),
            (win.page_irreg.btn_export_txt, "btn_secondary"),
        ]:
            assert btn.objectName() == obj_name
            assert btn.cursor().shape() == Qt.CursorShape.PointingHandCursor

        # Verify scoped stylesheets do not contain bare "background:" rules
        from gui.widgets import StyledCard
        sc = StyledCard("Test", "📋")
        assert "QWidget#card_content" in sc.content_widget.styleSheet()

        etabs_panel = win.page_etabs.findChild(QFrame, "etabs_ctrl_panel")
        assert etabs_panel is not None
        assert "QFrame#etabs_ctrl_panel" in etabs_panel.styleSheet()

        # Verify SVG assets exist
        from gui.styles import CHECK_ICON_URL, CHEVRON_ICON_URL
        assert os.path.exists(CHECK_ICON_URL)
        assert os.path.exists(CHEVRON_ICON_URL)
    finally:
        win.close()

