"""
# conclusions_engine.py
Motor de Conclusiones Estructurales Automáticas.
Analiza DataFrames de Derivas e Irregularidades y genera
párrafos de texto listos para inyectar en el reporte Word.
"""


def generar_textos_conclusiones(
    drift_results,
    irreg_results,
    drift_limit=0.007,
    modal_results=None,
    system_results=None,
    sections=None,
):
    """
    Genera textos de conclusiones estructurales basándose en los resultados
    de las verificaciones de derivas, irregularidades, modal y sistema.
    """
    inc_drifts = getattr(sections, "drifts", True) if sections is not None else True
    inc_irreg = getattr(sections, "irregularities", True) if sections is not None else True
    inc_modal = getattr(sections, "modal", True) if sections is not None else True
    inc_sys = getattr(sections, "system", True) if sections is not None else True

    parrafos_derivas = _analizar_derivas(drift_results, drift_limit) if inc_drifts else []
    parrafos_irreg = _analizar_irregularidades(irreg_results) if inc_irreg else []
    parrafos_recom = _generar_recomendaciones(drift_results, irreg_results, drift_limit)

    if inc_modal and modal_results and modal_results.get("df") is not None:
        df_m = modal_results["df"]
        if "SumUX" in df_m.columns and "SumUY" in df_m.columns and not df_m.empty:
            sux = float(df_m["SumUX"].max()) * 100.0
            suy = float(df_m["SumUY"].max()) * 100.0
            tx = float(modal_results.get("period_x", 0.0))
            ty = float(modal_results.get("period_y", 0.0))
            if sux >= 90.0 and suy >= 90.0:
                parrafos_recom.insert(
                    0,
                    f"Análisis modal conforme (NTE E.030 Art. 40.2): periodos fundamentales "
                    f"Tx = {tx:.4f} s y Ty = {ty:.4f} s, con masa acumulada SumUX = {sux:.2f}% y "
                    f"SumUY = {suy:.2f}% (≥ 90% requerido)."
                )
            else:
                parrafos_recom.insert(
                    0,
                    f"ADVERTENCIA – Participación de masa modal insuficiente: "
                    f"SumUX = {sux:.2f}% y SumUY = {suy:.2f}% (NTE E.030 exige ≥ 90%). "
                    f"Incremente el número de modos considerados en ETABS."
                )

    if inc_sys and system_results:
        partes = []
        for d in ("X", "Y"):
            sr = system_results.get(d)
            if sr:
                partes.append(
                    f"Dirección {d}-{d}: {str(sr.get('classification', '—')).replace('Porticos', 'Pórticos')} "
                    f"(R₀={sr.get('r0', '—')}, muros={sr.get('pct_muros_base', 0):.1f}%)"
                )
        if partes:
            parrafos_recom.append(
                "Clasificación del sistema estructural detectado en la base: " + "; ".join(partes) + "."
            )

    return {
        "derivas": parrafos_derivas,
        "irregularidades": parrafos_irreg,
        "recomendaciones": parrafos_recom,
    }


# =====================================================================
#  DERIVAS
# =====================================================================
def _analizar_derivas(drift_results, drift_limit):
    """Genera párrafos de conclusión para el control de derivas."""
    if not drift_results:
        return ["No se dispone de resultados de derivas para emitir conclusiones."]

    parrafos = []
    todas_cumplen = True
    evaluadas = []
    pisos_criticos = []  # (dirección, piso, drift_valor)

    for dir_key in ('X', 'Y'):
        res = drift_results.get(dir_key)
        if not res:
            continue

        df = res.get('df')
        if df is None or df.empty:
            continue

        limit = res.get('limit', drift_limit)
        evaluadas.append(dir_key)

        # Buscar filas que NO CUMPLEN
        if 'Verification' in df.columns:
            no_cumple = df[df['Verification'] == 'NO CUMPLE']
        else:
            # Fallback: comparar numéricamente
            no_cumple = df[df['Drift'].astype(float) > limit]

        if not no_cumple.empty:
            todas_cumplen = False
            for _, row in no_cumple.iterrows():
                story = row.get('Story', '—')
                drift_val = float(row.get('Drift', 0))
                if story != 'BASE':
                    pisos_criticos.append((dir_key, story, drift_val))

    if not evaluadas:
        return ["No se dispone de resultados de derivas para emitir conclusiones."]

    faltan = [d for d in ('X', 'Y') if d not in evaluadas]
    if faltan:
        parrafos.append(
            f"ADVERTENCIA: No se obtuvieron derivas en la dirección {faltan[0]}-{faltan[0]}; "
            f"no se emite conclusión para esa dirección."
        )

    if todas_cumplen:
        detalle = " y ".join(
            f"{drift_results[d]['max_drift']:.5f} en la dirección {d}-{d}" for d in evaluadas
        )
        limite = drift_results[evaluadas[0]].get('limit', drift_limit)
        parrafos.append(
            f"La estructura cumple con el control de derivas laterales de la NTE E.030 "
            f"(Art. 51, Tabla N°14) en lo evaluado: deriva máxima de {detalle}, "
            f"dentro del límite de {limite:.4f}."
        )
    else:
        # Agrupar por dirección
        dirs_afectadas = {}
        for (d, story, val) in pisos_criticos:
            dirs_afectadas.setdefault(d, []).append((story, val))

        for d, pisos in dirs_afectadas.items():
            pisos_str = ", ".join([f"{s} (Δ={v:.5f})" for s, v in pisos])
            parrafos.append(
                f"ADVERTENCIA: La estructura NO cumple con el control de derivas "
                f"en la dirección {d}-{d}. Se detectaron excedencias del límite "
                f"normativo ({drift_limit:.4f}) en los siguientes niveles: {pisos_str}. "
                f"Se recomienda incrementar la rigidez lateral en dicha dirección, "
                f"por ejemplo mediante la incorporación o redimensionamiento de "
                f"muros de corte (placas) o arriostramientos."
            )

    return parrafos


# =====================================================================
#  IRREGULARIDADES
# =====================================================================
def _analizar_irregularidades(irreg_results):
    """Genera párrafos de conclusión para las verificaciones de irregularidades."""
    if not irreg_results:
        return ["No se dispone de resultados de irregularidades para emitir conclusiones."]

    parrafos = []
    hay_alguna_irreg = False

    # --- RIGIDEZ (Piso Blando) ---
    for dir_key in ('X', 'Y'):
        res = irreg_results.get(f'rigidez_{dir_key}')
        if not res:
            continue

        df = res.get('df')
        has_irreg = res.get('has_irregularity', False)
        has_extreme = res.get('has_extreme', False)

        if has_extreme:
            hay_alguna_irreg = True
            pisos = _extraer_pisos_no_cumple(df, 'Extremo')
            parrafos.append(
                f"ADVERTENCIA CRÍTICA – Irregularidad de Rigidez Extrema (Piso Blando Extremo) "
                f"detectada en la dirección {dir_key}-{dir_key}, en los niveles: {pisos}. "
                f"Según la NTE E.030 (Tabla N°11) corresponde Ia = 0.50, y la Tabla N°13 "
                f"prohíbe irregularidades extremas según la categoría y la zona. "
                f"Se recomienda redistribuir la rigidez lateral "
                f"incorporando muros estructurales en los niveles afectados."
            )
        elif has_irreg:
            hay_alguna_irreg = True
            pisos = _extraer_pisos_no_cumple(df, 'Blando')
            parrafos.append(
                f"ADVERTENCIA – Irregularidad de Rigidez (Piso Blando) detectada en la "
                f"dirección {dir_key}-{dir_key}, en los niveles: {pisos}. "
                f"Según la NTE E.030, esta irregularidad implica un factor Ia = 0.75. "
                f"Se recomienda incrementar la rigidez lateral en los entrepisos "
                f"afectados mediante muros de corte o arriostramientos."
            )

    # --- MASA ---
    res_masa = irreg_results.get('masa')
    if res_masa:
        df_masa = res_masa.get('df')
        has_masa_irreg = res_masa.get('has_irregularity', False)

        if has_masa_irreg:
            hay_alguna_irreg = True
            pisos = _extraer_pisos_no_cumple(df_masa, 'Verificación')
            parrafos.append(
                f"ADVERTENCIA – Irregularidad de Masa detectada en los niveles: {pisos}. "
                f"La masa de uno o más pisos excede 1.50 veces la masa de un piso "
                f"adyacente, según lo establecido en la Tabla N°11 de la NTE E.030 "
                f"(Ia = 0.90). Se recomienda redistribuir las cargas gravitacionales "
                f"o considerar losas aligeradas en los niveles más pesados para "
                f"uniformizar la distribución de masas."
            )

    # --- TORSIÓN ---
    for dir_key in ('X', 'Y'):
        res = irreg_results.get(f'torsion_{dir_key}')
        if not res:
            continue

        df = res.get('df')
        has_irreg = res.get('has_irregularity', False)
        has_extreme = res.get('has_extreme', False)

        if has_extreme:
            hay_alguna_irreg = True
            pisos = _extraer_pisos_no_cumple(df, 'Extrema (>1.5)')
            parrafos.append(
                f"ADVERTENCIA CRÍTICA – Irregularidad Torsional Extrema detectada en la "
                f"dirección {dir_key}-{dir_key}, en los niveles: {pisos}. "
                f"El ratio máximo de desplazamiento relativo supera 1.50 veces el "
                f"promedio, lo cual implica un factor Ip = 0.60 según la NTE E.030, "
                f"Tabla N°12. Se recomienda rigidizar el perímetro de la planta "
                f"incorporando muros o arriostres en las esquinas y extremos "
                f"del edificio para reducir la excentricidad torsional."
            )
        elif has_irreg:
            hay_alguna_irreg = True
            pisos = _extraer_pisos_no_cumple(df, 'Torsional (>1.3)')
            parrafos.append(
                f"ADVERTENCIA – Irregularidad Torsional detectada en la dirección "
                f"{dir_key}-{dir_key}, en los niveles: {pisos}. "
                f"El ratio máximo de desplazamiento relativo supera 1.30 veces "
                f"el promedio (Ip = 0.75, Tabla N°12, NTE E.030). Se recomienda "
                f"mejorar la distribución de rigidez en planta, especialmente "
                f"en la periferia del edificio, para controlar los efectos torsionales."
            )

    # --- GEOMETRÍA VERTICAL (Tabla N°11, Ia = 0.90) ---
    res_geom_v = irreg_results.get('geometria_vertical')
    if res_geom_v and res_geom_v.get('has_irregularity', False):
        hay_alguna_irreg = True
        pisos = _extraer_pisos_no_cumple(res_geom_v.get('df'), 'Verif.')
        parrafos.append(
            f"ADVERTENCIA – Irregularidad Geométrica Vertical detectada en los niveles: {pisos}. "
            f"La dimensión en planta del sistema resistente supera 1.30 veces la dimensión "
            f"de un piso adyacente, según la Tabla N°11 de la NTE E.030 (Ia = 0.90). "
            f"Se recomienda suavizar las transiciones geométricas entre niveles."
        )

    # --- ESQUINAS ENTRANTES (Tabla N°12, Ip = 0.90) ---
    res_esq = irreg_results.get('esquinas_entrantes')
    if res_esq and res_esq.get('has_irregularity', False):
        hay_alguna_irreg = True
        pisos = _extraer_pisos_no_cumple(res_esq.get('df'), 'Verificación')
        parrafos.append(
            f"ADVERTENCIA – Irregularidad por Esquinas Entrantes detectada en los niveles: {pisos}. "
            f"Las dimensiones del entrante superan el 20% de la dimensión total en planta "
            f"en ambas direcciones, según la Tabla N°12 de la NTE E.030 (Ip = 0.90). "
            f"Se recomienda regularizar la geometría en planta o considerar juntas sísmicas."
        )

    # --- DISCONTINUIDAD DEL DIAFRAGMA (Tabla N°12, Ip = 0.85) ---
    res_diaf = irreg_results.get('discontinuidad_diafragma')
    if res_diaf and res_diaf.get('has_irregularity', False):
        hay_alguna_irreg = True
        pisos = _extraer_pisos_no_cumple(res_diaf.get('df'), 'Verificación')
        parrafos.append(
            f"ADVERTENCIA – Discontinuidad del Diafragma detectada en los niveles: {pisos}. "
            f"El área de aberturas supera el 50% del área bruta del diafragma, según la "
            f"Tabla N°12 de la NTE E.030 (Ip = 0.85). Se recomienda reforzar colectores "
            f"y bordes de losa o redistribuir los vanos."
        )

    nombres = {
        "rigidez": "rigidez", "masa": "masa", "geometria_vertical": "geometría vertical",
        "torsion": "torsión", "esquinas_entrantes": "esquinas entrantes",
        "discontinuidad_diafragma": "discontinuidad del diafragma",
    }
    evaluadas = []
    for key, res in irreg_results.items():
        nombre = nombres.get(str(key).removesuffix("_X").removesuffix("_Y"))
        if nombre and isinstance(res, dict) and not res.get("no_data") and nombre not in evaluadas:
            evaluadas.append(nombre)
    if not evaluadas and not hay_alguna_irreg:
        return ["No se dispone de resultados de irregularidades para emitir conclusiones."]

    # Si no hay ninguna irregularidad
    if not hay_alguna_irreg:
        parrafos.append(
            "No se detectaron irregularidades en las verificaciones automáticas realizadas ("
            + ", ".join(evaluadas) + "), según las Tablas N°11 y N°12 de la NTE E.030."
        )

    # Lo que la herramienta no puede determinar a partir de las tablas de ETABS
    parrafos.append(
        "Verificación a cargo del ingeniero estructural: resistencia de entrepiso (piso débil), "
        "discontinuidad de los sistemas resistentes y sistemas no paralelos no se determinan "
        "automáticamente con las tablas de ETABS."
    )
    revisar = (irreg_results.get('discontinuidad_diafragma') or {}).get('review_stories') or []
    if revisar:
        parrafos.append(
            f"ADVERTENCIA: En los niveles {', '.join(revisar)} hay secciones del diafragma con longitud "
            f"neta menor que 50% de la dimensión total en planta. Revise si corresponde Ip = 0.85 "
            f"(NTE E.030, Tabla N°12)."
        )

    return parrafos


# =====================================================================
#  RECOMENDACIONES GENERALES
# =====================================================================
def _generar_recomendaciones(drift_results, irreg_results, drift_limit):
    """Genera párrafos de recomendaciones finales."""
    recomendaciones = []

    # Evaluar si todo cumple
    todo_ok_derivas = True
    todo_ok_irreg = True

    if drift_results:
        for dir_key in ('X', 'Y'):
            res = drift_results.get(dir_key)
            if res:
                df = res.get('df')
                if df is not None and 'Verification' in df.columns:
                    if 'NO CUMPLE' in df['Verification'].values:
                        todo_ok_derivas = False

    if irreg_results:
        for key, res in irreg_results.items():
            if key.startswith('_') or not isinstance(res, dict):
                continue
            if res.get('has_irregularity', False):
                todo_ok_irreg = False
                break

    completo = bool(irreg_results) and all((drift_results or {}).get(d) for d in ('X', 'Y'))
    if not completo and todo_ok_derivas and todo_ok_irreg:
        recomendaciones.append(
            "Faltan resultados de derivas o de irregularidades en este reporte, por lo que no se "
            "emite una conformidad con la NTE E.030. Complete la verificación en ETABS."
        )
    elif todo_ok_derivas and todo_ok_irreg:
        recomendaciones.append(
            "Las verificaciones automáticas de derivas e irregularidades incluidas en este "
            "reporte son conformes con la NTE E.030. Se recomienda continuar "
            "con el diseño de los elementos estructurales siguiendo las "
            "disposiciones de la NTE E.060 (Concreto Armado) y verificar "
            "las condiciones de servicio."
        )
    else:
        if not todo_ok_derivas:
            recomendaciones.append(
                "Se recomienda revisar el sistema estructural para incrementar la "
                "rigidez lateral en las direcciones donde las derivas exceden el "
                "límite normativo. Las medidas correctivas pueden incluir: "
                "incrementar secciones de columnas o vigas, agregar muros de corte "
                "(placas), o incorporar arriostramientos laterales."
            )
        if not todo_ok_irreg:
            recomendaciones.append(
                "Se recomienda realizar ajustes en la configuración estructural "
                "para reducir o eliminar las irregularidades detectadas. Esto puede "
                "incluir redistribuir la rigidez entre pisos, uniformizar las masas, "
                "o rigidizar el perímetro de la planta según corresponda."
            )

    return recomendaciones


# =====================================================================
#  UTILIDADES INTERNAS
# =====================================================================
def _extraer_pisos_no_cumple(df, col_verificacion):
    """Extrae y formatea los nombres de pisos que 'NO CUMPLEN'."""
    if df is None or df.empty or col_verificacion not in df.columns:
        return "—"

    no_cumple = df[df[col_verificacion] == 'NO CUMPLE']
    if no_cumple.empty:
        return "—"

    pisos = no_cumple['Story'].tolist()
    return ", ".join(str(p) for p in pisos)
