"""
# system_classification.py
Módulo para clasificación automática del sistema estructural
según la NTE E.030-2026 (Art. 20, Tablas N° 8 y N° 10).

Criterios para Concreto Armado:
  - Pórticos (R0=8):              Columnas absorben >= 80% del cortante basal
  - Muros Estructurales (R0=6):   Muros absorben >= 70% del cortante basal
  - Dual (R0=7):                  Muros absorben entre 20% y 70% del cortante basal
"""
import numpy as np
import pandas as pd
from analysis.plan_irregularities import is_basement_story
from etabs.table_extractor import TableExtractor
from etabs.output_filter import match_case, reduce_steps


class SystemClassification:
    """
    Clasifica el sistema estructural comparando la cortante absorbida
    por muros (Pier Forces) vs la cortante total (Story Forces).
    """

    def __init__(self, sap_model):
        self.sap_model = sap_model
        self.extractor = TableExtractor(sap_model)

    def classify(self, direction="X", combo=None, stories_elev=None):
        """
        Realiza la clasificación del sistema estructural para una dirección.
        
        Args:
            direction: "X" o "Y"
            combo: Nombre del caso/combo sísmico en ETABS (ej: "SXDIN")
            stories_elev: {piso: elevación en m} para reconocer sótanos; sin él, solo por nombre
            
        Returns:
            dict con 'df', 'classification', 'r0', 'pct_muros_base', 'pct_cols_base',
                 'base_story', 'direction', 'type'
            o None si no hay datos.
        """
        print(f"[RUN] Clasificando sistema estructural ({direction}) con {combo}...")

        # ==========================================
        # 1. Obtener cortante TOTAL por piso
        # ==========================================
        df_story = self.extractor.get_table("Story Forces")
        if df_story.empty:
            print("[WARN] Tabla 'Story Forces' vacía.")
            return None

        # Filtrar por caso sísmico (cualquier caso o combinación)
        df_story = match_case(df_story, combo)

        # Location = Bottom (cortante en la base del entrepiso)
        if 'Location' in df_story.columns:
            df_story = df_story[df_story['Location'] == 'Bottom']

        # Columna de cortante según dirección
        col_v_total = f"V{direction}"  # VX o VY
        if col_v_total not in df_story.columns:
            print(f"[WARN] Columna '{col_v_total}' no encontrada en Story Forces.")
            return None

        # Estático, espectral, envolvente o multi-paso -> 1 fila por piso (|V| máximo)
        df_total = reduce_steps(df_story[['Story', col_v_total]], ['Story'], [col_v_total])
        df_total = df_total.dropna().reset_index(drop=True)
        df_total = df_total.rename(columns={col_v_total: 'V_Total'})

        if df_total.empty:
            print("[WARN] Sin datos de cortante total.")
            return None

        # ==========================================
        # 2. Obtener cortante de MUROS (Piers) por piso
        # ==========================================
        df_pier = self.extractor.get_table("Pier Forces")
        if df_pier.empty:
            print("[WARN] Tabla 'Pier Forces' vacía. Se asume sistema de Pórticos.")
            hay_muros = not self.extractor.get_table("Wall Object Connectivity").empty
            nota = (
                "El modelo tiene muros sin resultados por Pier: asigne Pier Labels y vuelva a verificar. "
                "La clasificación como Pórticos no es confiable."
            ) if hay_muros else ""
            # Sin muros → todo es columnas → Pórticos
            df_result = df_total.copy()
            df_result['V_Muros'] = 0.0
            df_result['V_Columnas'] = df_result['V_Total']
            df_result['% Muros'] = 0.0
            df_result['% Columnas'] = 100.0
            return self._build_result(df_result, direction, nota, stories_elev)

        # Filtrar por caso sísmico (cualquier caso o combinación)
        df_pier = match_case(df_pier, combo)

        if 'Location' in df_pier.columns:
            df_pier = df_pier[df_pier['Location'] == 'Bottom']

        # 1 fila por (piso, pier) con el |V| máximo entre pasos
        pier_keys = [c for c in ('Story', 'Pier') if c in df_pier.columns]
        df_pier = reduce_steps(df_pier, pier_keys, [c for c in ('V2', 'V3') if c in df_pier.columns])

        if 'V2' not in df_pier.columns:
            print("[WARN] No se encontró la columna V2 en Pier Forces.")
            return None

        # V2 y V3 son ejes LOCALES: V2 actúa en el plano del muro, sea cual sea su orientación.
        # Con el ángulo θ del eje 2 respecto al X global:
        #   Vx = |V2·cosθ| + |V3·senθ|      Vy = |V2·senθ| + |V3·cosθ|
        # (suma de magnitudes: en casos espectrales los resultados no tienen signo).
        # Sin ángulo se toma |V2|, el cortante en el plano del muro.
        v2 = pd.to_numeric(df_pier['V2'], errors='coerce').abs()
        v3 = (pd.to_numeric(df_pier['V3'], errors='coerce').abs().fillna(0.0)
              if 'V3' in df_pier.columns else 0.0 * v2)
        nota = ""
        angulos = self._pier_axis_angles() if 'Pier' in df_pier.columns else {}
        theta = pd.Series(
            [angulos.get((s, p), np.nan) for s, p in zip(df_pier['Story'], df_pier.get('Pier', df_pier['Story']))],
            index=df_pier.index, dtype=float,
        )
        if theta.isna().any():
            nota = "Orientación de piers no disponible en ETABS: se usó |V2| (cortante en el plano del muro)."
        cos, sen = np.cos(np.radians(theta)).abs(), np.sin(np.radians(theta)).abs()
        proy = v2 * cos + v3 * sen if direction == "X" else v2 * sen + v3 * cos
        df_pier_work = df_pier[['Story']].copy()
        df_pier_work['V_pier'] = proy.where(theta.notna(), v2)

        df_pier_work = df_pier_work.dropna()

        # Sumar cortante de todos los piers por piso
        df_muros = df_pier_work.groupby('Story')['V_pier'].sum().reset_index()
        df_muros = df_muros.rename(columns={'V_pier': 'V_Muros'})

        # ==========================================
        # 3. Combinar y calcular porcentajes
        # ==========================================
        df_result = df_total.merge(df_muros, on='Story', how='left')
        df_result['V_Muros'] = df_result['V_Muros'].fillna(0)
        df_result['V_Columnas'] = (df_result['V_Total'] - df_result['V_Muros']).clip(lower=0)

        # Porcentajes (protegidos contra división por cero)
        v_tot = df_result['V_Total'].to_numpy(dtype=float)
        v_mur = df_result['V_Muros'].to_numpy(dtype=float)
        v_col = df_result['V_Columnas'].to_numpy(dtype=float)
        df_result['% Muros'] = np.round(np.where(v_tot > 0, v_mur / np.where(v_tot > 0, v_tot, 1.0) * 100.0, 0.0), 1)
        df_result['% Columnas'] = np.round(np.where(v_tot > 0, v_col / np.where(v_tot > 0, v_tot, 1.0) * 100.0, 0.0), 1)

        return self._build_result(df_result, direction, nota, stories_elev)

    def _pier_axis_angles(self):
        """
        Ángulo (grados) entre el eje local 2 de cada pier y el X global: {(piso, pier): ángulo}.
        Se lee de 'Pier Section Properties' y, si no está, de PierLabel.GetSectionProperties.
        """
        df = self.extractor.get_table("Pier Section Properties")
        col = next((c for c in df.columns if str(c).replace(" ", "").lower() == "axisangle"), None)
        if col is not None and {'Story', 'Pier'} <= set(df.columns):
            ang = pd.to_numeric(df[col], errors='coerce')
            return {(s, p): a for s, p, a in zip(df['Story'], df['Pier'], ang) if pd.notna(a)}
        angles = {}
        try:
            labels = self.sap_model.PierLabel
            for pier in labels.GetNameList()[1] or ():
                ret = labels.GetSectionProperties(pier)
                for story, ang in zip(ret[1] or (), ret[2] or ()):
                    angles[(story, pier)] = float(ang)
        except Exception as e:
            print(f"[WARN] No se pudo leer la orientación de los piers: {e}")
        return angles

    def _build_result(self, df_result, direction, note="", stories_elev=None):
        """Construye el resultado con clasificación basada en la BASE del edificio."""
        if df_result is None or df_result.empty:
            return None
        
        # Base del edificio: último piso que no sea sótano (ETABS lista de arriba hacia abajo).
        # En el sótano los muros de contención toman casi todo el cortante y ocultan el sistema.
        es_sotano = [is_basement_story(s, stories_elev) for s in df_result['Story']]
        sobre_base = df_result[[not b for b in es_sotano]]
        base_row = (sobre_base if not sobre_base.empty else df_result).iloc[-1]
        pct_muros = base_row['% Muros']
        pct_cols = base_row['% Columnas']

        # Clasificar según E.030
        if pct_muros >= 70:
            classification = "Muros Estructurales"
            r0 = 6
        elif pct_muros >= 20:
            classification = "Dual"
            r0 = 7
        else:
            classification = "Porticos"
            r0 = 8

        print(f"   Base: V_Muros={pct_muros:.1f}%, V_Columnas={pct_cols:.1f}%")
        print(f"   => Sistema: {classification} (R0={r0})")

        # Formatear DataFrame para display
        df_display = pd.DataFrame({
            "Story": df_result['Story'],
            "V Total": df_result['V_Total'].apply(lambda x: f"{x:,.2f}"),
            "V Muros": df_result['V_Muros'].apply(lambda x: f"{x:,.2f}"),
            "V Columnas": df_result['V_Columnas'].apply(lambda x: f"{x:,.2f}"),
            "% Muros": df_result['% Muros'].apply(lambda x: f"{x:.1f}%"),
            "% Columnas": df_result['% Columnas'].apply(lambda x: f"{x:.1f}%"),
            "Sistema": df_result.apply(
                lambda row: self._classify_row(row['% Muros']), axis=1
            )
        })

        return {
            "df": df_display,
            "direction": direction,
            "classification": classification,
            "r0": r0,
            "pct_muros_base": pct_muros,
            "pct_cols_base": pct_cols,
            "base_story": str(base_row['Story']),
            "has_irregularity": False,
            "has_extreme": False,
            "is_classification": True,
            "note": note,
            "type": f"Sistema Estructural {direction}"
        }

    @staticmethod
    def _classify_row(pct_muros):
        """Clasifica un piso individual por el porcentaje de muros."""
        if pct_muros >= 70:
            return "Muros"
        elif pct_muros >= 20:
            return "Dual"
        else:
            return "Porticos"
