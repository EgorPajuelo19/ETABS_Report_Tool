"""
# drift_analysis.py
Control de derivas para CUALQUIER caso o combinación de ETABS.

- Acepta casos estáticos, espectrales, combinaciones lineales, envolventes o multi-paso
  (antes solo funcionaba con un caso con StepType = "Max", p. ej. la combinación
  "DERIVA XX" de la plantilla).
- `factor` multiplica la deriva de ETABS antes de compararla con el límite:
    1.0           -> el caso ya está amplificado (combinación tipo "DERIVA XX" = 0.75R·SX)
    0.75·R / 0.85·R -> el caso es el sismo elástico reducido (SDX, SX, combinaciones sin amplificar)
"""
import os
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from etabs.table_extractor import TableExtractor
from etabs.output_filter import match_case, reduce_steps, step_kind, available_cases
from utils.paths import get_image_path


class DriftAnalysis:
    def __init__(self, sap_model, drift_limit):
        self.extractor = TableExtractor(sap_model)
        self.limit = drift_limit
        self.results = {}

    def run(self, direction, output_case=None, factor=1.0, note=""):
        print(f"⚡ Ejecutando Análisis de Derivas Dirección {direction}...")

        if output_case is None:
            output_case = f"DERIVA {direction}{direction}" # Convención legacy
        df = self.extractor.get_table("Story Drifts")

        if df.empty:
            return None

        try:
            df1 = match_case(df, output_case)
            if df1.empty:
                print(f"❌ '{output_case}' no tiene derivas. Casos disponibles: {available_cases(df)}")
                return None
            print(f"   Caso '{output_case}': {step_kind(df1)} | factor de deriva = {factor:.3f}")

            if 'Direction' in df1.columns:
                df1 = df1[df1['Direction'] == direction]
            if df1.empty:
                print(f"❌ '{output_case}' no tiene derivas en dirección {direction}")
                return None

            # Estático / espectral / envolvente / multi-paso -> 1 fila por piso (|deriva| máxima)
            df1 = reduce_steps(df1, ['Story'], ['Drift'])
            df1 = df1.reset_index(drop=True)

            # Limpieza de columnas (incluye 'Drift/' extra de ETABS v21+ que genera NaN en BASE)
            keep_cols = [c for c in ['Story', 'OutputCase', 'Direction', 'Drift'] if c in df1.columns]
            df1 = df1[keep_cols].copy()

            # Deriva de diseño = deriva ETABS x factor
            df1.insert(df1.columns.get_loc("Drift"), "Deriva ETABS", df1["Drift"].astype(float))
            df1.insert(df1.columns.get_loc("Drift"), "Factor", factor)
            df1["Drift"] = df1["Deriva ETABS"] * factor

            # Agregar fila BASE (Tu lógica original)
            dfaux = pd.DataFrame({
                "Story": ["BASE"],
                "OutputCase": [output_case],
                "Direction": [direction],
                "Deriva ETABS": [0.0],
                "Factor": [factor],
                "Drift": [0.0]
            })
            df1 = pd.concat([df1, dfaux], ignore_index=True)

            # Tipos de datos y verificaciones
            df1["Drift"] = df1["Drift"].astype(float)
            df1["Limit"] = self.limit
            df1["Verification"] = df1["Drift"].apply(
                lambda d: "CUMPLE" if d <= self.limit else "NO CUMPLE"
            )

            has_exceedance = bool((df1["Verification"] == "NO CUMPLE").any())
            drifts_by_story = {
                str(r["Story"]): float(r["Drift"])
                for _, r in df1.iterrows()
                if str(r["Story"]).strip().upper() != "BASE"
            }

            # Generar gráfico
            image_path = self._generate_plot(df1, direction)

            return {
                "df": df1,
                "max_drift": df1["Drift"].max(),
                "image_path": image_path,
                "direction": direction,
                "limit": self.limit,
                "factor": factor,
                "factor_note": note,
                "max_drift_etabs": float(df1["Deriva ETABS"].max()),
                "case": output_case,
                "has_irregularity": has_exceedance,
                "drifts_by_story": drifts_by_story,
            }

        except Exception as e:
            print(f"❌ Error procesando derivas {direction}: {e}")
            return None

    def _generate_plot(self, df, direction):
        filename = f"Drift_{direction}.png"
        path = get_image_path(filename)
        os.makedirs(os.path.dirname(path), exist_ok=True)

        max_drift = float(df["Drift"].max())

        # Orden de abajo hacia arriba: BASE abajo, último piso arriba
        df_plot = df.iloc[::-1].reset_index(drop=True)
        stories = df_plot["Story"].astype(str).tolist()
        y_pos = list(range(len(stories)))

        fig = Figure(figsize=(5, 8))
        FigureCanvasAgg(fig)
        ax = fig.add_subplot(111)
        ax.set_title(f"Maximum Story Drifts – Direction {direction}", fontsize=12, fontweight="bold")

        ax.plot(df_plot["Drift"].astype(float).tolist(), y_pos, "bo-", label=f"Max Drift = {max_drift:.5f}")
        ax.plot(df_plot["Limit"].astype(float).tolist(), y_pos, "r--", label="Límite")

        ax.set_yticks(y_pos)
        ax.set_yticklabels(stories)
        ax.grid(linewidth=0.35)
        ax.set_xlabel("Drift")
        ax.legend(loc='lower right', shadow=True)

        fig.savefig(path, dpi=150, bbox_inches='tight')
        fig.clf()

        return path
