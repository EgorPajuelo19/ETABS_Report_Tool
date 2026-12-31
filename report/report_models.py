"""
# report_models.py
Modelos de transferencia de datos para el pipeline Borrador -> Vista Previa -> Exportación
y matriz de trazabilidad campo por campo (ETABS / E.030 -> Reporte).
"""
from dataclasses import dataclass, field
import os
from typing import Any, Dict, List, Optional

from config.report_config import ExportConfig, TEMPLATE_LABELS
from report.image_utils import resolve_image_path


@dataclass
class ReportSectionsSelection:
    spectrum: bool = True
    modal: bool = True
    drifts: bool = True
    irregularities: bool = True
    system: bool = True
    elements: bool = True


@dataclass
class ReportPayload:
    metadata: Any
    export_config: ExportConfig
    sections: ReportSectionsSelection = field(default_factory=ReportSectionsSelection)
    spectrum_path: str = ""
    elements_results: Optional[Any] = None
    section_cut_images: Dict[str, List[dict]] = field(default_factory=dict)
    modal_results: Optional[dict] = None
    drift_results: Dict[str, Any] = field(default_factory=dict)
    irreg_results: Dict[str, Any] = field(default_factory=dict)
    system_results: Dict[str, Any] = field(default_factory=dict)
    drift_limit: float = 0.007
    material: str = "Concreto Armado"
    cases_used: Dict[str, str] = field(default_factory=dict)
    geometry_extractor: Any = None
    structure_image_resolved: str = ""
    structure_image_kind: str = "placeholder"  # "user", "etabs", "auto3d", "placeholder"
    warnings: List[str] = field(default_factory=list)


@dataclass
class TraceabilityRow:
    section: str
    field: str
    source: str
    value_summary: str
    status: str  # "OK", "FALLBACK", "OMITIDO", "SIN DATOS", "ADVERTENCIA"
    note: str = ""


def _safe_float(val, default=None):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def build_traceability_matrix(
    payload: ReportPayload,
    graph_images: Optional[dict] = None,
) -> List[TraceabilityRow]:
    """Construye la matriz de trazabilidad campo por campo del reporte."""
    graph_images = graph_images or {}
    meta = payload.metadata
    cov = payload.export_config.cover
    sec = payload.sections
    rows: List[TraceabilityRow] = []

    # ── 1. Portada ────────────────────────────────────────────────────
    rows.append(TraceabilityRow(
        "Portada", "Plantilla", "report_config.json",
        TEMPLATE_LABELS.get(cov.template_id, cov.template_id), "OK",
        "Mantiene vista 3D extruida centrada",
    ))

    p_logo1 = resolve_image_path(cov.primary_logo_path)
    if cov.primary_logo_path:
        rows.append(TraceabilityRow(
            "Portada", "Logo Principal", cov.primary_logo_path,
            os.path.basename(p_logo1) if p_logo1 else "No encontrado",
            "OK" if p_logo1 else "ADVERTENCIA",
            "Normalizado a RGB PNG (sin archivo temporal)" if p_logo1 else "Ruta inválida o archivo movido",
        ))
    else:
        rows.append(TraceabilityRow(
            "Portada", "Logo Principal", "CoverConfig", "Sin logo",
            "FALLBACK", f"Se usará texto '{cov.company_name}'" if cov.company_name else "Sin branding en encabezado",
        ))

    if cov.show_secondary_logo or cov.template_id == "institucional_barra":
        p_logo2 = resolve_image_path(cov.secondary_logo_path)
        rows.append(TraceabilityRow(
            "Portada", "Logo Secundario", cov.secondary_logo_path or "—",
            os.path.basename(p_logo2) if p_logo2 else "Sin asignar",
            "OK" if p_logo2 else "OMITIDO",
            "Doble logo superior" if p_logo2 else "Opcional en barra institucional",
        ))

    kind_map = {
        "etabs": ("OK", "Captura directa de ventana ETABS"),
        "user": ("OK", "Imagen cargada por el usuario"),
        "auto3d": ("FALLBACK", "Vista 3D generada desde geometría ETABS"),
        "placeholder": ("ADVERTENCIA", "Placeholder esquemático (capture ETABS o cargue imagen)"),
    }
    st_3d, note_3d = kind_map.get(payload.structure_image_kind, ("ADVERTENCIA", ""))
    rows.append(TraceabilityRow(
        "Portada", "Estructura 3D Extruida", payload.structure_image_kind,
        os.path.basename(payload.structure_image_resolved) if payload.structure_image_resolved else "—",
        st_3d, note_3d,
    ))

    # ── 2. Metadatos y E.030 ──────────────────────────────────────────
    for lbl, val, src in [
        ("Proyecto / Código", f"{meta.project_name} ({meta.code_project})", "ProjectMetadata"),
        ("Cliente / Ingeniero", f"{meta.client_name} / {meta.engineer_name}", "ProjectMetadata"),
        ("Ubicación", meta.get_full_location(), "ProjectMetadata / BD_Zonificacion"),
        ("Parámetros Z, U, S, Tp, Tl",
         f"Z={meta.z_factor}, U={meta.u_factor}, S={meta.s_factor}, Tp={meta.tp}, Tl={meta.tl}",
         "E.030 / EMS" if meta.s_manual is not None else "NTE E.030"),
        ("Sistemas X / Y", f"{meta.system_x} | {meta.system_y}", "StructurePage"),
        ("Factores R0 / Ia / Ip / R",
         f"X: {meta.r0_x}·{meta.ia_x}·{meta.ip_x}={meta.rx:.2f} | Y: {meta.r0_y}·{meta.ia_y}·{meta.ip_y}={meta.ry:.2f}",
         "StructurePage / IrregularitiesPage"),
        ("Material / Límite deriva", f"{payload.material} ({payload.drift_limit:.4f})", "DRIFT_LIMITS (E.030)"),
    ]:
        rows.append(TraceabilityRow("Metadatos / E.030", lbl, src, str(val), "OK" if val else "SIN DATOS", ""))

    # ── 2b. Elementos Estructurales (Materiales, Secciones y Metrado) ─
    if not sec.elements:
        rows.append(TraceabilityRow(
            "Elementos Estructurales", "Metrado y Propiedades", "Checkbox",
            "Desmarcado", "OMITIDO", "Excluido por usuario",
        ))
    elif payload.elements_results is None:
        rows.append(TraceabilityRow(
            "Elementos Estructurales", "Metrado y Propiedades", "ETABS API",
            "Sin datos", "SIN DATOS", "Ejecute VERIFICAR TODO en ETABS Auditoría",
        ))
    else:
        el = payload.elements_results
        used_mats = [m.name for m in getattr(el, "materials", []) if getattr(m, "is_used", False)]
        all_mats = [m.name for m in getattr(el, "materials", [])]
        mat_names = used_mats or all_mats
        rows.append(TraceabilityRow(
            "Elementos Estructurales", "Materiales estructurales",
            "Material Properties - *",
            f"{len(used_mats)} en uso / {len(all_mats)} definidos" + (f" ({', '.join(mat_names[:3])})" if mat_names else ""),
            "OK" if all_mats else "ADVERTENCIA",
            "" if all_mats else "Sin definiciones de materiales en ETABS",
        ))

        cut_imgs = getattr(payload, "section_cut_images", None) or {}
        if cut_imgs:
            total_cuts = sum(len(v) for v in cut_imgs.values())
            detail_cuts = ", ".join(f"{k}: {len(v)}" for k, v in cut_imgs.items())
            no_walls = "Muros / Placas" not in cut_imgs
            rows.append(TraceabilityRow(
                "Elementos Estructurales", "Secciones / Cortes del modelo",
                "SectionCutRenderer (sin aceros)",
                f"{total_cuts} corte(s) gráfico(s) ({detail_cuts})",
                "OK",
                "Sin muros/placas en el modelo" if no_walls else "Tablas gráficas por categoría",
            ))
        else:
            df_ov = getattr(el, "df_sections_overview", None)
            if df_ov is not None and not df_ov.empty:
                cats_ov = list(dict.fromkeys(str(v) for v in df_ov["Categoría"].tolist()))
                no_walls = "Muros / Placas" not in cats_ov
                rows.append(TraceabilityRow(
                    "Elementos Estructurales", "Secciones / Cortes del modelo",
                    "Resumen consolidado",
                    f"{len(df_ov)} corte(s) único(s) ({', '.join(cats_ov)})",
                    "OK",
                    "Sin muros/placas en el modelo" if no_walls else "Deduplicado por (Categoría, Sección)",
                ))

        counts = getattr(el, "summary_counts", {}) or {}
        df_cats = getattr(el, "df_elements_by_category", {}) or {}
        groups = getattr(el, "element_groups", []) or []
        for cat, cnt in counts.items():
            n_secs = len(df_cats[cat]) if cat in df_cats else 0
            metric = ""
            cat_groups = [g for g in groups if getattr(g, "category", "") == cat]
            if cat in ("Muros / Placas", "Losas", "Zapatas / Cimentación"):
                vals = [g.total_area_m2 for g in cat_groups if getattr(g, "total_area_m2", None) is not None]
                if vals:
                    metric = f" | {sum(vals):.2f} m²"
            else:
                vals = [g.total_length_m for g in cat_groups if getattr(g, "total_length_m", None) is not None]
                if vals:
                    metric = f" | {sum(vals):.2f} m acum."
            rows.append(TraceabilityRow(
                "Elementos Estructurales", cat, "Frame/Area Assignments",
                f"{cnt} elem., {n_secs} sección(es){metric}", "OK",
                "Consolidado sin duplicados (Long. en nota al pie)" if cat not in ("Muros / Placas", "Losas", "Zapatas / Cimentación") else "Consolidado sin duplicados",
            ))

        sb = getattr(el, "story_breakdown", []) or []
        n_stories = len({r.get("Piso / Nivel") for r in sb}) if sb else 0
        rows.append(TraceabilityRow(
            "Elementos Estructurales", "Consolidado por piso", "Frame/Area Assignments",
            f"{n_stories} nivel(es), {len(sb)} fila(s)",
            "OK" if sb else "SIN DATOS",
            "" if sb else "Sin desglose por nivel",
        ))

        unassigned = getattr(el, "unassigned_elements", []) or []
        if unassigned:
            preview_labels = ", ".join(f"{u.story}:{u.label}" for u in unassigned[:4])
            extra = f" (+{len(unassigned) - 4})" if len(unassigned) > 4 else ""
            rows.append(TraceabilityRow(
                "Elementos Estructurales", "Elementos sin sección/propiedad", "Auditoría API",
                f"{len(unassigned)} sin asignar", "ADVERTENCIA",
                f"Revisar: {preview_labels}{extra}",
            ))
        else:
            rows.append(TraceabilityRow(
                "Elementos Estructurales", "Elementos sin sección/propiedad", "Auditoría API",
                "0 sin asignar", "OK", "Todos los elementos tienen sección y material",
            ))

    # ── 3. Espectro E.030 ─────────────────────────────────────────────
    if not sec.spectrum:
        rows.append(TraceabilityRow("Espectro E.030", "Gráfico y tabla", "Checkbox", "Desmarcado", "OMITIDO", "Excluido por usuario"))
    else:
        spec_ok = bool(payload.spectrum_path and os.path.isfile(payload.spectrum_path))
        rows.append(TraceabilityRow(
            "Espectro E.030", "Espectro_E030.png", payload.spectrum_path or "—",
            "Generado" if spec_ok else "Faltante",
            "OK" if spec_ok else "SIN DATOS",
            "" if spec_ok else "Presione Actualizar Espectro o revise parámetros EMS",
        ))

    # ── 4. Análisis Modal ─────────────────────────────────────────────
    if not sec.modal:
        rows.append(TraceabilityRow("Análisis Modal", "PPMM y gráfico", "Checkbox", "Desmarcado", "OMITIDO", "Excluido por usuario"))
    elif payload.modal_results and payload.modal_results.get("df") is not None:
        df_m = payload.modal_results["df"]
        tx = _safe_float(payload.modal_results.get("period_x"), 0.0)
        ty = _safe_float(payload.modal_results.get("period_y"), 0.0)
        sum_ux = float(df_m["SumUX"].max() * 100) if "SumUX" in df_m.columns and not df_m.empty else 0.0
        sum_uy = float(df_m["SumUY"].max() * 100) if "SumUY" in df_m.columns and not df_m.empty else 0.0
        st_sum = "OK" if (sum_ux >= 90.0 and sum_uy >= 90.0) else "ADVERTENCIA"
        rows.append(TraceabilityRow(
            "Análisis Modal", "Tx, Ty y Masa Acumulada", "Modal Participating Mass Ratios",
            f"Tx={tx:.4f}s, Ty={ty:.4f}s | SumUX={sum_ux:.1f}%, SumUY={sum_uy:.1f}%",
            st_sum, "Cumple ≥90% E.030" if st_sum == "OK" else "No alcanza 90% en alguna dirección",
        ))
    else:
        rows.append(TraceabilityRow(
            "Análisis Modal", "PPMM y gráfico", "ETABS Modal", "Sin datos",
            "SIN DATOS", "Ejecute VERIFICAR TODO en ETABS Auditoría",
        ))

    # ── 5. Derivas ────────────────────────────────────────────────────
    if not sec.drifts:
        rows.append(TraceabilityRow("Derivas", "X-X / Y-Y", "Checkbox", "Desmarcado", "OMITIDO", "Excluido por usuario"))
    else:
        for d in ("X", "Y"):
            res = (payload.drift_results or {}).get(d)
            if res and res.get("df") is not None and not res["df"].empty:
                case_used = res.get("case", payload.cases_used.get(f"deriva_{d.lower()}", "—"))
                fac = _safe_float(res.get("factor"), 1.0)
                mx = _safe_float(res.get("max_drift"), 0.0)
                lim = _safe_float(res.get("limit"), payload.drift_limit)
                estado = "CUMPLE" if mx <= lim else "NO CUMPLE"
                rows.append(TraceabilityRow(
                    "Derivas", f"Dirección {d}-{d}", f"Story Drifts ({case_used}, ×{fac:.2f})",
                    f"Máx={mx:.5f} / Lím={lim:.4f} ({estado})", "OK",
                    "Gráfico incluido" if graph_images.get(f"derivas_{d}") else "Sin gráfico",
                ))
            else:
                rows.append(TraceabilityRow(
                    "Derivas", f"Dirección {d}-{d}", "Story Drifts", "Sin datos",
                    "SIN DATOS", f"Seleccione caso Deriva {d} y verifique",
                ))

    # ── 6. Irregularidades ────────────────────────────────────────────
    if not sec.irregularities:
        rows.append(TraceabilityRow("Irregularidades", "Altura y Planta", "Checkbox", "Desmarcado", "OMITIDO", "Excluido por usuario"))
    else:
        irreg_map = [
            ("rigidez_X", "Rigidez (Piso Blando) X", "Story Stiffness"),
            ("rigidez_Y", "Rigidez (Piso Blando) Y", "Story Stiffness"),
            ("masa", "Masa o Peso", f"Story Forces ({payload.cases_used.get('peso', '—')})"),
            ("torsion_X", "Torsión X", f"Story Max Over Avg ({payload.cases_used.get('sismo_x', '—')})"),
            ("torsion_Y", "Torsión Y", f"Story Max Over Avg ({payload.cases_used.get('sismo_y', '—')})"),
            ("debil_X", "Piso Débil X (Informativo)", f"Story Forces ({payload.cases_used.get('sismo_x', '—')})"),
            ("debil_Y", "Piso Débil Y (Informativo)", f"Story Forces ({payload.cases_used.get('sismo_y', '—')})"),
            ("esquinas_entrantes", "Esquinas Entrantes", "Geometría Planta"),
            ("discontinuidad_diafragma", "Disc. Diafragma", "Geometría Planta"),
            ("geometria_vertical", "Geom. Vertical", "Geometría Pisos"),
        ]
        for key, label, src in irreg_map:
            res = (payload.irreg_results or {}).get(key)
            if not isinstance(res, dict) or res.get("df") is None or res["df"].empty:
                rows.append(TraceabilityRow("Irregularidades", label, src, "Sin datos", "SIN DATOS", "No retornado por ETABS"))
                continue
            status = "OK"
            note = ""
            if key in ("rigidez_X", "rigidez_Y"):
                expected = payload.cases_used.get("sismo_x" if key.endswith("X") else "sismo_y", "")
                used = res.get("used_case", expected)
                src = f"Story Stiffness ({used})"
                if expected and used and used != expected:
                    status = "FALLBACK"
                    note = f"Fallback estático (espectro '{expected}' no está en tabla)"
            if res.get("is_informative"):
                val = "INFORMATIVO"
            elif res.get("has_extreme"):
                val = "IRREGULAR EXTREMO"
            elif res.get("has_irregularity"):
                val = "IRREGULAR"
            else:
                val = "REGULAR"
            rows.append(TraceabilityRow("Irregularidades", label, src, val, status, note))

        plan_count = sum(1 for k in graph_images if k.startswith("planta_"))
        diaf_count = sum(1 for k in graph_images if k.startswith("diafragma_"))
        rows.append(TraceabilityRow(
            "Irregularidades", "Planos Planta / Diafragma", "plan_renderer",
            f"{plan_count} planta(s), {diaf_count} diafragma(s)",
            "OK" if (plan_count > 0 or diaf_count > 0) else "SIN DATOS",
            "Pisos irregulares + 1 típico representativo",
        ))

    # ── 7. Clasificación del Sistema ──────────────────────────────────
    if not sec.system:
        rows.append(TraceabilityRow("Sistema Estructural", "X-X / Y-Y", "Checkbox", "Desmarcado", "OMITIDO", "Excluido por usuario"))
    else:
        for d in ("X", "Y"):
            res = (payload.system_results or {}).get(d)
            if res and res.get("df") is not None and not res["df"].empty:
                cls_name = res.get("classification", "—")
                r0 = res.get("r0", "—")
                pm = _safe_float(res.get("pct_muros_base"), 0.0)
                pc = _safe_float(res.get("pct_cols_base"), 0.0)
                case_s = payload.cases_used.get(f"sismo_{d.lower()}", "—")
                expected_sys = meta.system_x if d == "X" else meta.system_y
                mismatch = cls_name.lower().replace("ó", "o") not in str(expected_sys).lower().replace("ó", "o")
                rows.append(TraceabilityRow(
                    "Sistema Estructural", f"Dirección {d}-{d}",
                    f"Story/Pier Forces ({case_s})",
                    f"{cls_name} (R₀={r0}) | Muros {pm:.1f}%, Cols {pc:.1f}%",
                    "ADVERTENCIA" if mismatch else "OK",
                    f"Difiere del sistema elegido ('{expected_sys}')" if mismatch else "Coincide con sistema declarado",
                ))
            else:
                rows.append(TraceabilityRow(
                    "Sistema Estructural", f"Dirección {d}-{d}", "Story/Pier Forces",
                    "Sin datos", "SIN DATOS", "Ejecute VERIFICAR TODO",
                ))

    return rows
