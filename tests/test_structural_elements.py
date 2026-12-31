"""
test_structural_elements.py
Pruebas unitarias y headless GUI para StructuralElementsExtractor y su integración
en trazabilidad, vista previa Dark Mode y exportación Word (.docx).
"""
import os
import sys
import types
import pandas as pd
import pytest
from docx import Document
from docx.oxml.ns import qn

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analysis.structural_elements_extractor import (
    ND,
    StructuralElementsExtractor,
)
from config.project_data import ProjectMetadata
from config.report_config import CoverConfig, ExportConfig
from report.cover_preview import render_document_preview_html
from report.image_utils import render_structure_placeholder
from report.report_builder import ReportBuilder
from report.report_models import (
    ReportPayload,
    ReportSectionsSelection,
    build_traceability_matrix,
)


def _make_fake_tables():
    return {
        "Material Properties - General": pd.DataFrame([
            {"Material": "CONC210", "Type": "Concrete", "Grade": "f'c 210"},
            {"Material": "A615Gr60", "Type": "Rebar", "Grade": "Grade 60"},
            {"Material": "A992Fy50", "Type": "Steel", "Grade": "Grade 50"},
            {"Material": "MAT_UNUSED", "Type": "Concrete", "Grade": "N.A."},
        ]),
        "Material Properties - Basic Mechanical Properties": pd.DataFrame([
            {"Material": "CONC210", "UnitWeight": 2.40, "E1": 2173706.5, "U12": 0.20},
            {"Material": "A615Gr60", "UnitWeight": 7.85, "E1": 20389019.0, "U12": None},
            {"Material": "A992Fy50", "UnitWeight": 7.85, "E1": 20389019.0, "U12": 0.30},
        ]),
        "Material Properties - Concrete Data": pd.DataFrame([
            {"Material": "CONC210", "Fc": 2100.0},
        ]),
        "Material Properties - Steel Data": pd.DataFrame([
            {"Material": "A992Fy50", "Fy": 35153.5, "Fu": 45699.5},
        ]),
        "Material Properties - Rebar Data": pd.DataFrame([
            {"Material": "A615Gr60", "Fy": 42184.2, "Fu": 63276.3},
        ]),
        "Frame Section Property Definitions - Summary": pd.DataFrame([
            {"Name": "C-1", "Material": "CONC210", "Shape": "Concrete Rectangular", "Area": 0.135, "I33": 0.002278, "I22": 0.001013, "AMod": 1, "A2Mod": 1, "A3Mod": 1, "JMod": 1, "I2Mod": 0.70, "I3Mod": 0.70, "MMod": 1, "WMod": 1},
            {"Name": "C-L", "Material": "CONC210", "Shape": "Concrete L", "Area": 0.0975, "I33": 0.0012, "I22": 0.0012, "AMod": 1, "A2Mod": 1, "A3Mod": 1, "JMod": 1, "I2Mod": 1, "I3Mod": 1, "MMod": 1, "WMod": 1},
            {"Name": "V-P", "Material": "CONC210", "Shape": "Concrete Rectangular", "Area": 0.15, "I33": 0.0031, "I22": 0.0011, "AMod": 1, "A2Mod": 1, "A3Mod": 1, "JMod": 1, "I2Mod": 0.35, "I3Mod": 0.35, "MMod": 1, "WMod": 1},
            {"Name": "W14X90", "Material": "A992Fy50", "Shape": "Steel I/Wide Flange", "Area": 0.0171, "I33": 0.000416, "I22": 0.000151, "AMod": 1, "A2Mod": 1, "A3Mod": 1, "JMod": 1, "I2Mod": 1, "I3Mod": 1, "MMod": 1, "WMod": 1},
            {"Name": "NO_USADA", "Material": "CONC210", "Shape": "Concrete Rectangular", "Area": 0.09, "I33": 0.0007, "I22": 0.0007, "AMod": 1, "A2Mod": 1, "A3Mod": 1, "JMod": 1, "I2Mod": 1, "I3Mod": 1, "MMod": 1, "WMod": 1},
        ]),
        "Frame Section Property Definitions - Concrete Rectangular": pd.DataFrame([
            {"Name": "C-1", "Material": "CONC210", "t3": 0.45, "t2": 0.30},
            {"Name": "V-P", "Material": "CONC210", "t3": 0.50, "t2": 0.30},
            {"Name": "NO_USADA", "Material": "CONC210", "t3": 0.30, "t2": 0.30},
        ]),
        "Frame Section Property Definitions - Concrete L": pd.DataFrame([
            {"Name": "C-L", "Material": "CONC210", "t3": 0.40, "t2": 0.40, "tf": 0.15, "tw": 0.15},
        ]),
        "Frame Section Property Definitions - Steel I/Wide Flange": pd.DataFrame([
            {"Name": "W14X90", "Material": "A992Fy50", "t3": 0.356, "t2": 0.369, "tf": 0.018, "tw": 0.0112},
        ]),
        "Frame Section Property Definitions - Concrete Column Reinforcing": pd.DataFrame([
            {"Name": "C-1", "RebarMatL": "A615Gr60", "Cover": 0.04},
        ]),
        "Frame Section Property Definitions - Concrete Beam Reinforcing": pd.DataFrame([
            {"Name": "V-P", "RebarMatL": "A615Gr60", "TopCover": 0.05, "BotCover": 0.06},
        ]),
        "Frame Assignments - Summary": pd.DataFrame([
            {"Story": "Piso 1", "Label": "C1", "UniqueName": "1", "Type": "Column", "Length": 3.0, "AnalysisSect": "C-1"},
            {"Story": "Piso 2", "Label": "C1", "UniqueName": "2", "Type": "Column", "Length": 3.0, "AnalysisSect": "C-1"},
            {"Story": "Piso 1", "Label": "C2", "UniqueName": "3", "Type": "Column", "Length": 3.0, "AnalysisSect": "C-L"},
            {"Story": "Piso 1", "Label": "B1", "UniqueName": "10", "Type": "Beam", "Length": 5.0, "AnalysisSect": "V-P"},
            {"Story": "Piso 1", "Label": "B2", "UniqueName": "11", "Type": "Beam", "Length": 6.0, "AnalysisSect": "W14X90"},
            {"Story": "Piso 2", "Label": "B3", "UniqueName": "12", "Type": "Beam", "Length": 4.0, "AnalysisSect": ""},
            {"Story": "Piso 2", "Label": "B4", "UniqueName": "13", "Type": "Beam", "Length": 4.0, "AnalysisSect": "SEC_INEXISTENTE"},
        ]),
        "Frame Assignments - Property Modifiers": pd.DataFrame([
            {"UniqueName": "1", "AMod": 1, "A2Mod": 1, "A3Mod": 1, "JMod": 0.50, "I2Mod": 1, "I3Mod": 1, "MMod": 1, "WMod": 1},
        ]),
        "Slab Property Definitions": pd.DataFrame([
            {"Name": "ALIG20", "ModelType": "Shell-Thin", "PropType": "Ribbed", "Material": "CONC210", "Depth": 0.20, "Thickness": 0.05, "WidthTop": 0.10, "RibSpacing2": 0.40, "f11Mod": 1, "m11Mod": 1},
            {"Name": "MAC20", "ModelType": "Shell-Thin", "PropType": "Slab", "Material": "CONC210", "Thickness": 0.20, "f11Mod": 1, "m11Mod": 0.25},
            {"Name": "ZAP60", "ModelType": "Shell-Thick", "PropType": "Footing", "Material": "CONC210", "Thickness": 0.60, "f11Mod": 1, "m11Mod": 1},
        ]),
        "Wall Property Definitions - Specified": pd.DataFrame([
            {"Name": "PL25", "ModelType": "Shell-Thin", "Material": "CONC210", "Thickness": 0.25, "f11Mod": 0.70, "m11Mod": 0.70},
        ]),
        "Deck Property Definitions": pd.DataFrame([
            {"Name": "DECK1", "DeckType": "Filled", "MaterialSlb": "CONC210", "MaterialDck": "A992Fy50", "SlabDepth": 0.08, "RibDepth": 0.075, "f11Mod": 1, "m11Mod": 1},
        ]),
        "Area Assignments - Summary": pd.DataFrame([
            {"Story": "Piso 1", "Label": "F1", "UniqueName": "A1", "SectProp": "ALIG20", "PropType": "Slab"},
            {"Story": "Piso 1", "Label": "F2", "UniqueName": "A2", "SectProp": "MAC20", "PropType": "Slab"},
            {"Story": "Piso 2", "Label": "F3", "UniqueName": "A3", "SectProp": "DECK1", "PropType": "Deck"},
            {"Story": "Piso 1", "Label": "W1", "UniqueName": "A4", "SectProp": "PL25", "PropType": "Wall"},
            {"Story": "Base", "Label": "Z1", "UniqueName": "A5", "SectProp": "ZAP60", "PropType": "Slab"},
            {"Story": "Piso 2", "Label": "OP1", "UniqueName": "A6", "SectProp": "None", "PropType": "Opening"},
        ]),
        "Material List by Section Property": pd.DataFrame([
            {"Section": "C-1", "ObjectType": "Column", "NumPieces": 2, "Length": 6.0, "Weight": 1.944},
            {"Section": "MAC20", "ObjectType": "Floor", "NumPieces": None, "Length": None, "Weight": 4.80},
        ]),
    }


def _make_fake_sap(tables_dict):
    state = {"units": 9}  # ej. kN_m_C inicialmente

    def get_avail():
        names = tuple(tables_dict.keys())
        return (len(names), names, (0,) * len(names), (2,) * len(names))

    db = types.SimpleNamespace(
        GetAvailableTables=get_avail,
        SetLoadCasesSelectedForDisplay=lambda x: None,
        SetLoadCombinationsSelectedForDisplay=lambda x: None,
    )
    return types.SimpleNamespace(
        DatabaseTables=db,
        GetPresentUnits=lambda: state["units"],
        SetPresentUnits=lambda u: state.__setitem__("units", u),
        GetModelFilename=lambda: "mock_model.EDB",
    ), state


class _FakeGeom:
    def extract_joints(self):
        return pd.DataFrame([
            {"Joint": "j1", "X": 0.0, "Y": 0.0, "Z": 3.0},
            {"Joint": "j2", "X": 5.0, "Y": 0.0, "Z": 3.0},
            {"Joint": "j3", "X": 5.0, "Y": 4.0, "Z": 3.0},
            {"Joint": "j4", "X": 0.0, "Y": 4.0, "Z": 3.0},
        ])

    def extract_areas(self):
        return {
            "A1": {"joints": ["j1", "j2", "j3", "j4"], "story": "Piso 1"},
            "A2": {"joints": ["j1", "j2", "j3", "j4"], "story": "Piso 1"},
        }


def test_structural_elements_extractor_consolidates_edge_cases(monkeypatch):
    tables = _make_fake_tables()
    sap, state = _make_fake_sap(tables)

    import analysis.structural_elements_extractor as mod
    monkeypatch.setattr(
        mod.TableExtractor, "get_table",
        lambda self, name, columns_to_keep=None: tables.get(name, pd.DataFrame()).copy(),
    )

    res = StructuralElementsExtractor(sap, geometry_extractor=_FakeGeom()).extract_all()

    # Unidades restauradas correctamente al finalizar
    assert state["units"] == 9

    # Materiales y conversiones kgf/cm²
    mat_by_name = {m.name: m for m in res.materials}
    assert mat_by_name["CONC210"].fc_kg_cm2 == pytest.approx(210.0, rel=0.01)
    assert mat_by_name["CONC210"].is_used is True
    assert mat_by_name["A615Gr60"].fy_kg_cm2 == pytest.approx(4218.4, rel=0.01)
    assert mat_by_name["A615Gr60"].is_used is True
    assert mat_by_name["A992Fy50"].fy_kg_cm2 == pytest.approx(3515.4, rel=0.01)
    assert mat_by_name["MAT_UNUSED"].is_used is False

    # Categorías consolidadas
    assert res.summary_counts["Columnas"] == 3
    assert res.summary_counts["Vigas"] == 3  # B1, B2 + B4 (sección no definida marcada N/D y en unassigned); B3 sin sección solo en unassigned
    assert res.summary_counts["Muros / Placas"] == 1
    assert res.summary_counts["Losas"] == 3
    assert res.summary_counts["Zapatas / Cimentación"] == 1

    # Dimensiones, recubrimientos y modificadores (incluye overrides y secciones metálicas/compuestas)
    grp_by_sec = {g.section_name: g for g in res.element_groups}
    assert "b=30.0 × h=45.0 cm" in grp_by_sec["C-1"].dimensions
    assert "rec. 4.0 cm" in grp_by_sec["C-1"].cover_summary
    assert "I2=0.70, I3=0.70" in grp_by_sec["C-1"].modifiers_summary
    assert "override" in grp_by_sec["C-1"].modifiers_summary

    assert "sup. 5.0 / inf. 6.0 cm" in grp_by_sec["V-P"].cover_summary
    assert "tf=1.80, tw=1.12" in grp_by_sec["W14X90"].dimensions
    assert "h=20.0 cm" in grp_by_sec["ALIG20"].dimensions
    assert grp_by_sec["ALIG20"].total_area_m2 == pytest.approx(20.0, rel=0.01)
    assert "e_tot=15.5 cm" in grp_by_sec["DECK1"].dimensions
    assert "CONC210 / A992Fy50" == grp_by_sec["DECK1"].material
    assert "f11=0.70, m11=0.70" in grp_by_sec["PL25"].modifiers_summary

    # Elementos sin sección o con sección inexistente reportados explícitamente
    issues = {u.label: u.issue for u in res.unassigned_elements}
    assert "B3" in issues and "sin sección" in issues["B3"].lower()
    assert "B4" in issues and "no encontrada" in issues["B4"].lower()

    # Abertura excluida y sección no usada reportadas en auditoría
    notes_joined = " ".join(res.audit_notes)
    assert "Opening" in notes_joined
    assert "NO_USADA" in notes_joined

    # Long. (m), Modificadores y columnas duplicadas Material/Resistencia eliminadas de tablas 3.3
    for cat, df_cat in res.df_elements_by_category.items():
        assert "Long. (m)" not in df_cat.columns, f"Columna ambigua presente en {cat}"
        assert "Modificadores" not in df_cat.columns, f"Modificadores aún presente en {cat}"
        assert "Material" not in df_cat.columns, f"Material separado aún presente en {cat}"
        assert "Resistencia" not in df_cat.columns, f"Resistencia separada aún presente en {cat}"
        assert "Material - Resistencia" in df_cat.columns, f"Falta Material - Resistencia en {cat}"
    assert "9.00 m" in res.category_length_notes["Columnas"]
    assert "15.00 m" in res.category_length_notes["Vigas"]
    # Verificar deduplicación de resistencia cuando ya viene en el nombre del material
    assert StructuralElementsExtractor._combine_material_strength(
        "CONC. f'c=210kg/cm2", "f'c=210.0 kgf/cm²"
    ) == "CONC. f'c=210kg/cm2"
    assert StructuralElementsExtractor._combine_material_strength(
        "CONC210", "f'c=210.0 kgf/cm²"
    ) == "CONC210 (f'c=210.0 kgf/cm²)"

    # Tabla resumen deduplicada de Secciones / Cortes del Modelo
    ov = res.df_sections_overview
    assert list(ov.columns) == [
        "Categoría", "Sección / Corte", "Forma", "Dimensiones",
        "Material / Resistencia", "Niveles / Presencia",
    ]
    assert len(ov) == len(ov.drop_duplicates(subset=["Categoría", "Sección / Corte"]))
    assert set(ov["Categoría"].unique()) == {"Columnas", "Vigas", "Muros / Placas"}

    # Cero "nan"/"None" en los DataFrames exportables
    for df in [res.df_materials, res.df_sections_overview, res.df_story_summary, res.df_unassigned, *res.df_elements_by_category.values()]:
        if not df.empty:
            text_dump = df.to_string()
            assert "NaN" not in text_dump
            assert "None" not in text_dump

    # N/D presente cuando falta Poisson en acero de refuerzo; sin materiales no asignados ni columna Uso
    assert "MAT_UNUSED" not in res.df_materials["Material"].values
    assert "Uso" not in res.df_materials.columns
    assert "Long. / Área Total" not in res.df_story_summary.columns
    assert ND in res.df_materials.to_string()


def test_sections_overview_omits_absent_walls(monkeypatch):
    tables = _make_fake_tables()
    # Remover muros del modelo
    tables["Area Assignments - Summary"] = tables["Area Assignments - Summary"][
        tables["Area Assignments - Summary"]["PropType"] != "Wall"
    ].reset_index(drop=True)
    sap, _ = _make_fake_sap(tables)
    import analysis.structural_elements_extractor as mod
    monkeypatch.setattr(
        mod.TableExtractor, "get_table",
        lambda self, name, columns_to_keep=None: tables.get(name, pd.DataFrame()).copy(),
    )
    res = StructuralElementsExtractor(sap, geometry_extractor=_FakeGeom()).extract_all()
    assert "Muros / Placas" not in set(res.df_sections_overview["Categoría"].unique())
    assert "Long. (m)" not in res.df_elements_by_category["Columnas"].columns
    assert "Long. (m)" not in res.df_elements_by_category["Vigas"].columns


def test_elements_section_in_docx_preview_and_traceability(tmp_path, monkeypatch):
    tables = _make_fake_tables()
    sap, _ = _make_fake_sap(tables)
    import analysis.structural_elements_extractor as mod
    monkeypatch.setattr(
        mod.TableExtractor, "get_table",
        lambda self, name, columns_to_keep=None: tables.get(name, pd.DataFrame()).copy(),
    )
    el_res = StructuralElementsExtractor(sap, geometry_extractor=_FakeGeom()).extract_all()

    meta = ProjectMetadata()
    meta.project_name = "Edificio Elementos"
    cov = CoverConfig(structure_image_path=render_structure_placeholder(str(tmp_path / "st.png")))
    rb = ReportBuilder(meta, cover_config=cov)
    rb.add_introduction_section()
    rb.add_structural_elements_section(el_res)
    out_docx = tmp_path / "elements.docx"
    rb.save_docx(str(out_docx))

    doc = Document(str(out_docx))
    all_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Metrado y Propiedades de Elementos Estructurales" in all_text
    assert "Unidades de reporte:" in all_text
    idx_ov = all_text.index("Resumen de Secciones / Cortes del Modelo")
    idx_cat = all_text.index("Elementos Estructurales Agrupados por Categoría")
    assert idx_ov < idx_cat
    assert "Nota de metrado:" in all_text

    # Ninguna tabla de categorización debe contener la columna ambigua Long. (m)
    # y tampoco debe renderizarse la sección 3.5 Auditoría de Asignaciones
    assert "Auditoría de Asignaciones" not in all_text
    for tbl in doc.tables:
        headers = [c.text.strip() for c in tbl.rows[0].cells] if tbl.rows else []
        assert "Long. (m)" not in headers
        assert "Long. / Área Total" not in headers
        assert "Uso" not in headers

    # Verificar tblHeader y cantSplit en tabla de Secciones / Cortes y Materiales
    ov_tables = [t for t in doc.tables if len(t.rows) >= 2 and t.cell(0, 0).text == "Categoría" and t.cell(0, 1).text == "Sección / Corte"]
    assert len(ov_tables) == 1
    assert ov_tables[0].rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
    mat_tables = [t for t in doc.tables if len(t.rows) >= 2 and t.cell(0, 0).text == "Material"]
    assert len(mat_tables) == 1
    assert mat_tables[0].rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
    assert mat_tables[0].rows[0]._tr.trPr.find(qn("w:cantSplit")) is not None

    # Vista previa HTML Dark Mode
    payload = ReportPayload(
        metadata=meta,
        export_config=ExportConfig(cover=cov),
        sections=ReportSectionsSelection(elements=True, spectrum=False, modal=False, drifts=False, irregularities=False, system=False),
        elements_results=el_res,
    )
    html_out = render_document_preview_html(payload, {}, {})
    assert "Metrado y Propiedades de Elementos Estructurales" in html_out
    assert "Resumen de Secciones / Cortes del Modelo" in html_out
    assert html_out.index("Resumen de Secciones / Cortes del Modelo") < html_out.index("Elementos Estructurales Agrupados por Categoría")
    assert "Long. (m)" not in html_out
    assert "Long. / Área Total" not in html_out
    assert "Auditoría de Asignaciones" not in html_out
    assert "Nota de metrado:" in html_out
    assert 'bgcolor="#1f2a3a"' in html_out
    assert "color:#e6edf3" in html_out
    assert "W14X90" in html_out
    assert "ZAP60" in html_out

    # Matriz de trazabilidad con elementos presentes (incluye Secciones / Cortes y ADVERTENCIA por B3/B4)
    rows = build_traceability_matrix(payload)
    by_key = {(r.section, r.field): r for r in rows}
    assert by_key[("Elementos Estructurales", "Secciones / Cortes del modelo")].status == "OK"
    assert by_key[("Elementos Estructurales", "Columnas")].status == "OK"
    assert "acum." in by_key[("Elementos Estructurales", "Columnas")].value_summary
    assert by_key[("Elementos Estructurales", "Elementos sin sección/propiedad")].status == "ADVERTENCIA"

    # Omitido cuando checkbox está desmarcado
    payload_omit = ReportPayload(
        metadata=meta, export_config=ExportConfig(cover=cov),
        sections=ReportSectionsSelection(elements=False), elements_results=el_res,
    )
    rows_omit = {(r.section, r.field): r for r in build_traceability_matrix(payload_omit)}
    assert rows_omit[("Elementos Estructurales", "Metrado y Propiedades")].status == "OMITIDO"

    # Sin datos cuando falta extracción
    payload_none = ReportPayload(
        metadata=meta, export_config=ExportConfig(cover=cov),
        sections=ReportSectionsSelection(elements=True), elements_results=None,
    )
    rows_none = {(r.section, r.field): r for r in build_traceability_matrix(payload_none)}
    assert rows_none[("Elementos Estructurales", "Metrado y Propiedades")].status == "SIN DATOS"


def test_gui_elements_checkbox_and_draft_flow(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    import gui.main_window as mw_mod
    import config.project_data as pd_mod
    import config.company_profile as cp_mod
    import analysis.structural_elements_extractor as se_mod

    tables = _make_fake_tables()
    sap, _ = _make_fake_sap(tables)
    monkeypatch.setattr(
        se_mod.TableExtractor, "get_table",
        lambda self, name, columns_to_keep=None: tables.get(name, pd.DataFrame()).copy(),
    )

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
    monkeypatch.setattr(mw_mod, "get_image_path", lambda fn: str(img_dir / fn))

    app = QApplication.instance() or QApplication([])
    win = mw_mod.MainWindow()
    try:
        pr = win.page_report
        assert pr.chk_elements.isChecked() is True
        win._last_elements_results = StructuralElementsExtractor(sap, geometry_extractor=_FakeGeom()).extract_all()

        ok = win.generate_report_draft()
        assert ok is True
        assert "Metrado y Propiedades de Elementos Estructurales" in pr.doc_preview_browser.toPlainText()

        # Al desmarcar, debe aparecer como OMITIDO en Trazabilidad
        pr.chk_elements.setChecked(False)
        app.processEvents()
        ok2 = win.generate_report_draft()
        assert ok2 is True
        trace_texts = [
            pr.table_traceability.item(r, 4).text()
            for r in range(pr.table_traceability.rowCount())
            if pr.table_traceability.item(r, 0).text() == "Elementos Estructurales"
        ]
        assert trace_texts == ["OMITIDO"]
    finally:
        win.close()


def test_section_cut_renderer_and_integration(tmp_path, monkeypatch):
    from report.section_cut_renderer import SectionCutRenderer
    from analysis.structural_elements_extractor import ElementGroupSummary, StructuralElementsResult

    tables = _make_fake_tables()
    sap, _ = _make_fake_sap(tables)
    import analysis.structural_elements_extractor as mod
    monkeypatch.setattr(
        mod.TableExtractor, "get_table",
        lambda self, name, columns_to_keep=None: tables.get(name, pd.DataFrame()).copy(),
    )
    el_res = StructuralElementsExtractor(sap, geometry_extractor=_FakeGeom()).extract_all()

    # Agregar un caso circular y un fallback sin cotas
    el_res.element_groups.extend([
        ElementGroupSummary(
            category="Columnas", section_name="COL_CIRC", shape_or_type="Concrete Circle",
            dimensions="Ø=40.0 cm", material="CONC210", strength_summary="f'c=210.0 kgf/cm²",
            cover_summary="rec. 4.0 cm", modifiers_summary="Sin reducción (1.00)",
            count=2, stories_summary="Piso 1", geometry_dims={"diameter": 0.40},
        ),
        ElementGroupSummary(
            category="Arriostres", section_name="DIAG_GEN", shape_or_type="General",
            dimensions="A=0.0120 m²", material="A992Fy50", strength_summary="fy=3515.4 kgf/cm²",
            cover_summary="N/D", modifiers_summary="Sin reducción (1.00)",
            count=4, stories_summary="Piso 1", geometry_dims={"area_m2": 0.012},
        ),
    ])

    cuts_dir = tmp_path / "cuts"
    cuts = SectionCutRenderer().render_all_cuts(el_res, str(cuts_dir))
    assert set(cuts.keys()) == {"Columnas", "Vigas", "Muros / Placas", "Arriostres"}
    # Verificar que todos los PNG existen y tienen tamaño > 1KB
    total_pngs = 0
    for cat, items in cuts.items():
        names = [i["section_name"] for i in items]
        assert len(names) == len(set(names))  # deduplicado
        for it in items:
            assert os.path.isfile(it["image_path"])
            assert os.path.getsize(it["image_path"]) > 1000
            total_pngs += 1
    assert total_pngs == 8

    # Integración en Word (.docx)
    meta = ProjectMetadata()
    meta.project_name = "Edificio Cortes"
    cov = CoverConfig(structure_image_path=render_structure_placeholder(str(tmp_path / "st.png")))
    rb = ReportBuilder(meta, cover_config=cov)
    rb.add_introduction_section()
    rb.add_structural_elements_section(el_res, section_cut_images=cuts)
    out_docx = tmp_path / "with_cuts.docx"
    rb.save_docx(str(out_docx))

    doc = Document(str(out_docx))
    txt_all = "\n".join(p.text for p in doc.paragraphs)
    assert "Cortes Gráficos de Secciones Estructurales" in txt_all
    assert txt_all.index("Cortes Gráficos de Secciones Estructurales") < txt_all.index("Elementos Estructurales Agrupados por Categoría")
    # Una tabla visual dedicada por categoría presente
    cut_tbls = [
        t for t in doc.tables
        if t.rows and t.cell(0, 0).text.startswith("Cortes de Secciones — ")
    ]
    assert len(cut_tbls) == 4
    for ct in cut_tbls:
        assert ct.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
        assert ct.rows[0]._tr.trPr.find(qn("w:cantSplit")) is not None
    # Al menos portada + header + 8 cortes embebidos
    assert len(doc.inline_shapes) >= 9

    # Integración en Vista Previa HTML Dark Mode y Trazabilidad
    payload = ReportPayload(
        metadata=meta,
        export_config=ExportConfig(cover=cov),
        sections=ReportSectionsSelection(elements=True, spectrum=False, modal=False, drifts=False, irregularities=False, system=False),
        elements_results=el_res,
        section_cut_images=cuts,
    )
    html_out = render_document_preview_html(payload, {}, {})
    assert "Cortes de Secciones — Columnas" in html_out
    assert "Cortes de Secciones — Vigas" in html_out
    assert "Cortes de Secciones — Muros / Placas" in html_out
    assert "<img src=\"file:///" in html_out

    trace = {(r.section, r.field): r for r in build_traceability_matrix(payload)}
    assert "8 corte(s) gráfico(s)" in trace[("Elementos Estructurales", "Secciones / Cortes del modelo")].value_summary
    assert trace[("Elementos Estructurales", "Secciones / Cortes del modelo")].status == "OK"
