"""
test_output_filter.py
Verifica que los resultados de ETABS se lean con CUALQUIER tipo de caso o combinación:
estático (StepType vacío), espectral (Max), envolvente (Max/Min) y multi-paso.
"""
import os
import sys

import pandas as pd

sys.path.append(os.path.join(os.path.dirname(__file__), '..'))
from etabs.output_filter import match_case, reduce_steps, step_kind
from analysis.drift_analysis import DriftAnalysis


def _drifts(case, steps, values):
    rows = []
    for story in ("Story3", "Story2", "Story1"):
        for st, v in zip(steps, values[story]):
            rows.append({"Story": story, "OutputCase": case, "CaseType": "X", "StepType": st,
                         "Direction": "X", "Drift": v, "Label": "1", "X": 0, "Y": 0, "Z": 0})
    return pd.DataFrame(rows)


def test_static_case_without_steptype():
    df = _drifts("SX", [""], {"Story3": [0.001], "Story2": [0.002], "Story1": [0.0015]})
    assert step_kind(df) == "estático / combinación lineal"
    out = reduce_steps(match_case(df, "SX"), ["Story"], ["Drift"])
    assert out["Story"].tolist() == ["Story3", "Story2", "Story1"]
    assert out["Drift"].tolist() == [0.001, 0.002, 0.0015]


def test_envelope_takes_max_abs():
    df = _drifts("ENVOLVENTE", ["Max", "Min"],
                 {"Story3": [0.001, -0.003], "Story2": [0.002, -0.001], "Story1": [0.0005, -0.0004]})
    assert step_kind(df) == "envolvente (Max/Min)"
    out = reduce_steps(df, ["Story"], ["Drift"])
    assert out["Drift"].tolist() == [0.003, 0.002, 0.0005]


def test_multistep_and_case_insensitive():
    df = _drifts("TH-X", ["1", "2", "3"],
                 {"Story3": [0.001, 0.004, 0.002], "Story2": [0.0, 0.001, 0.003], "Story1": [0.001, 0.0, 0.0]})
    sub = match_case(df, " th-x ")
    assert len(sub) == 9
    out = reduce_steps(sub, ["Story"], ["Drift"])
    assert out["Drift"].tolist() == [0.004, 0.003, 0.001]


def test_drift_analysis_any_case_with_factor(monkeypatch, tmp_path):
    df = _drifts("SDX", ["Max"], {"Story3": [0.001], "Story2": [0.0012], "Story1": [0.0008]})

    class FakeExtractor:
        def get_table(self, name):
            return df

    da = DriftAnalysis.__new__(DriftAnalysis)
    da.extractor, da.limit, da.results = FakeExtractor(), 0.007, {}
    monkeypatch.setattr(da, "_generate_plot", lambda d, direction: str(tmp_path / "d.png"))
    res = da.run("X", "SDX", factor=0.75 * 8)
    assert res is not None
    assert abs(res["max_drift"] - 0.0012 * 6.0) < 1e-12
    assert res["df"]["Verification"].iloc[1] == "NO CUMPLE"   # 0.0072 > 0.007
    assert res["factor"] == 6.0


def test_missing_case_returns_none(monkeypatch, tmp_path):
    df = _drifts("SDX", ["Max"], {"Story3": [0.001], "Story2": [0.001], "Story1": [0.001]})

    class FakeExtractor:
        def get_table(self, name):
            return df

    da = DriftAnalysis.__new__(DriftAnalysis)
    da.extractor, da.limit, da.results = FakeExtractor(), 0.007, {}
    assert da.run("X", "NO_EXISTE") is None
