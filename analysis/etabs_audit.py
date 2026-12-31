"""
# etabs_audit.py
Servicio que lee de ETABS lo necesario para las reglas de `normative_checks`.
Mantiene la interfaz libre de llamadas directas a tablas de la API.
"""
from typing import List, Optional

import pandas as pd

from analysis.normative_checks import auditar_caso_espectral, verificar_cortante_minimo
from analysis.plan_irregularities import is_basement_story
from etabs.output_filter import match_case, reduce_steps
from etabs.table_extractor import TableExtractor

_FUNCTION_TABLES = (
    "Functions - Response Spectrum - From File",
    "Functions - Response Spectrum - User Defined",
)


class EtabsAudit:
    """Auditoría del modelo frente a la E.030 (lectura con unidades tonf-m activas)."""

    def __init__(self, sap_model):
        self.extractor = TableExtractor(sap_model)

    def audit_spectral_cases(self, cases: dict, sa_esperada: dict) -> List[str]:
        """`cases` y `sa_esperada`: {'X': ..., 'Y': ...}."""
        df = self.extractor.get_table("Load Case Definitions - Response Spectrum")
        if df.empty:
            return []
        funciones = [self.extractor.get_table(t) for t in _FUNCTION_TABLES]
        msgs: List[str] = []
        for d in ("X", "Y"):
            if cases.get(d):
                msgs.extend(auditar_caso_espectral(df, cases[d], d, sa_esperada.get(d), funciones))
        return msgs

    def _base_value(self, case: str, column: str, stories_elev: dict) -> Optional[float]:
        df = self.extractor.get_table("Story Forces")
        if df.empty or column not in df.columns:
            return None
        df = match_case(df, case)
        if "Location" in df.columns:
            df = df[df["Location"] == "Bottom"]
        df = df[[not is_basement_story(s, stories_elev) for s in df["Story"]]]
        vals = reduce_steps(df[["Story", column]], ["Story"], [column])
        return float(vals[column].iloc[-1]) if not vals.empty and pd.notna(vals[column].iloc[-1]) else None

    def check_base_shear(self, direction: str, case_sismo: str, case_peso: str, period: float,
                         site: tuple, r: float, irregular: bool, stories_elev: dict) -> Optional[dict]:
        """Art. 44. `site` = (Z, U, S, Tp, Tl). None si faltan datos."""
        v = self._base_value(case_sismo, f"V{direction}", stories_elev)
        p = self._base_value(case_peso, "P", stories_elev)
        if not v or not p or not period:
            return None
        z, u, s, tp, tl = site
        return verificar_cortante_minimo(z, u, s, tp, tl, r, period, p, v, irregular)
