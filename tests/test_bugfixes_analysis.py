"""
test_bugfixes_analysis.py
Pruebas unitarias para los fixes en los módulos de análisis, ETABS y conclusiones.
"""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analysis.drift_analysis import DriftAnalysis
from analysis.irregularity_analysis import IrregularityAnalysis
from analysis.modal_analysis import ModalAnalysis
from analysis.system_classification import SystemClassification
from analysis.conclusions_engine import generar_textos_conclusiones
from etabs.table_extractor import TableExtractor


class FakeExtractor:
    def __init__(self, tables):
        self.tables = tables

    def get_table(self, name, columns_to_keep=None):
        return self.tables.get(name, pd.DataFrame()).copy()


class FakeGeometry:
    def __init__(self, elevs=None):
        self._elevs = elevs or {}

    def extract_stories(self):
        return dict(self._elevs)


def _make_irreg(tables, elevs=None):
    ia = IrregularityAnalysis.__new__(IrregularityAnalysis)
    ia.sap_model = None
    ia.extractor = FakeExtractor(tables)
    ia.geometry = FakeGeometry(elevs)
    ia.results = {}
    return ia


def test_drift_inclusive_limit_and_has_irregularity(monkeypatch, tmp_path):
    df = pd.DataFrame([
        {"Story": "Story2", "OutputCase": "DX", "StepType": "Max", "Direction": "X", "Drift": 0.007},
        {"Story": "Story1", "OutputCase": "DX", "StepType": "Max", "Direction": "X", "Drift": 0.005},
    ])
    da = DriftAnalysis.__new__(DriftAnalysis)
    da.extractor, da.limit, da.results = FakeExtractor({"Story Drifts": df}), 0.007, {}
    monkeypatch.setattr("analysis.drift_analysis.get_image_path", lambda fn: str(tmp_path / fn))

    res = da.run("X", "DX", factor=1.0)
    assert res is not None
    # Exact boundary d == limit must be CUMPLE
    assert res["df"].loc[res["df"]["Story"] == "Story2", "Verification"].iloc[0] == "CUMPLE"
    assert res["has_irregularity"] is False
    assert res["drifts_by_story"] == {"Story2": 0.007, "Story1": 0.005}
    assert os.path.exists(res["image_path"])


def test_drift_exceedance_sets_has_irregularity(monkeypatch, tmp_path):
    df = pd.DataFrame([
        {"Story": "Story2", "OutputCase": "DX", "StepType": "Max", "Direction": "X", "Drift": 0.0071},
        {"Story": "Story1", "OutputCase": "DX", "StepType": "Max", "Direction": "X", "Drift": 0.004},
    ])
    da = DriftAnalysis.__new__(DriftAnalysis)
    da.extractor, da.limit, da.results = FakeExtractor({"Story Drifts": df}), 0.007, {}
    monkeypatch.setattr("analysis.drift_analysis.get_image_path", lambda fn: str(tmp_path / fn))

    res = da.run("X", "DX", factor=1.0)
    assert res["has_irregularity"] is True


def test_mass_irregularity_excludes_rooftop_and_basements():
    # Story Forces Bottom: cumulative P downward from top (Azotea -> S1)
    # Individual weights: Azotea=10, Piso3=100, Piso2=100, Piso1=100, Sotano1=500
    df = pd.DataFrame([
        {"Story": "Azotea", "OutputCase": "PESO", "Location": "Bottom", "P": 10},
        {"Story": "Piso3", "OutputCase": "PESO", "Location": "Bottom", "P": 110},
        {"Story": "Piso2", "OutputCase": "PESO", "Location": "Bottom", "P": 210},
        {"Story": "Piso1", "OutputCase": "PESO", "Location": "Bottom", "P": 310},
        {"Story": "Sotano 1", "OutputCase": "PESO", "Location": "Bottom", "P": 810},
    ])
    ia = _make_irreg({"Story Forces": df})
    res = ia.check_mass_irregularity("PESO")
    assert res is not None
    verifs = dict(zip(res["df"]["Story"], res["df"]["Verificación"]))
    assert verifs["Azotea"] == "EXCLUIDO"
    assert verifs["Sotano 1"] == "EXCLUIDO"
    # Without exclusion, Piso3 (100) vs Azotea (10) would falsely fail 10x!
    assert verifs["Piso3"] == "CUMPLE"
    assert verifs["Piso2"] == "CUMPLE"
    assert verifs["Piso1"] == "CUMPLE"
    assert res["has_irregularity"] is False


def test_mass_irregularity_detects_middle_floor_spike():
    # Individual weights: Azotea=50, Piso3=100, Piso2=200, Piso1=100
    df = pd.DataFrame([
        {"Story": "Azotea", "OutputCase": "PESO", "Location": "Bottom", "P": 50},
        {"Story": "Piso3", "OutputCase": "PESO", "Location": "Bottom", "P": 150},
        {"Story": "Piso2", "OutputCase": "PESO", "Location": "Bottom", "P": 350},
        {"Story": "Piso1", "OutputCase": "PESO", "Location": "Bottom", "P": 450},
    ])
    ia = _make_irreg({"Story Forces": df})
    res = ia.check_mass_irregularity("PESO")
    verifs = dict(zip(res["df"]["Story"], res["df"]["Verificación"]))
    assert verifs["Azotea"] == "EXCLUIDO"
    assert verifs["Piso2"] == "NO CUMPLE"
    assert res["has_irregularity"] is True


def test_torsional_preserves_order_and_applies_50pct_drift_filter():
    stories = ["Story10", "Story9", "Story2", "Story1"]
    df = pd.DataFrame([
        {"Story": "Story10", "OutputCase": "SX", "Direction": "X", "Ratio": 1.45},
        {"Story": "Story9", "OutputCase": "SX", "Direction": "X", "Ratio": 1.60},
        {"Story": "Story2", "OutputCase": "SX", "Direction": "X", "Ratio": 1.15},
        {"Story": "Story1", "OutputCase": "SX", "Direction": "X", "Ratio": 1.40},
    ])
    ia = _make_irreg({"Story Max Over Avg Drifts": df})

    # Limit = 0.007 -> 50% = 0.0035
    drifts = {
        "Story10": 0.0020,  # <= 0.0035 -> NO APLICA (<50%)
        "Story9": 0.0050,   # >  0.0035 and ratio 1.60 -> NO CUMPLE (Extrema)
        "Story2": 0.0040,   # >  0.0035 and ratio 1.15 -> CUMPLE
        "Story1": 0.0035,   # == 0.0035 -> NO APLICA (<50%)
    }
    res = ia.check_torsional_irregularity("X", "SX", drifts_by_story=drifts, drift_limit=0.007)
    assert res is not None
    assert res["df"]["Story"].tolist() == stories
    v_tor = dict(zip(res["df"]["Story"], res["df"]["Torsional (>1.3)"]))
    v_ext = dict(zip(res["df"]["Story"], res["df"]["Extrema (>1.5)"]))
    assert v_tor["Story10"] == "NO APLICA (<50%)"
    assert v_tor["Story1"] == "NO APLICA (<50%)"
    assert v_tor["Story2"] == "CUMPLE"
    assert v_tor["Story9"] == "NO CUMPLE"
    assert v_ext["Story9"] == "NO CUMPLE"
    assert res["has_irregularity"] is True
    assert res["has_extreme"] is True
    assert "Deriva / 50% Lím." in res["df"].columns

    # Fallback without drifts: Story10 (1.45) and Story1 (1.40) also flag
    res_fb = ia.check_torsional_irregularity("X", "SX")
    v_tor_fb = dict(zip(res_fb["df"]["Story"], res_fb["df"]["Torsional (>1.3)"]))
    assert v_tor_fb["Story10"] == "NO CUMPLE"
    assert v_tor_fb["Story1"] == "NO CUMPLE"


def test_soft_story_formats_zero_ratio_and_weak_story_informative():
    df_stiff = pd.DataFrame([
        {"Story": "Story2", "OutputCase": "SX", "StiffX": 1000.0},
        {"Story": "Story1", "OutputCase": "SX", "StiffX": 0.0},
    ])
    df_forces = pd.DataFrame([
        {"Story": "Story2", "OutputCase": "SX", "Location": "Bottom", "VX": 50.0},
        {"Story": "Story1", "OutputCase": "SX", "Location": "Bottom", "VX": 100.0},
    ])
    ia = _make_irreg({"Story Stiffness": df_stiff, "Story Forces": df_forces})

    res_soft = ia.check_soft_story("X", "SX")
    assert res_soft["df"].loc[res_soft["df"]["Story"] == "Story1", "Ki/K(i+1)"].iloc[0] == "0.000"

    res_weak = ia.check_weak_story("X", "SX")
    assert res_weak is not None
    assert res_weak.get("is_informative") is True


def test_modal_filters_multiple_cases_and_handles_invalid_rows():
    df_modal = pd.DataFrame([
        {"Case": "Modal", "Mode": "1", "Period": "0.55", "UX": "0.75", "UY": "0.05", "RZ": "0.01", "SumUX": "0.75", "SumUY": "0.05", "SumRZ": "0.01"},
        {"Case": "Modal", "Mode": "2", "Period": "0.48", "UX": "0.05", "UY": "0.80", "RZ": "0.02", "SumUX": "0.80", "SumUY": "0.85", "SumRZ": "0.03"},
        {"Case": "Modal", "Mode": "3", "Period": "", "UX": "", "UY": "", "RZ": "", "SumUX": "", "SumUY": "", "SumRZ": ""},
        {"Case": "Ritz", "Mode": "1", "Period": "9.99", "UX": "0.99", "UY": "0.99", "RZ": "0.0", "SumUX": "0.99", "SumUY": "0.99", "SumRZ": "0.0"},
    ])
    ma = ModalAnalysis.__new__(ModalAnalysis)
    ma.extractor = FakeExtractor({"Modal Participating Mass Ratios": df_modal})
    ma.results = {}

    res = ma.run()
    assert res is not None
    assert len(res["df"]) == 2
    assert res["period_x"] == pytest.approx(0.55)
    assert res["period_y"] == pytest.approx(0.48)


def test_system_classification_handles_zero_total_shear():
    df_story = pd.DataFrame([
        {"Story": "Story2", "OutputCase": "SX", "Location": "Bottom", "VX": 0.0},
        {"Story": "Story1", "OutputCase": "SX", "Location": "Bottom", "VX": 100.0},
    ])
    df_pier = pd.DataFrame([
        {"Story": "Story2", "Pier": "P1", "OutputCase": "SX", "Location": "Bottom", "V2": 0.0, "V3": 0.0},
        {"Story": "Story1", "Pier": "P1", "OutputCase": "SX", "Location": "Bottom", "V2": 50.0, "V3": 5.0},
    ])
    sc = SystemClassification.__new__(SystemClassification)
    sc.extractor = FakeExtractor({"Story Forces": df_story, "Pier Forces": df_pier})

    res = sc.classify("X", "SX")
    assert res is not None
    assert res["is_classification"] is True
    assert res["classification"] == "Dual"
    assert res["r0"] == 7
    assert res["pct_muros_base"] == pytest.approx(50.0)
    assert res["df"].iloc[0]["% Muros"] == "0.0%"


def test_conclusions_include_plan_and_vertical_geom_irregularities():
    irreg = {
        "geometria_vertical": {
            "has_irregularity": True,
            "df": pd.DataFrame([{"Story": "Story3", "Verif.": "NO CUMPLE"}]),
        },
        "esquinas_entrantes": {
            "has_irregularity": True,
            "df": pd.DataFrame([{"Story": "Story1", "Verificación": "NO CUMPLE"}]),
        },
        "discontinuidad_diafragma": {
            "has_irregularity": True,
            "df": pd.DataFrame([{"Story": "Story2", "Verificación": "NO CUMPLE"}]),
        },
        "_plan_per_story": {"Story1": {}},
    }
    out = generar_textos_conclusiones({}, irreg, drift_limit=0.007)
    joined = " ".join(out["irregularidades"])
    assert "Geométrica Vertical" in joined
    assert "Esquinas Entrantes" in joined
    assert "Discontinuidad del Diafragma" in joined
    assert "configuración regular" not in joined


def test_table_extractor_cache_key_uses_model_filename():
    TableExtractor.reset_cache()

    class DummyModel:
        def __init__(self, fname):
            self.fname = fname
            self.selected_cases = 0
            self.LoadCases = type("LC", (), {"GetNameList": lambda _self: (1, ["SX"])})()
            self.RespCombo = type("RC", (), {"GetNameList": lambda _self: (0, ())})()
            self.DatabaseTables = type("DT", (), {
                "SetLoadCasesSelectedForDisplay": lambda _self, names: self._inc(),
                "SetLoadCombinationsSelectedForDisplay": lambda _self, names: None,
            })()

        def _inc(self):
            self.selected_cases += 1

        def GetModelFilename(self):
            return self.fname

    m = DummyModel("ModelA.edb")
    te = TableExtractor(m)
    te.select_all_cases_for_display()
    assert m.selected_cases == 1
    # Same model -> cached
    te.select_all_cases_for_display()
    assert m.selected_cases == 1
    # Renamed/switched model on same COM object id -> re-selects
    m.fname = "ModelB.edb"
    te.select_all_cases_for_display()
    assert m.selected_cases == 2


def test_drift_drops_extra_etabs_v21_slash_column(monkeypatch, tmp_path):
    df = pd.DataFrame([
        {"Story": "Piso 2", "OutputCase": "DERIVA XX", "Direction": "X", "Drift": 0.006, "Drift/": "1/167"},
        {"Story": "Piso 1", "OutputCase": "DERIVA XX", "Direction": "X", "Drift": 0.005, "Drift/": "1/200"},
    ])
    da = DriftAnalysis.__new__(DriftAnalysis)
    da.extractor, da.limit, da.results = FakeExtractor({"Story Drifts": df}), 0.007, {}
    monkeypatch.setattr("analysis.drift_analysis.get_image_path", lambda fn: str(tmp_path / fn))

    res = da.run("X", "DERIVA XX", factor=1.0)
    assert res is not None
    assert "Drift/" not in res["df"].columns
    assert not res["df"].isna().any().any()


def test_soft_story_falls_back_to_static_case_when_spectrum_absent():
    df_stiff = pd.DataFrame([
        {"Story": "Piso 3", "OutputCase": "Estatico Dx-x", "StiffX": 7301.0, "StiffY": 0.0},
        {"Story": "Piso 2", "OutputCase": "Estatico Dx-x", "StiffX": 8664.0, "StiffY": 0.0},
        {"Story": "Piso 1", "OutputCase": "Estatico Dx-x", "StiffX": 10402.0, "StiffY": 0.0},
        {"Story": "Piso 3", "OutputCase": "Estatico Dy-y", "StiffX": 0.0, "StiffY": 9419.0},
        {"Story": "Piso 2", "OutputCase": "Estatico Dy-y", "StiffX": 0.0, "StiffY": 10411.0},
        {"Story": "Piso 1", "OutputCase": "Estatico Dy-y", "StiffX": 0.0, "StiffY": 11365.0},
    ])
    ia = _make_irreg({"Story Stiffness": df_stiff})
    res_x = ia.check_soft_story("X", "SXDIN")
    res_y = ia.check_soft_story("Y", "SYDIN")
    assert res_x is not None and res_x["used_case"] == "Estatico Dx-x"
    assert res_y is not None and res_y["used_case"] == "Estatico Dy-y"
    assert len(res_x["df"]) == 3
    assert len(res_y["df"]) == 3

