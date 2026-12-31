"""
test_etabs_connection.py
Conexión, preflight y verificación con un modelo ETABS simulado. Las tuplas devueltas
reproducen el formato observado en ETABS 22.1 vía comtypes.
"""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import etabs.etabs_connector as ec
from etabs.etabs_connector import ETABSConnector

CASOS = ("CM", "CV", "Modal", "SX", "SY")
COMBOS = {
    "PESO": ((0, 0), ("CM", "CV"), (1.0, 0.25)),
    "DERIVA XX": ((0,), ("SX",), (4.5,)),
    "ANIDADA": ((1,), ("DERIVA XX",), (2.0,)),
}


def _tabla(filas):
    cols = tuple(filas[0]) if filas else (None,)
    data = [None if v is None else str(v) for f in filas for v in f.values()]
    return [cols, 1, cols, len(filas), tuple(data), 0 if filas else 1]


class FakeSap:
    """SapModel mínimo: 3 pisos, sismos SX/SY y combinaciones de deriva ×4.5."""

    def __init__(self, corridos=True):
        self.units, self.dead = 9, False
        self.selection = [("CM",), ("PESO",)]
        self.corridos = corridos
        sap = self

        class LoadCases:
            def GetNameList(s): sap._ping(); return [len(CASOS), CASOS, 0]
            def GetTypeOAPI(s, n): return [{"CM": 1, "CV": 1, "Modal": 3}.get(n, 4), 0, 0]

        class RespCombo:
            def GetNameList(s): sap._ping(); return [len(COMBOS), tuple(COMBOS), 0]
            def GetCaseList(s, n):
                if n not in COMBOS: return [0, None, None, None, 1]
                k, c, f = COMBOS[n]; return [len(c), k, c, f, 0]

        class Analyze:
            def GetCaseStatus(s): return [len(CASOS), CASOS, tuple(4 if sap.corridos else 1 for _ in CASOS), 0]

        class Story:
            def GetStories(s):
                k = 1000.0 if sap.units == 9 else 1.0
                return [3, ("Base", "P1", "P2", "P3"), (0.0, 3 * k, 6 * k, 9 * k), (), 0]

        class DatabaseTables:
            def GetLoadCasesSelectedForDisplay(s): return [1, sap.selection[0], 0]
            def GetLoadCombinationsSelectedForDisplay(s): return [1, sap.selection[1], 0]
            def SetLoadCasesSelectedForDisplay(s, n): sap.selection[0] = tuple(n)
            def SetLoadCombinationsSelectedForDisplay(s, n): sap.selection[1] = tuple(n)
            def GetTableForDisplayArray(s, name, GroupName=""): sap._ping(); return _tabla(sap.tables(name))

        self.LoadCases, self.RespCombo, self.Analyze = LoadCases(), RespCombo(), Analyze()
        self.Story, self.DatabaseTables = Story(), DatabaseTables()

    def _ping(self):
        if self.dead:
            raise OSError(-2147023174, "El servidor RPC no está disponible.")

    def GetPresentUnits(self): self._ping(); return self.units
    def SetPresentUnits(self, u): self._ping(); self.units = u; return 0
    def GetModelFilename(self): self._ping(); return "C:\\modelos\\Prueba.EDB"

    def tables(self, name):
        pisos = ("P3", "P2", "P1")
        if name == "Story Drifts":
            return [dict(Story=p, OutputCase="DERIVA XX", StepType="Max", Direction=d, Drift=0.003)
                    for p in pisos for d in ("X", "Y")]
        if name == "Story Forces":
            return ([dict(Story=p, OutputCase=c, Location="Bottom", P=0, VX=v if c == "SX" else 0, VY=v if c == "SY" else 0)
                     for c in ("SX", "SY") for p, v in zip(pisos, (20, 40, 50))]
                    + [dict(Story=p, OutputCase="PESO", Location="Bottom", P=w, VX=0, VY=0)
                       for p, w in zip(pisos, (100, 200, 300))])
        if name == "Modal Participating Mass Ratios":
            return [dict(Case="Modal", Mode=1, Period=0.45, UX=0.9, UY=0.0, RZ=0, SumUX=0.9, SumUY=0.0, SumRZ=0),
                    dict(Case="Modal", Mode=2, Period=0.40, UX=0.05, UY=0.95, RZ=0, SumUX=0.95, SumUY=0.95, SumRZ=0)]
        if name == "Load Case Definitions - Response Spectrum":
            return [dict(Name=c, LoadName=u, Function="F", TransAccSF=9.80665, EccenRatio=0.05)
                    for c, u in (("SX", "U1"), ("SY", "U2"))]
        return []


def _connector(sap):
    c = ETABSConnector()
    c.SapModel = sap
    return c


def test_connect_falla_rapido_si_etabs_no_esta_abierto(monkeypatch):
    monkeypatch.setattr(ec, "is_process_running", lambda _n: False)
    monkeypatch.setattr(ec.time, "sleep", lambda s: pytest.fail("no debe esperar"))
    c = _connector(FakeSap())
    with pytest.raises(ConnectionError, match="no está abierto"):
        c.connect()
    assert c.SapModel is None  # no conserva la conexión anterior


def test_componentes_de_combinacion_anidada_y_estado():
    c = _connector(FakeSap())
    assert c.get_combo_components("DERIVA XX") == [("SX", "ResponseSpectrum", 4.5)]
    assert c.get_combo_components("ANIDADA") == [("SX", "ResponseSpectrum", 9.0)]
    assert c.get_combo_components("SX") == []
    assert c.get_cases_without_results(["SX", "PESO"]) == []
    assert _connector(FakeSap(corridos=False)).get_cases_without_results(["PESO", "SX"]) == ["CM", "CV", "SX"]


def test_is_alive_detecta_desconexion():
    sap = FakeSap()
    c = _connector(sap)
    assert c.is_alive() is True
    sap.dead = True
    assert c.is_alive() is False


@pytest.fixture
def win(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    import analysis.drift_analysis as da
    import gui.main_window as mw

    monkeypatch.setattr(mw, "LAST_SESSION_PATH", str(tmp_path / "s.json"))
    monkeypatch.setattr(mw, "COMPANY_PROFILE_PATH", str(tmp_path / "c.json"))
    monkeypatch.setattr(mw, "REPORT_CONFIG_PATH", str(tmp_path / "r.json"))
    monkeypatch.setattr(mw, "IMAGES_DIR", str(tmp_path))
    monkeypatch.setattr(mw, "get_image_path", lambda f: str(tmp_path / f))
    monkeypatch.setattr(da, "get_image_path", lambda f: str(tmp_path / f))
    app = QApplication.instance() or QApplication([])
    w = mw.MainWindow()
    w.dialogs = []
    for kind in ("warning", "critical", "information"):
        monkeypatch.setattr(mw.QMessageBox, kind, staticmethod(lambda *a, k=kind: w.dialogs.append((k, a[1], a[2]))))
    yield w
    w.close()
    app.processEvents()


def _conectar(w, sap, deriva="DERIVA XX"):
    w.connector, w.sap_model = _connector(sap), sap
    p = w.page_etabs
    for combo, name in ((p.combo_peso, "PESO"), (p.combo_sx, "SX"), (p.combo_sy, "SY"),
                        (p.combo_deriva_x, deriva), (p.combo_deriva_y, deriva)):
        combo.setCurrentText(name)


def test_verificacion_completa_restaura_estado_y_corrige_factor(win):
    sap = FakeSap()
    _conectar(win, sap)
    win.verify_from_etabs()
    assert sap.units == 9 and sap.selection == [("CM",), ("PESO",)]
    # 0.003 × 6.0/4.5 = 0.004 (R = 8 pide 0.75·8 = 6.0 y la combinación trae 4.5)
    assert win._last_drift_results["X"]["max_drift"] == pytest.approx(0.004)
    assert win._last_modal_results["period_x"] == pytest.approx(0.45)
    avisos = " ".join(win._audit_warnings)
    assert "×4.500" in avisos and "30 %" in avisos and "Cortante basal" not in " ".join(
        a for a in win._audit_warnings if "sin datos" in a)


def test_desconexion_borra_resultados_anteriores(win):
    sap = FakeSap()
    _conectar(win, sap)
    win.verify_from_etabs()
    assert "CUMPLE" in win.tabs_res["Derivas X"]["lbl_state"].text()
    sap.dead = True
    win.verify_from_etabs()
    assert win.sap_model is None and win._last_modal_results is None and win._last_drift_results == {}
    assert win.tabs_res["Derivas X"]["lbl_state"].text() == "Sin datos"
    assert win.badge_app_status.text() == "DESCONECTADO"
    assert win.dialogs[-1][:2] == ("critical", "ETABS no responde")


def test_desconexion_a_media_lectura_descarta_parciales(win):
    sap = FakeSap()
    _conectar(win, sap)
    original = sap.tables

    def corta(name):
        if name == "Modal Participating Mass Ratios":
            sap.dead = True
            sap._ping()
        return original(name)
    sap.tables = corta
    win.verify_from_etabs()
    assert win._last_drift_results == {} and win.connector is None
    assert win.dialogs[-1][1] == "Verificación interrumpida"


def test_preflight_avisa_caso_inexistente_y_sin_resultados(win):
    _conectar(win, FakeSap(), deriva="NO EXISTE")
    win.verify_from_etabs()
    assert "'NO EXISTE' no existe" in win.dialogs[-1][2]
    _conectar(win, FakeSap(corridos=False))
    win.verify_from_etabs()
    assert "Run Analysis" in win.dialogs[-1][2] and win._last_drift_results == {}


def test_irregularidad_en_una_direccion_reduce_ambos_r(win):
    win.page_irreg.checks_ia[0][2].setChecked(True)  # Piso blando solo en X
    assert win._calcular_factores_irreg() == (0.75, 0.75, 1.0, 1.0)
    assert win.sum_rx.text() == "Rx: 6.00" and win.sum_ry.text() == "Ry: 6.00"


def test_cambiar_parametros_invalida_borrador_y_sincroniza_material(win):
    for accion in (
        lambda: win.page_loc.combo_perfil.setCurrentText("S3"),
        lambda: win.page_struc.combo_sistema_x.setCurrentText("Concreto Armado: Muros de Ductilidad Limitada"),
        lambda: win.page_irreg.checks_ip[0][2].setChecked(True),
        lambda: win.page_loc.txt_project.setText("Otro nombre"),
    ):
        win._draft_dirty = False
        accion()
        assert win._draft_dirty is True
    assert win.page_etabs.combo_material.currentText() == "Muros de Ductilidad Limitada"
    assert win.metadata.project_name == "Otro nombre"


def test_borrador_usa_espectro_actual_y_rechaza_parametros_incompletos(win, tmp_path):
    png = tmp_path / "Espectro_E030.png"
    png.write_bytes(b"viejo")
    assert win.generate_report_draft() is True
    assert png.read_bytes()[:4] == b"\x89PNG"
    win.page_loc.txt_zona.setText("0.45")
    win.page_loc.combo_perfil.setCurrentText("S4")   # exige estudio de sitio
    assert win.generate_report_draft() is False
    assert win.dialogs[-1][1] == "Parámetros incompletos"


def test_abrir_y_cerrar_no_pierde_datos_del_proyecto(tmp_path, win):
    import gui.main_window as mw
    m = win.metadata
    m.project_name, m.client_name, m.engineer_name, m.code_project = "Torre", "Cliente", "Ing. Uno", "PROY-003"
    m.save_to_file(mw.LAST_SESSION_PATH)
    otra = mw.MainWindow()
    otra.close()
    datos = mw.ProjectMetadata.load_from_file(mw.LAST_SESSION_PATH)
    assert (datos.project_name, datos.client_name, datos.engineer_name, datos.code_project) == (
        "Torre", "Cliente", "Ing. Uno", "PROY-003")


def test_tabla_de_derivas_muestra_valor_de_etabs_y_factor(win):
    _conectar(win, FakeSap())
    win.verify_from_etabs()
    res = win._last_drift_results["X"]
    fila = res["df"].iloc[0]
    assert (fila["Deriva ETABS"], fila["Factor"], fila["Drift"]) == pytest.approx((0.003, 6.0 / 4.5, 0.004))
    assert "a 6.000" in res["factor_note"]
    tab = win.tabs_res["Derivas X"]
    assert "(ETABS 0.00300 × 1.333)" in tab["lbl_state"].text()
    textos = {tab["table"].horizontalHeaderItem(c).text(): tab["table"].item(0, c).text()
              for c in range(tab["table"].columnCount())}
    assert (textos["Deriva ETABS"], textos["Factor"], textos["Drift"]) == ("0.003", "1.33333", "0.004")


@pytest.mark.parametrize("r", [6.0, 8.0])
def test_deriva_inelastica_no_depende_del_r_elegido(r):
    """Con espectro y factor hechos con el mismo R, 0.75·R·(deriva elástica/R) es constante."""
    from analysis.normative_checks import factor_deriva_normativo
    deriva_elastica = 0.00151 * 8.0  # SXDIN del modelo, espectro con R = 8
    assert deriva_elastica / r * factor_deriva_normativo(r, False) == pytest.approx(0.00906)


@pytest.mark.parametrize("con_g,sufijo,maximo", [(True, "_cm-s2", 137.906), (False, "_g", 0.140625)])
def test_exportar_espectro_desde_la_ventana(win, tmp_path, monkeypatch, con_g, sufijo, maximo):
    import numpy as np
    import gui.main_window as mw
    for le, v in ((win.page_loc.txt_zona, "0.45"), (win.page_loc.txt_s, "1.0"), (win.page_loc.txt_u, "1.0")):
        le.setText(v)
    monkeypatch.setattr(win, "_ask_spectrum_options", lambda: (con_g, "cm/s²"))
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(tmp_path / "Esp.txt"), "")))
    win._export_spectrum_txt()
    datos = np.loadtxt(tmp_path / f"Esp_X_ETABS{sufijo}.txt")
    assert datos[:, 1].max() == pytest.approx(maximo, abs=1e-3)
    assert ("U1 → 1 " in win.dialogs[-1][2]) is con_g
    win._sync_metadata_from_ui()
    assert mw.ProjectMetadata.load_from_file(mw.LAST_SESSION_PATH).spectrum_times_g is con_g


def test_dialogo_actualiza_factores_y_toma_unidad_de_etabs(win):
    from gui.spectrum_export_dialog import SpectrumExportDialog
    dlg = SpectrumExportDialog(False, _connector(FakeSap()).get_acceleration_unit())
    assert dlg.values() == (False, "mm/s²") and "U1 → 9806.65" in dlg.lbl_factores.text()
    dlg.chk_g.setChecked(True)
    assert "U1 → 1 " in dlg.lbl_factores.text() and "U2 → 0.3 " in dlg.lbl_factores.text()


def test_grafica_muestra_siempre_ambas_direcciones_y_explica_el_factor(win):
    def curvas():
        win._update_graph()
        ax = win.irreg_graph_canvas.axes
        return {l.get_label(): max(l.get_ydata()) for l in ax.get_lines() if l.get_label().startswith("Espectro")}

    nota = win.page_irreg.lbl_art_24_3
    assert list(curvas()) == ["Espectro X-X (R=8.00)", "Espectro Y-Y (R=8.00)"] and nota.isHidden()

    win.page_irreg.checks_ip[2][3].setChecked(True)  # Esquinas entrantes solo en Y
    c = curvas()
    assert list(c) == ["Espectro X-X (R=7.20)", "Espectro Y-Y (R=7.20)"]
    assert len(set(c.values())) == 1
    assert "X = 1.00, Y = 0.90 → rige 0.90" in nota.text() and not nota.isHidden()

    win.page_struc.combo_sistema_y.setCurrentText("Concreto Armado: Muros Estructurales")
    c = curvas()
    assert list(c) == ["Espectro X-X (R=7.20)", "Espectro Y-Y (R=5.40)"]
    assert c["Espectro Y-Y (R=5.40)"] == pytest.approx(c["Espectro X-X (R=7.20)"] * 7.2 / 5.4)


def test_dialogo_avisa_si_cambia_la_unidad_de_la_exportacion(win):
    from gui.spectrum_export_dialog import SpectrumExportDialog
    dlg = SpectrumExportDialog(True, "mm/s²", unidad_anterior="cm/s²")
    assert "exportación anterior fue en cm/s²" in dlg.lbl_factores.text()
    dlg.combo_unidad.setCurrentText("cm/s²")
    assert "exportación anterior" not in dlg.lbl_factores.text()


def test_autoseleccion_prefiere_el_caso_base(win, monkeypatch):
    c = _connector(FakeSap())
    monkeypatch.setattr(c, "get_load_cases", lambda: ["CM", "SXDIN", "SYDIN", "~TorsionSXDIN"])
    monkeypatch.setattr(c, "get_load_combinations", lambda: [
        "0.9 CM + SXDIN DIS", "0.9 CM + SYDIN DIS", "SXDIN DISEÑO", "SYDIN DISEÑO", "P D+0.25L",
        "DERIVA XX", "DERIVA YY", "DERIVA ESTATICA XX"])
    win.connector = c
    win._cargar_casos_carga()
    p = win.page_etabs
    assert [x.currentText() for x in (p.combo_peso, p.combo_sx, p.combo_sy, p.combo_deriva_x, p.combo_deriva_y)] == [
        "P D+0.25L", "SXDIN", "SYDIN", "DERIVA XX", "DERIVA YY"]


def test_combinacion_de_diseno_cubre_el_cortante_minimo(monkeypatch):
    c = _connector(FakeSap())
    assert c.find_scaled_combo("SX", 1.07) is None  # DERIVA XX (×4.5) no cuenta
    monkeypatch.setitem(COMBOS, "SX DISEÑO", ((0,), ("SX",), (1.07,)))
    assert c.find_scaled_combo("SX", 1.07005) == ("SX DISEÑO", 1.07)
    assert c.find_scaled_combo("SX", 1.20) is None and c.find_scaled_combo("SY", 1.07) is None


# ── Revisión técnica 2026-12-30 ───────────────────────────────────────
@pytest.mark.parametrize("lanza", [True, False])
def test_verificacion_se_detiene_si_etabs_rechaza_las_unidades(win, lanza):
    sap = FakeSap()
    _conectar(win, sap)

    def rechaza(u):
        if lanza:
            raise OSError("bloqueado")
        return 1  # la API informa el error sin lanzar excepción
    sap.SetPresentUnits = rechaza
    sap.tables = lambda name: pytest.fail(f"no debe leer '{name}' en otras unidades")
    win.verify_from_etabs()
    assert win.dialogs[-1][:2] == ("critical", "Unidades de ETABS")
    assert win._last_drift_results == {} and win._verified_with is None
    assert sap.units == 9


def test_avisa_si_no_se_restauran_las_unidades(win):
    sap = FakeSap()
    _conectar(win, sap)

    def solo_tonf_m(u):
        if u != 12:
            raise OSError("bloqueado")
        sap.units = u
        return 0
    sap.SetPresentUnits = solo_tonf_m
    win.verify_from_etabs()
    assert win._last_drift_results  # la lectura fue válida
    assert any("quedó en tonf-m" in a for a in win._audit_warnings)


def test_borrador_no_extrae_elementos_en_otras_unidades(win):
    sap = FakeSap()
    _conectar(win, sap)
    sap.SetPresentUnits = lambda u: 1
    assert win.generate_report_draft() is True
    assert win._last_elements_results is None
    assert any("tonf-m" in a for a in win._draft_warnings)


def test_ventana_usa_elevaciones_para_excluir_sotanos(win):
    sap = FakeSap()
    sap.Story.GetStories = lambda: [3, ("Base", "P1", "P2", "P3"), (-3.0, 0.0, 3.0, 6.0), (), 0]
    _conectar(win, sap)
    win.verify_from_etabs()
    assert win._last_system_results["X"]["base_story"] == "P2"


def test_zonificacion_ilegible_se_avisa_en_pantalla_y_en_el_reporte(win, monkeypatch):
    import gui.main_window as mw
    from PyQt6.QtWidgets import QApplication

    def falla(_nombre):
        raise ValueError("Import openpyxl failed")
    monkeypatch.setattr(mw, "GestorBaseDatos", falla)
    otra = mw.MainWindow()
    try:
        QApplication.instance().processEvents()
        tipo, titulo, texto = win.dialogs[-1]
        assert (tipo, titulo) == ("warning", "Zonificación no disponible")
        assert "openpyxl" in texto and "Z = 0.45" in texto
        assert any("zonificación" in a.lower() for a in otra._project_warnings())
    finally:
        otra.close()
    assert not any("zonificación" in a.lower() for a in win._project_warnings())
