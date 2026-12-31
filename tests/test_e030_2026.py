"""
test_e030_2026.py
Reglas de la E.030-2026 (RM 183-2026-VIVIENDA): tablas, espectro, irregularidades y conclusiones.
Los valores esperados están transcritos de la norma, no del código.
"""
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest
from shapely.geometry import Polygon

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analysis.conclusions_engine import generar_textos_conclusiones
from analysis.geometry_extractor import GeometryExtractor
from analysis.irregularity_analysis import IrregularityAnalysis
from analysis.normative_checks import (
    auditar_caso_espectral, factor_deriva_combinacion, factor_deriva_normativo,
    factores_detectados, verificar_cortante_minimo, verificar_restriccion_irregularidad,
    verificar_sistema_permitido,
)
from analysis.plan_irregularities import (
    check_diaphragm_discontinuity, check_reentrant_corners,
    check_vertical_geometric_irregularity, run_plan_irregularities,
)
from analysis.spectrum_analysis import CalculadoraE030, ParametrosSitio
from analysis.system_classification import SystemClassification
from config.normativa_e030 import (
    DRIFT_LIMITS, TABLA_PERIODOS, TABLA_R0, TABLA_S, combinar_factores_irregularidad,
    limite_deriva_de_sistema,
)
from database.gestor_db import GestorBaseDatos

PORTICOS = "Concreto Armado: Pórticos"
CAT_A, CAT_B, CAT_C = "A - Edificaciones Esenciales", "B - Edificaciones Importantes", "C - Edificaciones Comunes"


class FakeExtractor:
    def __init__(self, tables):
        self.tables = tables

    def get_table(self, name, columns_to_keep=None):
        return self.tables.get(name, pd.DataFrame()).copy()


# ── Tablas ────────────────────────────────────────────────────────────
def test_tablas_4_5_10_y_14():
    assert TABLA_PERIODOS == {
        "S0": (0.3, 3.0), "S1": (0.4, 2.5), "S2": (0.6, 2.0), "S3": (0.9, 1.6), "S4": (1.2, 1.6),
    }
    assert TABLA_S[0.45] == {"S0": 0.8, "S1": 1.0, "S2": 1.1, "S3": 1.2, "S4": None}
    assert TABLA_S[0.10]["S3"] == 1.6
    assert TABLA_R0["Concreto Armado: Muros de Ductilidad Limitada"] == 3.5
    assert DRIFT_LIMITS["Muros de Ductilidad Limitada"] == 0.004
    assert DRIFT_LIMITS["Concreto Armado"] == 0.007


def test_limite_de_deriva_segun_sistema():
    assert limite_deriva_de_sistema("Concreto Armado: Muros de Ductilidad Limitada") == "Muros de Ductilidad Limitada"
    assert limite_deriva_de_sistema("Acero: SCBF") == "Acero"
    assert {limite_deriva_de_sistema(s) for s in TABLA_R0} <= set(DRIFT_LIMITS)


def test_art_24_3_menor_factor_entre_direcciones(tmp_path):
    assert combinar_factores_irregularidad(0.75, 1.0, 1.0, 0.9) == (0.75, 0.9)

    from generar_espectros_lote import resolver_parametros
    p = resolver_parametros(
        {"Z": 0.45, "suelo": "S1", "categoria": CAT_C},
        {"nombre": "M1", "sistema_x": PORTICOS, "sistema_y": PORTICOS, "ia_x": 0.75},
    )
    assert p["Rx"] == p["Ry"] == pytest.approx(6.0)


# ── Espectro ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("tp,tl", [(0.6, 2.0), (0.53, 2.23), (1.2, 1.6), (0.3, 3.0)])
def test_espectro_incluye_quiebres_y_termina_en_t_max(tp, tl):
    calc = CalculadoraE030(ParametrosSitio(0.45, 1.0, 1.1, tp, tl, 8.0, 8.0))
    df = calc.generar_espectro("X")
    t = df["Periodo"].to_numpy()
    assert t[0] == 0.0 and t[-1] == pytest.approx(10.0)
    assert (np.diff(t) > 0).all()
    for quiebre in (0.2 * tp, tp, tl):
        assert np.isclose(t, quiebre).any()
    meseta = 0.45 * 1.0 * 2.5 * 1.1 / 8.0
    assert np.interp(tp, t, df["Aceleracion"]) == pytest.approx(meseta)
    assert np.interp(tl, t, df["Aceleracion"]) == pytest.approx(meseta * tp / tl)
    assert df["Aceleracion"].iloc[0] == pytest.approx(meseta / 2.5)


@pytest.mark.parametrize("kwargs", [dict(Tp=2.0, Tl=1.0), dict(S=0.0), dict(U=-1.0), dict(Z=0.0), dict(Rx=0.0)])
def test_parametros_invalidos_se_rechazan(kwargs):
    base = dict(Z=0.45, U=1.0, S=1.0, Tp=0.4, Tl=2.5, Rx=8.0, Ry=8.0)
    with pytest.raises(ValueError):
        ParametrosSitio(**{**base, **kwargs})


def test_txt_para_etabs_se_relee_igual(tmp_path):
    from utils.exportador import guardar_para_etabs
    df = CalculadoraE030(ParametrosSitio(0.35, 1.0, 1.15, 0.6, 2.0, 8.0, 8.0)).generar_espectro("X")
    data = np.loadtxt(guardar_para_etabs(df, "esp", str(tmp_path)))
    assert data.shape == (len(df), 2)
    assert np.allclose(data, df.to_numpy(), atol=1e-6)


# ── Tablas N° 9 y N° 13 ───────────────────────────────────────────────
def test_sistemas_permitidos():
    assert "Tabla N° 9" in verificar_sistema_permitido(CAT_A, 0.35, PORTICOS)
    assert verificar_sistema_permitido(CAT_A, 0.10, PORTICOS) is None
    assert verificar_sistema_permitido(CAT_A, 0.45, "Concreto Armado: Dual") is None
    assert verificar_sistema_permitido(CAT_B, 0.45, PORTICOS) is None
    assert verificar_sistema_permitido(CAT_B, 0.45, "Acero: Pórticos Ordinarios (OMF)")
    assert verificar_sistema_permitido(CAT_C, 0.45, PORTICOS) is None


@pytest.mark.parametrize("cat,z,irreg,extrema,prohibido", [
    (CAT_A, 0.45, True, False, True), (CAT_A, 0.10, True, False, False), (CAT_A, 0.10, True, True, True),
    (CAT_B, 0.25, True, False, False), (CAT_B, 0.25, True, True, True), (CAT_B, 0.10, True, True, False),
    (CAT_C, 0.35, True, True, True), (CAT_C, 0.25, True, True, True), (CAT_C, 0.10, True, True, False),
])
def test_restricciones_de_irregularidad(cat, z, irreg, extrema, prohibido):
    assert bool(verificar_restriccion_irregularidad(cat, z, irreg, extrema)) is prohibido


def test_restriccion_zona_2_admite_edificios_bajos():
    assert verificar_restriccion_irregularidad(CAT_C, 0.25, True, True, n_pisos=2) is None
    assert verificar_restriccion_irregularidad(CAT_C, 0.25, True, True, n_pisos=5, altura_m=15.0)


# ── Factor de deriva ──────────────────────────────────────────────────
def test_factor_deriva_normativo():
    assert factor_deriva_normativo(8.0, irregular=False) == pytest.approx(6.0)
    assert factor_deriva_normativo(6.0, irregular=True) == pytest.approx(5.1)


@pytest.mark.parametrize("escala,objetivo,factor,avisa", [
    (6.0, 6.0, 1.0, False),        # ya amplificada según la norma
    (4.5, 6.0, 6.0 / 4.5, True),   # DERIVA XX = 4.5·SXDIN con R = 8
    (1.0, 6.0, 6.0, True),         # combinación sin amplificar
    (8.0, 6.0, 1.0, True),         # amplifica de más: se mantiene
])
def test_factor_de_combinacion(escala, objetivo, factor, avisa):
    f, aviso = factor_deriva_combinacion([("SXDIN", "ResponseSpectrum", escala)], objetivo)
    assert f == pytest.approx(factor)
    assert bool(aviso) is avisa


def test_factor_de_combinacion_ignora_gravedad_y_datos_ilegibles():
    comp = [("CM", "LinearStatic", 1.25), ("SX", "ResponseSpectrum", 1.0)]
    assert factor_deriva_combinacion(comp, 6.0)[0] == pytest.approx(6.0)
    f, aviso = factor_deriva_combinacion([], 6.0)
    assert f == 1.0 and "No se pudo leer" in aviso


# ── Auditoría de casos espectrales y cortante mínimo ──────────────────
def _caso(cargas, ecc="0.05", sf="9.80665", orto=0.30):
    return pd.DataFrame([
        {"Name": "SX", "LoadName": u, "Function": "FX", "EccenRatio": ecc,
         "TransAccSF": sf if u == "U1" else str(float(sf) * orto)} for u in cargas
    ])


def test_auditoria_de_caso_espectral():
    funcion = pd.DataFrame([{"Name": "FX", "Period": "0", "Value": "0.05"}, {"Name": "FX", "Period": "0.2", "Value": "0.1406"}])
    ok = auditar_caso_espectral(_caso(["U1", "U2"]), "SX", "X", 0.1406, [pd.DataFrame(), funcion])
    assert ok == []
    solo_u1 = auditar_caso_espectral(_caso(["U1"]), "SX", "X")
    assert len(solo_u1) == 1 and "30 %" in solo_u1[0]
    assert any("no corresponde" in m for m in auditar_caso_espectral(_caso(["U1"]), "SX", "Y"))
    assert any("5 %" in m for m in auditar_caso_espectral(_caso(["U1", "U2"], ecc="0"), "SX", "X"))
    distinto = auditar_caso_espectral(_caso(["U1", "U2"]), "SX", "X", 0.2, [funcion])
    assert len(distinto) == 1 and "0.1406" in distinto[0]


def test_cortante_minimo():
    # V est = 0.45·1·1.1·(2.5/8)·1000 = 154.69 tonf
    r = verificar_cortante_minimo(0.45, 1.0, 1.1, 0.6, 2.0, 8.0, 0.4, 1000.0, 100.0, irregular=False)
    assert r["v_estatico"] == pytest.approx(154.6875)
    assert r["v_minimo"] == pytest.approx(0.8 * 154.6875)
    assert r["cumple"] is False and r["factor_escala"] == pytest.approx(1.2375)
    # C/R mínimo 0.11 gobierna con T largo, y 90 % en irregulares
    r = verificar_cortante_minimo(0.45, 1.0, 1.0, 0.6, 2.0, 8.0, 3.0, 1000.0, 60.0, irregular=True)
    assert r["v_estatico"] == pytest.approx(0.45 * 0.11 * 1000)
    assert r["cumple"] is True and r["factor_escala"] == 1.0


# ── Clasificación del sistema ─────────────────────────────────────────
def _clasificar(direccion, piers, extra=None, caso="S"):
    story = pd.DataFrame([{"Story": "P1", "OutputCase": caso, "Location": "Bottom", f"V{direccion}": 100.0}])
    df = pd.DataFrame([{"Story": "P1", "OutputCase": caso, "Location": "Bottom", **p} for p in piers])
    sc = SystemClassification.__new__(SystemClassification)
    sc.sap_model = None
    sc.extractor = FakeExtractor({"Story Forces": story, "Pier Forces": df, **(extra or {})})
    return sc.classify(direccion, caso)


def test_muro_en_y_aporta_cortante_en_y():
    ang = {"Pier Section Properties": pd.DataFrame([{"Story": "P1", "Pier": "PY", "AxisAngle": "90"}])}
    r = _clasificar("Y", [{"Pier": "PY", "V2": 85.0, "V3": 1.0}], ang)
    assert (r["classification"], r["r0"]) == ("Muros Estructurales", 6)
    assert r["pct_muros_base"] == pytest.approx(85.0)
    # El mismo muro casi no aporta en X
    r = _clasificar("X", [{"Pier": "PY", "V2": 5.0, "V3": 2.0}], ang)
    assert r["pct_muros_base"] == pytest.approx(2.0) and r["r0"] == 8


def test_sin_orientacion_usa_v2_y_lo_informa():
    r = _clasificar("Y", [{"Pier": "PY", "V2": 85.0, "V3": 1.0}])
    assert r["pct_muros_base"] == pytest.approx(85.0) and "V2" in r["note"]


def test_muros_sin_pier_label_se_advierten():
    r = _clasificar("X", [], {"Pier Forces": pd.DataFrame(), "Wall Object Connectivity": pd.DataFrame([{"UniqueName": "1"}])})
    assert r["r0"] == 8 and "Pier Labels" in r["note"]


# ── Irregularidades ───────────────────────────────────────────────────
def test_esquinas_exigen_el_mismo_entrante():
    cuadrado = Polygon([(0, 0), (20, 0), (20, 20), (0, 20)])
    dos = cuadrado.difference(Polygon([(14, 18), (20, 18), (20, 20), (14, 20)])).difference(
        Polygon([(0, 0), (2, 0), (2, 7), (0, 7)]))
    assert check_reentrant_corners(dos)["has_irregularity"] is False
    real = cuadrado.difference(Polygon([(14, 14), (20, 14), (20, 20), (14, 20)]))
    r = check_reentrant_corners(real)
    assert r["has_irregularity"] is True and (r["ratio_x"], r["ratio_y"]) == pytest.approx((0.3, 0.3))


def test_patio_interior_no_es_esquina_entrante():
    patio = Polygon([(0, 0), (20, 0), (20, 20), (0, 20)], [[(7, 7), (13, 7), (13, 13), (7, 13)]])
    assert check_reentrant_corners(patio)["has_irregularity"] is False


def test_diafragma_sin_losas_y_seccion_neta():
    planta = Polygon([(0, 0), (20, 0), (20, 10), (0, 10)])
    assert check_diaphragm_discontinuity(planta, [])["no_data"] is True
    # Abertura de 6×6 = 18 % del área, pero la sección neta en X=10 es 4/10
    losa = planta.difference(Polygon([(7, 2), (13, 2), (13, 8), (7, 8)]))
    r = check_diaphragm_discontinuity(planta, [losa])
    assert r["has_irregularity"] is False
    assert r["net_section_ratio"] == pytest.approx(0.4)


def test_sotanos_excluidos_de_geometria_vertical():
    def piso(b):
        return {"perimeter": Polygon([(0, 0), (b, 0), (b, 10), (0, 10)])}
    pisos = {"Azotea": piso(10), "P2": piso(10), "P1": piso(10), "Cisterna": piso(20), "Fondo": piso(20)}
    orden = list(pisos)
    assert check_vertical_geometric_irregularity(pisos, orden)["has_irregularity"] is True
    r = check_vertical_geometric_irregularity(pisos, orden, basements={"Cisterna", "Fondo"})
    assert r["has_irregularity"] is False


def test_rigidez_descarta_caso_de_la_otra_direccion():
    filas = [("P3", "Ex", 20, 7000, 0.0), ("P2", "Ex", 40, 8000, 0.0), ("P1", "Ex", 60, 9000, 0.0),
             ("P3", "Ey", 0.001, 90000, 20), ("P2", "Ey", 0.001, 20, 40), ("P1", "Ey", 0.002, 5, 60)]
    df = pd.DataFrame([dict(Story=s, OutputCase=c, ShearX=v, StiffX=k, ShearY=vy) for s, c, v, k, vy in filas])
    ia = IrregularityAnalysis.__new__(IrregularityAnalysis)
    ia.extractor = FakeExtractor({"Story Stiffness": df})
    r = ia.check_soft_story("X", "SXDIN")
    assert r["used_case"] == "Ex" and r["has_irregularity"] is False


def test_factores_detectados():
    ia, ip, nombres = factores_detectados({
        "rigidez_X": {"has_irregularity": True, "has_extreme": False},
        "torsion_Y": {"has_irregularity": True, "has_extreme": True},
        "masa": {"has_irregularity": False}, "_plan_per_story": {},
    })
    assert (ia, ip) == (0.75, 0.60)
    assert nombres == ["piso blando", "torsión extrema"]


# ── Geometría y unidades ──────────────────────────────────────────────
class _ModeloPisos:
    def __init__(self, unidades, nombres, elevaciones):
        self._u = unidades
        self.Story = type("S", (), {"GetStories": lambda _s: [len(nombres) - 1, nombres, elevaciones, (), 0]})()

    def GetPresentUnits(self):
        return self._u


@pytest.mark.parametrize("unidades,k", [(12, 1.0), (9, 1000.0), (14, 100.0)])
def test_pisos_en_metros_en_cualquier_unidad(unidades, k):
    m = _ModeloPisos(unidades, ("Base", "P1", "P30", "P35"), (0.0, 4.0 * k, 99.0 * k, 115.0 * k))
    st = GeometryExtractor(m).extract_stories()
    assert list(st) == ["P35", "P30", "P1"]
    assert list(st.values()) == pytest.approx([115.0, 99.0, 4.0])


def test_niveles_bajo_cota_cero_se_conservan():
    m = _ModeloPisos(12, ("Base", "Cisterna", "P1", "P2"), (-6.0, -3.0, 0.0, 3.0))
    assert GeometryExtractor(m).extract_stories() == {"P2": 3.0, "P1": 0.0, "Cisterna": -3.0}


# ── Conclusiones ──────────────────────────────────────────────────────
def _deriva(valor, limite=0.007):
    return {"max_drift": valor, "limit": limite, "df": pd.DataFrame([
        {"Story": "P1", "Drift": valor, "Verification": "CUMPLE" if valor <= limite else "NO CUMPLE"}])}


def test_no_concluye_sobre_una_direccion_sin_datos():
    out = generar_textos_conclusiones({"X": _deriva(0.004)}, {}, 0.007)
    texto = " ".join(out["derivas"])
    assert "No se obtuvieron derivas en la dirección Y-Y" in texto
    assert "0.00000" not in texto and "0.00400 en la dirección X-X" in texto


def test_sin_resultados_no_hay_conformidad():
    out = generar_textos_conclusiones({}, {}, 0.007)
    assert "no se emite una conformidad" in " ".join(out["recomendaciones"])
    assert "conformes con la NTE" not in " ".join(out["recomendaciones"])


def test_conclusion_regular_lista_solo_lo_evaluado():
    masa = {"has_irregularity": False, "df": pd.DataFrame([{"Story": "P1", "Verificación": "CUMPLE"}])}
    out = generar_textos_conclusiones({"X": _deriva(0.004), "Y": _deriva(0.005)}, {"masa": masa}, 0.007)
    texto = " ".join(out["irregularidades"])
    assert "(masa)" in texto and "torsión" not in texto.split("Verificación a cargo")[0]
    assert "piso débil" in texto
    assert "Tablas N°11 y N°12" in texto


# ── Zonificación ──────────────────────────────────────────────────────
def test_zonificacion_corrige_diferencias_con_anexo_ii():
    db = GestorBaseDatos()
    assert not any("\n" in p for p in db.df["PROVINCIA"])
    assert db.obtener_info_zona("LORETO", "MARISCAL RAMÓN CASTILLA", "SANTA ROSA") == 0.10
    assert "SAN LUIS" in db.obtener_distritos("ÁNCASH", "CARLOS FERMÍN FITZCARRALD")


# ── Exportación con y sin g ───────────────────────────────────────────
@pytest.mark.parametrize("unidad,g", [("m/s²", 9.80665), ("cm/s²", 980.665), ("mm/s²", 9806.65)])
def test_exportar_con_g_o_sin_g_da_la_misma_aceleracion(tmp_path, unidad, g):
    from utils.exportador import factores_escala_etabs, guardar_para_etabs
    df = CalculadoraE030(ParametrosSitio(0.45, 1.0, 1.05, 0.6, 2.0, 8.0, 8.0)).generar_espectro("X")
    sin_g = np.loadtxt(guardar_para_etabs(df, "a", str(tmp_path)))[:, 1]
    con_g = np.loadtxt(guardar_para_etabs(df, "b", str(tmp_path), g))[:, 1]
    assert factores_escala_etabs(True, unidad) == pytest.approx((1.0, 0.3))
    assert factores_escala_etabs(False, unidad) == pytest.approx((g, 0.3 * g))
    assert con_g * 1.0 == pytest.approx(sin_g * g, abs=g * 1e-6)
    assert con_g.max() == pytest.approx(0.14765625 * g, abs=1e-5)


def test_auditoria_exige_30_por_ciento_y_acepta_archivo_con_g():
    assert auditar_caso_espectral(_caso(["U1", "U2"]), "SX", "X") == []
    assert "100% del sismo" in auditar_caso_espectral(_caso(["U1", "U2"], orto=1.0), "SX", "X")[0]
    # Archivo en cm/s² con Scale Factor 1 (0.01 al leer en metros)
    funcion = pd.DataFrame([{"Name": "FX", "Value": "144.8015"}])
    assert auditar_caso_espectral(_caso(["U1", "U2"], sf="0.01"), "SX", "X", 0.14765625, [funcion]) == []


@pytest.mark.parametrize("sf,texto,corregir", [
    ("0.01", "unidades distintas", "por 0.1 "),          # archivo en mm/s², factor 1 escrito en cm
    ("0.00980665", "dos veces", "por 0.102 "),           # archivo con g y factor con g
    ("0.0017", "Actualice la función espectral", None),  # diferencia real de parámetros
])
def test_aviso_explica_la_causa_de_la_diferencia(sf, texto, corregir):
    funcion = pd.DataFrame([{"Name": "FX", "Value": "1516.9662"}])
    msg, = auditar_caso_espectral(_caso(["U1", "U2"], sf=sf), "SX", "X", 0.1546875, [funcion])
    assert texto in msg and (corregir is None or corregir in msg)


@pytest.mark.parametrize("k_inferior,irregular,extrema", [(1200, False, False), (700, False, False), (690, True, False), (590, True, True)])
def test_piso_blando_es_irregular_solo_por_debajo_del_limite(k_inferior, irregular, extrema):
    df = pd.DataFrame([{"Story": "P2", "OutputCase": "E", "StiffX": 1000}, {"Story": "P1", "OutputCase": "E", "StiffX": k_inferior}])
    ia = IrregularityAnalysis.__new__(IrregularityAnalysis)
    ia.extractor = FakeExtractor({"Story Stiffness": df})
    r = ia.check_soft_story("X", "E")
    assert (r["has_irregularity"], r["has_extreme"]) == (irregular, extrema)


def test_grafica_de_rigidez_rotula_ambas_zonas():
    from matplotlib.figure import Figure
    from report.graph_exporter import shade_stiffness_zones
    ax = Figure().add_subplot()
    shade_stiffness_zones(ax, [1.19, 1.20], "red", "green")
    x = {t.get_text(): t.get_position()[0] for t in ax.texts}
    assert x["IRREGULAR"] < 0.70 < x["REGULAR"] < ax.get_xlim()[1] and ax.get_xlim()[1] > 1.20


# ── Revisión técnica 2026-12-30 ───────────────────────────────────────
@pytest.mark.parametrize("sotano,elevaciones", [
    ("Sotano 1", None),                                         # reconocido por nombre
    ("Nivel A", {"Piso 2": 6.0, "Piso 1": 3.0, "Nivel A": 0.0}),  # reconocido por elevación
])
def test_sotano_no_define_la_clasificacion_del_sistema(sotano, elevaciones):
    pisos = (("Piso 2", 50.0, 5.0), ("Piso 1", 100.0, 10.0), (sotano, 100.0, 95.0))
    comun = {"OutputCase": "S", "Location": "Bottom"}
    sc = SystemClassification.__new__(SystemClassification)
    sc.sap_model = None
    sc.extractor = FakeExtractor({
        "Story Forces": pd.DataFrame([{"Story": s, **comun, "VX": v} for s, v, _ in pisos]),
        "Pier Forces": pd.DataFrame([{"Story": s, **comun, "Pier": "P", "V2": m, "V3": 0.0} for s, _, m in pisos]),
    })
    r = sc.classify("X", "S", stories_elev=elevaciones)
    assert (r["base_story"], r["classification"], r["r0"]) == ("Piso 1", "Porticos", 8)
    assert r["pct_muros_base"] == pytest.approx(10.0)
    assert list(r["df"]["Story"]) == ["Piso 2", "Piso 1", sotano]  # la tabla conserva el sótano


def test_lote_avisa_sistema_e_irregularidad_no_permitidos(tmp_path, capsys):
    import json
    from generar_espectros_lote import main
    dual = "Concreto Armado: Dual"
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({
        "ubicacion": {"departamento": "UCAYALI", "provincia": "CORONEL PORTILLO", "distrito": "CAMPOVERDE"},
        "suelo": "S2", "categoria": CAT_A,
        "casos": [
            {"nombre": "PORTICOS", "sistema_x": PORTICOS, "sistema_y": dual},
            {"nombre": "IRREGULAR", "sistema_x": dual, "sistema_y": dual, "ia_x": 0.75},
            {"nombre": "EXTREMA-C", "categoria": CAT_C, "sistema_x": dual, "sistema_y": dual, "ip_y": 0.60},
            {"nombre": "VALIDO", "sistema_x": dual, "sistema_y": dual},
        ],
    }), encoding="utf-8")
    main(str(cfg), str(tmp_path / "out"))
    avisos = pd.read_csv(tmp_path / "out" / "resumen_espectros.csv", keep_default_na=False).set_index("nombre")["avisos"]
    assert "Tabla N° 9" in avisos["PORTICOS"] and "Tabla N° 13" not in avisos["PORTICOS"]
    assert "Tabla N° 13" in avisos["IRREGULAR"]
    assert "irregularidades extremas" in avisos["EXTREMA-C"]
    assert avisos["VALIDO"] == ""
    salida = capsys.readouterr().out
    assert "[AVISO] PORTICOS" in salida and "[AVISO] VALIDO" not in salida


def test_tl_por_defecto_sigue_la_tabla_5():
    from config.project_data import ProjectMetadata
    m = ProjectMetadata()
    assert (m.soil_profile, m.tp, m.tl) == ("S2", *TABLA_PERIODOS["S2"])
    m.load_from_dict({"soil_profile": "S3"})  # sesión antigua sin tp ni tl
    assert (m.tp, m.tl) == TABLA_PERIODOS["S3"]
