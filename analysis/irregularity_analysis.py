"""
# irregularity_analysis.py
Módulo para verificación automática de irregularidades estructurales
desde tablas de ETABS según la NTE E.030-2026.
"""
import pandas as pd
from etabs.table_extractor import TableExtractor
from analysis.geometry_extractor import GeometryExtractor
from analysis.plan_irregularities import is_basement_story, run_plan_irregularities
from etabs.output_filter import match_case, reduce_steps, step_kind


class IrregularityAnalysis:
    """
    Verifica irregularidades estructurales extrayendo datos directamente
    de ETABS. Analiza:
      - Piso Blando / Piso Blando Extremo (Rigidez)
      - Irregularidad de Masa
      - Irregularidad Torsional / Torsional Extrema
    """
    def __init__(self, sap_model):
        self.sap_model = sap_model
        self.extractor = TableExtractor(sap_model)
        self.geometry = GeometryExtractor(sap_model)
        self.results = {}

    # =================================================================
    #  1. IRREGULARIDAD DE RIGIDEZ – PISO BLANDO (Tabla N°11, Ia1)
    # =================================================================
    @staticmethod
    def _static_case_scores(df, col_output, col_stiffness, direction):
        """
        Puntaje de cada caso como alternativa para leer la rigidez en `direction`.
        Usa el cortante aplicado en esa dirección y descarta los casos donde domina la
        perpendicular: ahí V≈0 y Δ≈0, y la rigidez que reporta ETABS es ruido numérico.
        """
        def _sum(col):
            vals = pd.to_numeric(df[col], errors='coerce').abs()
            return vals.groupby(df[col_output]).sum()

        def _shear_col(d):
            return next((c for c in df.columns if str(c).replace(" ", "").lower() == f"shear{d.lower()}"), None)

        c_dir, c_perp = _shear_col(direction), _shear_col("Y" if direction == "X" else "X")
        stiffness = _sum(col_stiffness)
        if c_dir is None:
            return stiffness[stiffness > 0]
        shear = _sum(c_dir)
        if c_perp is not None:
            shear = shear[shear > _sum(c_perp)]
        return shear[(shear > 0) & (stiffness.reindex(shear.index) > 0)]

    def check_soft_story(self, direction="X", combo=None):
        """
        Verifica Piso Blando usando 'Story Stiffness'.
        Filtra por el caso de carga/combo sismico especificado.
        """
        print(f"[RUN] Verificando Piso Blando ({direction}) con {combo}...")
        
        # Intentar múltiples nombres de tabla (varía según versión ETABS)
        table_names = [
            "Story Stiffness",
            "Story Stiffness - Interstory",
        ]
        df = pd.DataFrame()
        used_table = None
        for tname in table_names:
            df = self.extractor.get_table(tname)
            if not df.empty:
                used_table = tname
                break

        if df.empty:
            print(f"[WARN] Ninguna tabla de rigidez encontrada. Se intentó: {table_names}")
            return None

        try:
            print(f"   [DEBUG] Tabla usada: '{used_table}'")
            print(f"   [DEBUG] Columnas encontradas: {list(df.columns)}")
            print(f"   [DEBUG] Filas totales: {len(df)}")

            # Detectar nombres de columna (con o sin espacio)
            col_output = None
            for candidate in ['OutputCase', 'Output Case']:
                if candidate in df.columns:
                    col_output = candidate
                    break

            col_step = None
            for candidate in ['StepType', 'Step Type']:
                if candidate in df.columns:
                    col_step = candidate
                    break

            # Buscar columna de rigidez con flexibilidad ANTES de filtrar por combo
            # (permite fallback inteligente a caso estático si Story Stiffness no incluye el espectro)
            col_stiffness = None
            direct_candidates = [
                f"Stiffness{direction}",
                f"Stiffness {direction}",
                f"Stiffness{direction.lower()}",
                f"Stiff{direction}",
                f"Stiff {direction}",
                f"Stiff {direction} kgf/cm",
                f"Stiff {direction} tonf/cm",
                f"Stiff {direction} kN/mm",
            ]
            for cand in direct_candidates:
                if cand in df.columns:
                    col_stiffness = cand
                    break
            if col_stiffness is None:
                for col in df.columns:
                    if col.lower().startswith(f"stiff {direction.lower()}") or \
                       col.lower().startswith(f"stiff{direction.lower()}"):
                        col_stiffness = col
                        break
            if col_stiffness is None:
                candidates = [c for c in df.columns if 'stiff' in c.lower() and direction.lower() in c.lower()]
                if candidates:
                    col_stiffness = candidates[0]
                    print(f"   [DEBUG] Columna encontrada por búsqueda flexible: {col_stiffness}")

            if col_stiffness is None:
                print(f"   [ERROR] No se encontró columna de rigidez para dirección {direction}")
                print(f"   [DEBUG] Columnas disponibles: {list(df.columns)}")
                return None

            print(f"   [DEBUG] Usando columna de rigidez: '{col_stiffness}'")

            # Buscar columna Story
            col_story = 'Story' if 'Story' in df.columns else None
            if col_story is None:
                story_cols = [c for c in df.columns if 'story' in c.lower() or 'name' in c.lower()]
                if story_cols:
                    col_story = story_cols[0]
            if col_story is None:
                print(f"   [ERROR] No se encontró columna 'Story'")
                return None

            # Filtrar por OutputCase (con fallback automático si ETABS solo reporta casos estáticos)
            used_case = combo
            if combo and col_output:
                available_cases = df[col_output].unique().tolist()
                print(f"   [DEBUG] Casos disponibles en tabla: {available_cases}")
                
                df_filtered = df[df[col_output] == combo]
                if df_filtered.empty:
                    combo_lower = combo.strip().lower()
                    df_filtered = df[df[col_output].astype(str).str.strip().str.lower() == combo_lower]
                
                if df_filtered.empty:
                    sums = self._static_case_scores(df, col_output, col_stiffness, direction)
                    if not sums.empty:
                        fallback_case = str(sums.idxmax())
                        print(
                            f"   [INFO] Story Stiffness no incluye '{combo}'; "
                            f"usando caso estático '{fallback_case}'."
                        )
                        df_filtered = df[df[col_output] == fallback_case]
                        used_case = fallback_case
                    else:
                        print(f"   [WARN] Sin datos después de filtrar por OutputCase='{combo}'")
                        print(f"   [HINT] Casos disponibles: {available_cases}")
                        return None
                df = df_filtered
                print(f"   [DEBUG] Filas después de filtrar OutputCase: {len(df)}")

            # StepType: cualquier tipo de caso/combinación (estático, espectral,
            # envolvente, multi-paso) se reduce más abajo a 1 fila por piso.
            print(f"   [INFO] Tipo de resultado: {step_kind(df)}")

            if df.empty:
                print(f"   [WARN] DataFrame vacío después de todos los filtros.")
                return None

            df_work = df[[col_story, col_stiffness]].copy()
            df_work.columns = ['Story', 'K']  # Normalizar nombres
            df_work = reduce_steps(df_work, ['Story'], ['K'])
            df_work = df_work.dropna().reset_index(drop=True)

            if df_work.empty:
                print(f"   [WARN] Sin datos numéricos de rigidez después de limpieza.")
                return None

            print(f"   [DEBUG] Datos de rigidez ({len(df_work)} pisos): {df_work[['Story','K']].to_string(index=False)}")

            results = []
            n = len(df_work)

            for i in range(n):
                story = df_work.loc[i, 'Story']
                ki = df_work.loc[i, 'K']
                
                ratio_adj = None
                ratio_avg = None
                verif_blando = "CUMPLE"
                verif_extremo = "CUMPLE"

                if i > 0:
                    k_sup = df_work.loc[i-1, 'K']
                    if k_sup > 0:
                        ratio_adj = ki / k_sup
                        if ratio_adj < 0.70: verif_blando = "NO CUMPLE"
                        if ratio_adj < 0.60: verif_extremo = "NO CUMPLE"

                if i >= 3:
                    k_avg = df_work.loc[i-3:i-1, 'K'].mean()
                    if k_avg > 0:
                        ratio_avg = ki / k_avg
                        if ratio_avg < 0.80: verif_blando = "NO CUMPLE"
                        if ratio_avg < 0.70: verif_extremo = "NO CUMPLE"

                results.append({
                    "Story": story,
                    f"K_{direction}": f"{ki:.0f}",
                    "Ki/K(i+1)": f"{ratio_adj:.3f}" if ratio_adj is not None else "-",
                    "Ki/Prom3": f"{ratio_avg:.3f}" if ratio_avg is not None else "-",
                    "Blando": verif_blando,
                    "Extremo": verif_extremo,
                })

            df_result = pd.DataFrame(results)
            has_soft = "NO CUMPLE" in df_result["Blando"].values
            has_extreme = "NO CUMPLE" in df_result["Extremo"].values

            print(f"   [OK] Rigidez {direction}: {len(results)} pisos analizados. "
                  f"Blando={'SI' if has_soft else 'NO'}, Extremo={'SI' if has_extreme else 'NO'}")

            return {
                "df": df_result, "direction": direction,
                "has_irregularity": has_soft, "has_extreme": has_extreme,
                "used_case": used_case,
                "type": "Rigidez (Piso Blando)"
            }

        except Exception as e:
            print(f"❌ Error Soft Story {direction}: {e}")
            import traceback
            traceback.print_exc()
            return None

    # =================================================================
    #  2. IRREGULARIDAD DE RESISTENCIA – PISO DÉBIL (Tabla N°11, Ia2)
    # =================================================================
    def check_weak_story(self, direction="X", combo=None):
        """
        Verifica Piso Débil usando 'Story Forces' (Cortante V).
        Se compara V_actuante del entrepiso i vs i+1.
        Nota: La norma pide comparar Resistencia (Capacidad), pero
        se usa V como proxy común en revisiones rápidas.
        """
        print(f"[RUN] Verificando Piso Débil ({direction}) con {combo}...")
        
        df = self.extractor.get_table("Story Forces")
        if df.empty: return None

        try:
            # Filtros (cualquier caso o combinación)
            df = match_case(df, combo)
            if 'Location' in df.columns: # Usar Bottom para la cortante del entrepiso
                df = df[df['Location'] == 'Bottom']

            col_v = f"V{direction}" # VX o VY
            if col_v not in df.columns: return None

            df_work = reduce_steps(df[['Story', col_v]], ['Story'], [col_v])
            df_work = df_work.dropna().reset_index(drop=True)

            results = []
            n = len(df_work)
            
            # Orden descendente (Top -> Bottom)
            for i in range(n):
                story = df_work.loc[i, 'Story']
                vi = df_work.loc[i, col_v]
                
                ratio = None
                verif_debil = "CUMPLE"
                verif_extremo = "CUMPLE"

                # Comparar con piso superior (i-1)
                # Si Vi < 0.80 * V(i+1) -> Piso Debil (Resistencia menor a la del superior)
                # ESPERA: La irregularidad es "Resistencia < 80% del piso superior".
                # Si usamos V actuante, es al revés? No, esto es solo proxy.
                # Asumiremos la verificacion de continuidad de cortante. 
                
                if i > 0:
                    v_sup = df_work.loc[i-1, col_v]
                    if v_sup > 0:
                        ratio = vi / v_sup
                        # Lógica inversa si fuera capacidad.
                        # Pero si esto es demanda... mejor solo reportar el ratio
                        # y dejar indicador manual o NO CUMPLE si hay salto brusco?
                        # E.030: "Resistencia... menor que 80% de la del entrepiso superior"
                        # Vamos a asumir que si V_actuante cae drásticamente podría indicar problema,
                        # pero rigurosamente NO se puede chequear sin capacidad.
                        # Lo dejaremos informativo o con criterio simple de continuidad.
                        pass

                # Como no tenemos Capacidad, mostraremos la Tabla de Cortantes
                # para que el ingeniero juzgue. No marcaremos NO CUMPLE automático
                # salvo que el usuario lo pida explícitamente. 
                # OJO: El usuario pidió usar Tabla Story Force.
                
                results.append({
                    "Story": story,
                    f"V_{direction}": f"{vi:.2f}",
                    "V(i)/V(i+1)": f"{ratio:.3f}" if ratio is not None else "-"
                })

            df_result = pd.DataFrame(results)
            # No podemos determinar CUMPLE/NO CUMPLE sin datos de capacidad.
            # Retornamos False en irregularidad para no alarmar falsamente.
            return {
                "df": df_result, "direction": direction,
                "has_irregularity": False, "has_extreme": False,
                "is_informative": True,
                "type": "Resistencia (Piso Débil - Informativo)"
            }

        except Exception as e:
            print(f"[ERROR] Error Weak Story {direction}: {e}")
            return None


    # =================================================================
    #  3. IRREGULARIDAD DE MASA (Tabla N°11, Ia3)
    # =================================================================
    def check_mass_irregularity(self, combo_peso=None):
        """
        Verifica Masa usando 'Story Forces' (Load P @ Bottom) con combo de PESO.
        """
        print(f"[RUN] Verificando Masa con {combo_peso}...")
        
        df = self.extractor.get_table("Story Forces")
        if df.empty: return None

        try:
            # Detectar nombres de columna (con o sin espacio)
            col_output = 'OutputCase' if 'OutputCase' in df.columns else 'Output Case'

            df = match_case(df, combo_peso)
            if 'Location' in df.columns:
                df = df[df['Location'] == 'Bottom']

            # Usar P (Axial) como Peso aprox del piso
            col_p = 'P'
            if col_p not in df.columns: return None

            # Caso de cargas o combinación (lineal, envolvente, multi-paso): 1 fila por piso
            df_work = reduce_steps(df[['Story', col_p]], ['Story'], [col_p])
            df_work = df_work.dropna().reset_index(drop=True)

            results = []
            n = len(df_work)

            for i in range(n):
                story = df_work.loc[i, 'Story']
                pi = df_work.loc[i, col_p] # Peso del piso i (acumulado o individual?)
                # Story Forces Bottom da la carga acumulada hacia abajo? NO.
                # Da la fuerza en los elementos verticales de ese piso.
                # Es decir, es la carga acumulada de ese piso hacia arriba. 
                # P_i_acum = P_piso_i + P_(i+1)_acum
                # Peso_piso_i = P_i_acum - P_(i+1)_acum
                
                peso_piso = pi
                if i > 0:
                    p_sup = df_work.loc[i-1, col_p]
                    peso_piso = pi - p_sup # Restar el acumulado de arriba
                    # A veces salen negativos si hay errores, usar abs
                    peso_piso = abs(peso_piso)

                results.append({"Story": story, "Peso": peso_piso, "P_acum": pi})
            
            # Segunda pasada para comparar masas de pisos
            # Según NTE E.030 Tabla N°11: no aplica en azoteas ni en sótanos.
            df_res = pd.DataFrame(results)
            final_res = []
            n_res = len(df_res)

            stories_elev = {}
            try:
                if getattr(self, "geometry", None) is not None:
                    stories_elev = self.geometry.extract_stories() or {}
            except Exception:
                stories_elev = {}

            excluded = [
                (i == 0) or is_basement_story(df_res.loc[i, "Story"], stories_elev)
                for i in range(n_res)
            ]

            for i in range(n_res):
                mi = df_res.loc[i, "Peso"]
                ratio_sup = None
                ratio_inf = None

                if excluded[i]:
                    verif = "EXCLUIDO"
                else:
                    verif = "CUMPLE"
                    if i > 0 and not excluded[i - 1]:
                        m_sup = df_res.loc[i - 1, "Peso"]
                        if m_sup > 0:
                            ratio_sup = mi / m_sup
                            if ratio_sup > 1.50:
                                verif = "NO CUMPLE"

                    if i < n_res - 1 and not excluded[i + 1]:
                        m_inf = df_res.loc[i + 1, "Peso"]
                        if m_inf > 0:
                            ratio_inf = mi / m_inf
                            if ratio_inf > 1.50:
                                verif = "NO CUMPLE"

                final_res.append({
                    "Story": df_res.loc[i, "Story"],
                    "Peso (ton)": f"{mi:.2f}",
                    "Mi/M(i+1)": f"{ratio_sup:.3f}" if ratio_sup is not None else "-",
                    "Mi/M(i-1)": f"{ratio_inf:.3f}" if ratio_inf is not None else "-",
                    "Verificación": verif
                })

            df_final = pd.DataFrame(final_res)
            if df_final.empty:
                print(f"[WARN] '{combo_peso}' no tiene resultados en Story Forces.")
                return None
            has_irreg = "NO CUMPLE" in df_final["Verificación"].values

            return {
                "df": df_final, "has_irregularity": has_irreg, "type": "Masa (Peso)"
            }

        except Exception as e:
            print(f"[ERROR] Error Masa: {e}")
            return None


    # =================================================================
    #  4. IRREGULARIDAD TORSIONAL (Tabla N°12, Ip1)
    # =================================================================
    def check_torsional_irregularity(self, direction="X", combo=None,
                                     drifts_by_story=None, drift_limit=None):
        """
        Verifica Torsión usando 'Story Max Over Avg Drifts'.
        Columnas ETABS: Story, OutputCase, CaseType, StepType, StepNumber,
                        Direction, Max Drift, Avg Drift, Ratio

        Si se proveen `drifts_by_story` y `drift_limit`, aplica la condición
        normativa E.030 Tabla N°12: solo aplica cuando la deriva máxima del
        entrepiso excede el 50% de la deriva permisible (Δ > 0.50 · Δ_perm).
        """
        print(f"[RUN] Verificando Torsion ({direction}) con {combo}...")
        
        # Intentar ambos nombres de tabla (varía según versión ETABS)
        df = self.extractor.get_table("Story Max Over Avg Drifts")
        if df.empty:
            df = self.extractor.get_table("Diaphragm Max Over Avg Drifts")
        if df.empty:
            print(f"[WARN] No se encontro tabla de torsion para {direction}")
            return None

        try:
            print(f"   Columnas encontradas: {list(df.columns)}")
            print(f"   Filas antes de filtrar: {len(df)}")

            # Detectar nombres de columna (con o sin espacio)
            col_output = 'OutputCase' if 'OutputCase' in df.columns else 'Output Case'
            col_step = 'StepType' if 'StepType' in df.columns else 'Step Type'
            col_dir = 'Direction' if 'Direction' in df.columns else 'Item'

            # Filtrar por combo/caso de carga (cualquier tipo)
            if combo:
                df = match_case(df, combo)
                print(f"   Filas despues de filtrar por {combo}: {len(df)} ({step_kind(df)})")

            # Filtrar por dirección (X o Y)
            if col_dir in df.columns:
                df = df[df[col_dir] == direction]
                print(f"   Filas despues de filtrar Direction={direction}: {len(df)}")

            if df.empty:
                print(f"[WARN] No hay datos de torsion para {direction} con {combo}")
                return None

            # Verificar columna Ratio
            if 'Ratio' not in df.columns:
                print(f"[WARN] Columna 'Ratio' no encontrada. Columnas: {list(df.columns)}")
                return None
            
            df_work = df[['Story', 'Ratio']].copy()
            df_work['Ratio'] = pd.to_numeric(df_work['Ratio'], errors='coerce')
            df_work = df_work.dropna().reset_index(drop=True)

            if df_work.empty:
                print(f"[WARN] Sin datos numericos de Ratio para torsion {direction}")
                return None

            # Tomar el máximo ratio por piso preservando orden original de ETABS
            grouped = df_work.groupby('Story', sort=False)['Ratio'].max()

            use_drift_filter = (drifts_by_story is not None and drift_limit is not None)
            half_limit = 0.50 * float(drift_limit) if use_drift_filter else None
            if not use_drift_filter:
                print(f"   [INFO] Torsión {direction}: evaluando solo por ratio (sin derivas).")
            
            results = []
            for story, max_ratio in grouped.items():
                story_str = str(story)
                story_drift = drifts_by_story.get(story_str) if use_drift_filter else None

                if use_drift_filter and story_drift is not None and story_drift <= half_limit:
                    verif_tor = "NO APLICA (<50%)"
                    verif_ext = "NO APLICA (<50%)"
                else:
                    verif_tor = "NO CUMPLE" if max_ratio > 1.3 else "CUMPLE"
                    verif_ext = "NO CUMPLE" if max_ratio > 1.5 else "CUMPLE"

                row = {
                    "Story": story_str,
                    "Ratio Max/Avg": f"{max_ratio:.3f}",
                    "Torsional (>1.3)": verif_tor,
                    "Extrema (>1.5)": verif_ext,
                }
                if use_drift_filter:
                    row["Deriva / 50% Lím."] = (
                        f"{story_drift:.5f} / {half_limit:.5f}"
                        if story_drift is not None else "-"
                    )
                results.append(row)

            df_result = pd.DataFrame(results)
            has_tor = "NO CUMPLE" in df_result["Torsional (>1.3)"].values
            has_ext = "NO CUMPLE" in df_result["Extrema (>1.5)"].values

            return {
                "df": df_result, "direction": direction,
                "has_irregularity": has_tor, "has_extreme": has_ext,
                "type": "Torsion"
            }

        except Exception as e:
            print(f"[ERROR] Error Torsion {direction}: {e}")
            import traceback
            traceback.print_exc()
            return None


    # =================================================================
    #  5. IRREGULARIDADES GEOMÉTRICAS EN PLANTA
    #     - Esquinas Entrantes (Tabla N°12, Ip3)
    #     - Discontinuidad del Diafragma (Tabla N°12, Ip4)
    # =================================================================
    def check_plan_irregularities(self):
        """
        Verifica irregularidades geométricas en planta usando la
        geometría del modelo ETABS.
        Retorna dict con claves 'esquinas_entrantes' y 'discontinuidad_diafragma'.
        """
        print("[RUN] Verificando irregularidades geométricas en planta...")
        try:
            result = run_plan_irregularities(self.geometry)
            return result
        except Exception as e:
            print(f"[ERROR] Error en verificación de planta: {e}")
            import traceback
            traceback.print_exc()
            return None

    # =================================================================
    #  EJECUTAR TODAS
    # =================================================================
    def run_all(self, combos_dict, drift_results=None, drift_limit=None):
        """
        combos_dict espera:
        {
           'peso': 'NombreComboPeso',
           'sismo_x': 'NombreComboSismoX',
           'sismo_y': 'NombreComboSismoY'
        }
        drift_results (opcional): dict {'X': res_x, 'Y': res_y} de DriftAnalysis.run()
        drift_limit (opcional): float límite normativo de deriva para condición 50% en Torsión
        """
        results = {}
        c_peso = combos_dict.get('peso')
        c_sx = combos_dict.get('sismo_x')
        c_sy = combos_dict.get('sismo_y')

        # Helper para agregar solo resultados validos
        def _add(key, result):
            if result is not None:
                results[key] = result
            else:
                print(f"[WARN] Verificación '{key}' no retornó datos (tabla vacía o columnas faltantes).")
        
        # Rigidez
        if c_sx: _add("rigidez_X", self.check_soft_story("X", c_sx))
        if c_sy: _add("rigidez_Y", self.check_soft_story("Y", c_sy))

        # Masa
        if c_peso: _add("masa", self.check_mass_irregularity(c_peso))

        # Torsión (con filtro de deriva > 50% límite cuando hay derivas disponibles)
        drifts_x = (drift_results or {}).get("X", {}).get("drifts_by_story") if drift_results else None
        drifts_y = (drift_results or {}).get("Y", {}).get("drifts_by_story") if drift_results else None
        if c_sx:
            _add("torsion_X", self.check_torsional_irregularity(
                "X", c_sx, drifts_by_story=drifts_x, drift_limit=drift_limit
            ))
        if c_sy:
            _add("torsion_Y", self.check_torsional_irregularity(
                "Y", c_sy, drifts_by_story=drifts_y, drift_limit=drift_limit
            ))
        
        # Piso Débil
        if c_sx: _add("debil_X", self.check_weak_story("X", c_sx))
        if c_sy: _add("debil_Y", self.check_weak_story("Y", c_sy))

        # Irregularidades Geométricas en Planta
        plan_result = self.check_plan_irregularities()
        if plan_result:
            if "esquinas_entrantes" in plan_result:
                _add("esquinas_entrantes", plan_result["esquinas_entrantes"])
            if "discontinuidad_diafragma" in plan_result:
                _add("discontinuidad_diafragma", plan_result["discontinuidad_diafragma"])
            if "geometria_vertical" in plan_result:
                _add("geometria_vertical", plan_result["geometria_vertical"])
            # Guardar resultados completos por piso para renderizado
            results["_plan_per_story"] = plan_result.get("per_story", {})

        return results
