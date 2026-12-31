"""
# modal_analysis.py
"""
import pandas as pd
from etabs.table_extractor import TableExtractor

class ModalAnalysis:
    def __init__(self, sap_model):
        self.extractor = TableExtractor(sap_model)
        self.results = {}

    def run(self):
        print("⚡ Ejecutando Análisis Modal...")
        df = self.extractor.get_table("Modal Participating Mass Ratios")

        if df.empty:
            return None

        # Si existen múltiples casos modales, filtrar a "Modal" o al primero disponible
        case_col = None
        for cand in ("Case", "OutputCase", "Output Case"):
            if cand in df.columns:
                case_col = cand
                break

        if case_col is not None:
            unique_cases = df[case_col].dropna().astype(str).unique().tolist()
            if len(unique_cases) > 1:
                chosen = None
                for c in unique_cases:
                    if c.strip().lower() == "modal":
                        chosen = c
                        break
                if chosen is None:
                    chosen = unique_cases[0]
                print(f"   [INFO] Modal: múltiples casos {unique_cases}; usando '{chosen}'.")
                df = df[df[case_col].astype(str) == chosen].copy()

        # Limpieza específica (según tu script original)
        cols_needed = [
            "Mode", "Period", "UX", "UY", "RZ",
            "SumUX", "SumUY", "SumRZ"
        ]
        
        # Aseguramos que existan las columnas antes de filtrar
        existing_cols = [c for c in cols_needed if c in df.columns]
        if not all(req in existing_cols for req in ("Period", "UX", "UY")):
            print(f"[WARN] Modal: columnas requeridas faltantes. Disponibles: {list(df.columns)}")
            return None

        df = df[existing_cols].copy()
        for col in existing_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        req_cols = [c for c in ("Mode", "Period", "UX", "UY") if c in df.columns]
        df = df.dropna(subset=req_cols).reset_index(drop=True)
        if df.empty:
            print("[WARN] Modal: no quedaron filas numéricas válidas.")
            return None

        # Cálculos de máximos (Tu lógica original)
        idx_x = df["UX"].idxmax()
        idx_y = df["UY"].idxmax()

        self.results = {
            "df": df,
            "max_ux": float(df.loc[idx_x, "UX"]),
            "period_x": float(df.loc[idx_x, "Period"]),
            "max_uy": float(df.loc[idx_y, "UY"]),
            "period_y": float(df.loc[idx_y, "Period"])
        }
        
        return self.results