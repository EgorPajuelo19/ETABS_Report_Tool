"""
# structural_elements_extractor.py
Extrae, consolida y audita materiales, secciones, dimensiones, recubrimientos,
modificadores de rigidez y metrado de elementos estructurales directamente desde
las tablas verificadas de la API COM de ETABS (sin inventar valores ni propiedades).

Reglas:
- Si un dato o propiedad no existe en el modelo/tabla, se reporta como 'N/D' o se
  registra en `audit_notes` / `unassigned_elements`.
- Normaliza la lectura en unidades tonf-m-C (`SetPresentUnits(12)`) restaurando
  siempre las unidades originales del modelo en `finally`.
- Convierte esfuerzos a kgf/cm² (× 0.1 desde tonf/m²) y dimensiones transversales,
  espesores y recubrimientos a cm (× 100 desde m) para presentación normativa local.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

from etabs.table_extractor import TableExtractor


ND = "N/D"
MISSING_TOKENS = {"", "none", "nan", "n.a.", "n/a", "null", "<none>"}

CATEGORY_ORDER = (
    "Columnas",
    "Vigas",
    "Arriostres",
    "Muros / Placas",
    "Losas",
    "Zapatas / Cimentación",
    "Otros",
)

_FRAME_MOD_COLS = (
    ("AMod", "A"),
    ("A2Mod", "A2"),
    ("A3Mod", "A3"),
    ("JMod", "J"),
    ("I2Mod", "I2"),
    ("I3Mod", "I3"),
    ("MMod", "M"),
    ("WMod", "W"),
)

_AREA_MOD_COLS = (
    ("f11Mod", "f11"),
    ("f22Mod", "f22"),
    ("f12Mod", "f12"),
    ("m11Mod", "m11"),
    ("m22Mod", "m22"),
    ("m12Mod", "m12"),
    ("v13Mod", "v13"),
    ("v23Mod", "v23"),
    ("MMod", "M"),
    ("WMod", "W"),
)

_FOOTING_PROPTYPES = {"footing", "mat", "drop"}


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    try:
        if pd.isna(val):
            return True
    except (TypeError, ValueError):
        pass
    return str(val).strip().lower() in MISSING_TOKENS


def _clean_str(val: Any, default: str = "") -> str:
    if _is_missing(val):
        return default
    return str(val).strip()


def _to_float(val: Any) -> Optional[float]:
    if _is_missing(val):
        return None
    try:
        s = str(val).strip().replace(",", "")
        num = float(s)
        if pd.isna(num):
            return None
        return num
    except (TypeError, ValueError):
        return None


def _fmt_num(val: Optional[float], decimals: int = 1, suffix: str = "") -> str:
    if val is None:
        return ND
    return f"{val:.{decimals}f}{suffix}"


def _polygon_area_xy(coords: List[Tuple[float, float]]) -> Optional[float]:
    """Calcula área en planta (m²) usando fórmula de Shoelace."""
    if not coords or len(coords) < 3:
        return None
    acc = 0.0
    n = len(coords)
    for i in range(n):
        x1, y1 = coords[i]
        x2, y2 = coords[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    area = abs(acc) * 0.5
    return area if area > 1e-6 else None


def _extract_modifiers(row: Any, spec: Tuple[Tuple[str, str], ...]) -> Tuple[str, bool]:
    """Compara modificadores de rigidez/masa/peso contra 1.0."""
    changed: List[str] = []
    any_present = False
    for col, short in spec:
        if col not in row:
            continue
        v = _to_float(row.get(col))
        if v is None:
            continue
        any_present = True
        if abs(v - 1.0) > 1e-4:
            changed.append(f"{short}={v:.2f}")
    if not any_present:
        return ND, False
    if not changed:
        return "Sin reducción (1.00)", False
    return ", ".join(changed), True


# ══════════════════════════════════════════════════════════════════════
#  ESQUEMA DE DATOS SERIALIZABLE
# ══════════════════════════════════════════════════════════════════════

@dataclass
class MaterialProperty:
    name: str
    mat_type: str = ND
    grade: str = ND
    fc_kg_cm2: Optional[float] = None
    fy_kg_cm2: Optional[float] = None
    fu_kg_cm2: Optional[float] = None
    e_kg_cm2: Optional[float] = None
    unit_weight_ton_m3: Optional[float] = None
    poisson: Optional[float] = None
    is_used: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    def strength_brief(self) -> str:
        parts = []
        if self.fc_kg_cm2 is not None:
            parts.append(f"f'c={self.fc_kg_cm2:.1f}")
        if self.fy_kg_cm2 is not None:
            parts.append(f"fy={self.fy_kg_cm2:.1f}")
        if not parts:
            return ND
        return ", ".join(parts) + " kgf/cm²"


@dataclass
class SectionProperty:
    name: str
    element_family: str = "Frame"  # "Frame" | "Area"
    shape_or_type: str = ND
    material: str = ND
    secondary_material: str = ""
    dimensions_summary: str = ND
    area_m2: Optional[float] = None
    i33_m4: Optional[float] = None
    i22_m4: Optional[float] = None
    thickness_cm: Optional[float] = None
    cover_summary: str = ND
    rebar_material: str = ""
    modifiers_summary: str = ND
    has_non_default_modifiers: bool = False
    area_proptype_raw: str = ""
    geometry_dims: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ElementGroupSummary:
    category: str
    section_name: str
    shape_or_type: str
    dimensions: str
    material: str
    strength_summary: str
    cover_summary: str
    modifiers_summary: str
    count: int
    stories_summary: str
    total_length_m: Optional[float] = None
    total_area_m2: Optional[float] = None
    total_weight_ton: Optional[float] = None
    geometry_dims: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class UnassignedElementRecord:
    object_kind: str  # "Frame" | "Area"
    story: str
    label: str
    unique_name: str
    element_type: str
    issue: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class StructuralElementsResult:
    units_note: str
    materials: List[MaterialProperty] = field(default_factory=list)
    sections: Dict[str, SectionProperty] = field(default_factory=dict)
    element_groups: List[ElementGroupSummary] = field(default_factory=list)
    story_breakdown: List[dict] = field(default_factory=list)
    unassigned_elements: List[UnassignedElementRecord] = field(default_factory=list)
    audit_notes: List[str] = field(default_factory=list)
    summary_counts: Dict[str, int] = field(default_factory=dict)
    df_materials: pd.DataFrame = field(default_factory=pd.DataFrame)
    df_sections_overview: pd.DataFrame = field(default_factory=pd.DataFrame)
    df_elements_by_category: Dict[str, pd.DataFrame] = field(default_factory=dict)
    category_length_notes: Dict[str, str] = field(default_factory=dict)
    df_story_summary: pd.DataFrame = field(default_factory=pd.DataFrame)
    df_unassigned: pd.DataFrame = field(default_factory=pd.DataFrame)

    def to_dict(self) -> dict:
        return {
            "units_note": self.units_note,
            "materials": [m.to_dict() for m in self.materials],
            "sections": {k: v.to_dict() for k, v in self.sections.items()},
            "element_groups": [g.to_dict() for g in self.element_groups],
            "story_breakdown": list(self.story_breakdown),
            "unassigned_elements": [u.to_dict() for u in self.unassigned_elements],
            "audit_notes": list(self.audit_notes),
            "summary_counts": dict(self.summary_counts),
            "category_length_notes": dict(self.category_length_notes),
        }


# ══════════════════════════════════════════════════════════════════════
#  EXTRACTOR PRINCIPAL
# ══════════════════════════════════════════════════════════════════════

class StructuralElementsExtractor:
    """
    Extrae materiales, propiedades de sección, recubrimientos, modificadores
    de rigidez y metrado consolidado desde ETABS DatabaseTables + GeometryExtractor.
    """

    def __init__(self, sap_model, geometry_extractor=None):
        self.sap_model = sap_model
        self.geometry = geometry_extractor
        self.extractor = TableExtractor(sap_model)
        self._available_tables: Optional[Set[str]] = None

    # ── Utilidades de acceso a tablas ETABS ───────────────────────────
    def _discover_tables(self) -> Optional[Set[str]]:
        if self._available_tables is not None:
            return self._available_tables
        try:
            db = getattr(self.sap_model, "DatabaseTables", None)
            if db is None or not hasattr(db, "GetAvailableTables"):
                return None
            ret = db.GetAvailableTables()
            if ret and len(ret) > 1 and ret[1]:
                self._available_tables = {str(t) for t in ret[1]}
                return self._available_tables
        except Exception:
            return None
        return None

    def _safe_table(self, table_name: str, check_available: bool = True) -> pd.DataFrame:
        avail = self._discover_tables() if check_available else None
        if avail is not None and table_name not in avail:
            return pd.DataFrame()
        df = self.extractor.get_table(table_name)
        return df if isinstance(df, pd.DataFrame) else pd.DataFrame()

    # ── API pública principal ─────────────────────────────────────────
    def extract_all(self) -> StructuralElementsResult:
        audit_notes: List[str] = []
        prev_units = None
        switched_units = False
        units_note = (
            "Unidades de reporte: esfuerzos (f'c, fy, fu, E) en kgf/cm²; "
            "dimensiones transversales, espesores y recubrimientos en cm; "
            "longitudes en m; áreas en m²; peso específico en tonf/m³; pesos en tonf. "
            "(Lectura ETABS normalizada en tonf-m-C)."
        )

        try:
            if hasattr(self.sap_model, "GetPresentUnits") and hasattr(self.sap_model, "SetPresentUnits"):
                prev_units = self.sap_model.GetPresentUnits()
                if prev_units != 12:
                    self.sap_model.SetPresentUnits(12)  # eUnits.Ton_m_C
                    switched_units = True
        except Exception as e:
            audit_notes.append(
                f"No se pudo verificar/cambiar unidades a tonf-m-C en ETABS ({e}); "
                "se asumieron valores en unidades nativas del modelo."
            )

        try:
            materials_map = self._extract_materials()
            sections_map = self._extract_frame_sections()
            area_sections = self._extract_area_sections()
            for sname, sec in area_sections.items():
                if sname not in sections_map:
                    sections_map[sname] = sec

            frame_overrides = self._extract_object_modifiers(
                "Frame Assignments - Property Modifiers", _FRAME_MOD_COLS
            )
            area_overrides = self._extract_object_modifiers(
                "Area Assignments - Property Modifiers", _AREA_MOD_COLS
            )
            weights_by_sec = self._extract_weights_by_section()
            area_geom_m2 = self._compute_area_plan_areas(audit_notes)

            element_groups, story_breakdown, unassigned, summary_counts, used_mats, used_secs = (
                self._extract_and_consolidate_assignments(
                    materials_map,
                    sections_map,
                    frame_overrides,
                    area_overrides,
                    weights_by_sec,
                    area_geom_m2,
                    audit_notes,
                )
            )

            # Marcar materiales usados
            for mname, mat in materials_map.items():
                mat.is_used = mname in used_mats

            # Reportar secciones definidas en biblioteca pero no asignadas
            unused_secs = sorted(set(sections_map.keys()) - used_secs)
            if unused_secs:
                sample = ", ".join(unused_secs[:12])
                extra = f" (+{len(unused_secs) - 12} más)" if len(unused_secs) > 12 else ""
                audit_notes.append(
                    f"Secciones definidas no asignadas a ningún elemento ({len(unused_secs)}): "
                    f"{sample}{extra}."
                )

            materials_list = sorted(
                materials_map.values(),
                key=lambda m: (0 if m.is_used else 1, m.mat_type, m.name),
            )
            if not materials_list:
                audit_notes.append("No se encontraron definiciones de materiales en las tablas de ETABS.")

            df_materials = self._build_materials_df(materials_list)
            df_sections_overview = self._build_sections_overview_df(element_groups)
            df_by_cat = self._build_elements_by_category_dfs(element_groups)
            category_length_notes = self._build_category_length_notes(element_groups)
            df_story = self._build_story_summary_df(story_breakdown)
            df_unassigned = self._build_unassigned_df(unassigned)

            return StructuralElementsResult(
                units_note=units_note,
                materials=materials_list,
                sections=sections_map,
                element_groups=element_groups,
                story_breakdown=story_breakdown,
                unassigned_elements=unassigned,
                audit_notes=audit_notes,
                summary_counts=summary_counts,
                df_materials=df_materials,
                df_sections_overview=df_sections_overview,
                df_elements_by_category=df_by_cat,
                category_length_notes=category_length_notes,
                df_story_summary=df_story,
                df_unassigned=df_unassigned,
            )
        finally:
            if switched_units and prev_units is not None:
                try:
                    self.sap_model.SetPresentUnits(prev_units)
                except Exception:
                    pass

    # ── 1. Materiales ─────────────────────────────────────────────────
    def _extract_materials(self) -> Dict[str, MaterialProperty]:
        mats: Dict[str, MaterialProperty] = {}

        df_gen = self._safe_table("Material Properties - General")
        if not df_gen.empty:
            for _, row in df_gen.iterrows():
                name = _clean_str(row.get("Material"))
                if not name:
                    continue
                mats[name] = MaterialProperty(
                    name=name,
                    mat_type=_clean_str(row.get("Type"), ND),
                    grade=_clean_str(row.get("Grade"), ND),
                )

        df_mech = self._safe_table("Material Properties - Basic Mechanical Properties")
        if not df_mech.empty:
            for _, row in df_mech.iterrows():
                name = _clean_str(row.get("Material"))
                if not name:
                    continue
                m = mats.setdefault(name, MaterialProperty(name=name))
                e1 = _to_float(row.get("E1"))
                m.e_kg_cm2 = round(e1 * 0.1, 1) if e1 is not None else m.e_kg_cm2
                m.unit_weight_ton_m3 = _to_float(row.get("UnitWeight"))
                m.poisson = _to_float(row.get("U12"))

        df_conc = self._safe_table("Material Properties - Concrete Data")
        if not df_conc.empty:
            for _, row in df_conc.iterrows():
                name = _clean_str(row.get("Material"))
                if not name:
                    continue
                m = mats.setdefault(name, MaterialProperty(name=name, mat_type="Concrete"))
                fc = _to_float(row.get("Fc"))
                if fc is not None:
                    m.fc_kg_cm2 = round(fc * 0.1, 1)

        for tbl_name, default_type in (
            ("Material Properties - Steel Data", "Steel"),
            ("Material Properties - Rebar Data", "Rebar"),
            ("Material Properties - Tendon Data", "Tendon"),
        ):
            df_st = self._safe_table(tbl_name)
            if df_st.empty:
                continue
            for _, row in df_st.iterrows():
                name = _clean_str(row.get("Material"))
                if not name:
                    continue
                m = mats.setdefault(name, MaterialProperty(name=name, mat_type=default_type))
                fy = _to_float(row.get("Fy"))
                fu = _to_float(row.get("Fu"))
                if fy is not None:
                    m.fy_kg_cm2 = round(fy * 0.1, 1)
                if fu is not None:
                    m.fu_kg_cm2 = round(fu * 0.1, 1)

        return mats

    # ── 2. Secciones de Frame ─────────────────────────────────────────
    def _extract_frame_sections(self) -> Dict[str, SectionProperty]:
        sections: Dict[str, SectionProperty] = {}

        # Base: Summary (Area, J, I33, I22 y modificadores globales)
        df_sum = self._safe_table("Frame Section Property Definitions - Summary")
        if not df_sum.empty:
            for _, row in df_sum.iterrows():
                name = _clean_str(row.get("Name"))
                if not name:
                    continue
                mods_txt, has_mod = _extract_modifiers(row, _FRAME_MOD_COLS)
                sections[name] = SectionProperty(
                    name=name,
                    element_family="Frame",
                    shape_or_type=_clean_str(row.get("Shape"), ND),
                    material=_clean_str(row.get("Material"), ND),
                    area_m2=_to_float(row.get("Area")),
                    i33_m4=_to_float(row.get("I33")),
                    i22_m4=_to_float(row.get("I22")),
                    modifiers_summary=mods_txt,
                    has_non_default_modifiers=has_mod,
                )

        # Descubrir todas las tablas de formas y refuerzo realmente disponibles
        avail = self._discover_tables()
        prefix = "Frame Section Property Definitions - "
        if avail is not None:
            detail_tables = sorted(
                t for t in avail if t.startswith(prefix) and t != f"{prefix}Summary"
            )
        else:
            detail_tables = [
                f"{prefix}Concrete Rectangular",
                f"{prefix}Concrete Circle",
                f"{prefix}Concrete L",
                f"{prefix}Concrete Tee",
                f"{prefix}Steel I/Wide Flange",
                f"{prefix}Steel Tube",
                f"{prefix}Steel Pipe",
                f"{prefix}Steel Channel",
                f"{prefix}Steel Angle",
                f"{prefix}Concrete Column Reinforcing",
                f"{prefix}Concrete Beam Reinforcing",
            ]

        for tname in detail_tables:
            low = tname.lower()
            df = self._safe_table(tname, check_available=False)
            if df.empty or "Name" not in df.columns:
                continue

            if "column reinforcing" in low:
                for _, row in df.iterrows():
                    name = _clean_str(row.get("Name"))
                    if not name:
                        continue
                    sec = sections.setdefault(name, SectionProperty(name=name, element_family="Frame"))
                    cov = _to_float(row.get("Cover"))
                    if cov is not None:
                        sec.cover_summary = f"rec. {cov * 100:.1f} cm"
                    rebar_l = _clean_str(row.get("RebarMatL"))
                    if rebar_l:
                        sec.rebar_material = rebar_l
                continue

            if "beam reinforcing" in low:
                for _, row in df.iterrows():
                    name = _clean_str(row.get("Name"))
                    if not name:
                        continue
                    sec = sections.setdefault(name, SectionProperty(name=name, element_family="Frame"))
                    tc = _to_float(row.get("TopCover"))
                    bc = _to_float(row.get("BotCover"))
                    if tc is not None and bc is not None:
                        if abs(tc - bc) < 1e-4:
                            sec.cover_summary = f"rec. {tc * 100:.1f} cm"
                        else:
                            sec.cover_summary = f"sup. {tc * 100:.1f} / inf. {bc * 100:.1f} cm"
                    elif tc is not None:
                        sec.cover_summary = f"sup. {tc * 100:.1f} cm"
                    elif bc is not None:
                        sec.cover_summary = f"inf. {bc * 100:.1f} cm"
                    rebar_l = _clean_str(row.get("RebarMatL"))
                    if rebar_l:
                        sec.rebar_material = rebar_l
                continue

            # Tablas geométricas de forma
            shape_label = tname[len(prefix):].strip()
            for _, row in df.iterrows():
                name = _clean_str(row.get("Name"))
                if not name:
                    continue
                sec = sections.setdefault(
                    name,
                    SectionProperty(name=name, element_family="Frame", shape_or_type=shape_label),
                )
                if sec.shape_or_type == ND:
                    sec.shape_or_type = shape_label
                mat = _clean_str(row.get("Material"))
                if mat and sec.material == ND:
                    sec.material = mat
                dim_txt = self._format_frame_dimensions(sec.shape_or_type, row)
                if dim_txt != ND:
                    sec.dimensions_summary = dim_txt
                elif sec.dimensions_summary == ND and sec.area_m2 is not None:
                    sec.dimensions_summary = f"A={sec.area_m2:.4f} m²"
                for dkey in ("t3", "t2", "tf", "tw", "Diameter"):
                    val_d = _to_float(row.get(dkey))
                    if val_d is not None and val_d > 0:
                        sec.geometry_dims[dkey.lower()] = val_d
                if sec.area_m2 is not None and sec.area_m2 > 0:
                    sec.geometry_dims.setdefault("area_m2", sec.area_m2)
                if sec.modifiers_summary == ND:
                    mods_txt, has_mod = _extract_modifiers(row, _FRAME_MOD_COLS)
                    if mods_txt != ND:
                        sec.modifiers_summary = mods_txt
                        sec.has_non_default_modifiers = has_mod

        # Fallback dimensional si solo existió Summary
        for sec in sections.values():
            if sec.dimensions_summary == ND and sec.area_m2 is not None:
                sec.dimensions_summary = f"A={sec.area_m2:.4f} m²"

        return sections

    @staticmethod
    def _format_frame_dimensions(shape_label: str, row: Any) -> str:
        low = str(shape_label or "").lower()
        t3 = _to_float(row.get("t3"))
        t2 = _to_float(row.get("t2"))
        tf = _to_float(row.get("tf"))
        tw = _to_float(row.get("tw"))
        diam = _to_float(row.get("Diameter"))

        if diam is not None:
            return f"Ø={diam * 100:.1f} cm"
        if "circle" in low or "pipe" in low:
            if t3 is not None and tw is not None:
                return f"Ø={t3 * 100:.1f} cm, tw={tw * 100:.2f} cm"
            if t3 is not None:
                return f"Ø={t3 * 100:.1f} cm"
        if "rectangular" in low and t3 is not None and t2 is not None and tf is None and tw is None:
            return f"b={t2 * 100:.1f} × h={t3 * 100:.1f} cm"
        if t3 is not None and t2 is not None:
            base = f"h={t3 * 100:.1f} × b={t2 * 100:.1f} cm"
            extras = []
            if tf is not None:
                extras.append(f"tf={tf * 100:.2f}")
            if tw is not None:
                extras.append(f"tw={tw * 100:.2f}")
            if extras:
                base += f" ({', '.join(extras)} cm)"
            return base
        return ND

    # ── 3. Secciones de Área (Losas, Muros, Decks, Zapatas) ───────────
    def _extract_area_sections(self) -> Dict[str, SectionProperty]:
        sections: Dict[str, SectionProperty] = {}

        df_sum = self._safe_table("Area Section Property Definitions - Summary")
        if not df_sum.empty:
            for _, row in df_sum.iterrows():
                name = _clean_str(row.get("Name"))
                if not name:
                    continue
                tot_thk = _to_float(row.get("TotalThick"))
                sections[name] = SectionProperty(
                    name=name,
                    element_family="Area",
                    shape_or_type=_clean_str(row.get("Type"), ND),
                    material=_clean_str(row.get("Material"), ND),
                    secondary_material=_clean_str(row.get("DeckMat")),
                    thickness_cm=round(tot_thk * 100, 1) if tot_thk is not None else None,
                    dimensions_summary=f"e={tot_thk * 100:.1f} cm" if tot_thk is not None else ND,
                )

        # Slab Property Definitions (losas macizas, aligeradas, nervadas, zapatas)
        df_slab = self._safe_table("Slab Property Definitions")
        if not df_slab.empty:
            for _, row in df_slab.iterrows():
                name = _clean_str(row.get("Name"))
                if not name:
                    continue
                prop_type = _clean_str(row.get("PropType"), "Slab")
                model_type = _clean_str(row.get("ModelType"))
                mat = _clean_str(row.get("Material"), ND)
                depth = _to_float(row.get("Depth"))
                thk = _to_float(row.get("Thickness"))
                w_top = _to_float(row.get("WidthTop"))
                rib_s2 = _to_float(row.get("RibSpacing2")) or _to_float(row.get("RibSpacing1"))
                mods_txt, has_mod = _extract_modifiers(row, _AREA_MOD_COLS)

                if prop_type.lower() in ("ribbed", "waffle") and depth is not None:
                    details = []
                    if thk is not None:
                        details.append(f"losa {thk * 100:.1f}")
                    if w_top is not None:
                        details.append(f"nervio {w_top * 100:.1f}")
                    if rib_s2 is not None:
                        details.append(f"@{rib_s2 * 100:.1f}")
                    dim_txt = f"h={depth * 100:.1f} cm"
                    if details:
                        dim_txt += f" ({', '.join(details)} cm)"
                    tot_cm = round(depth * 100, 1)
                elif thk is not None:
                    dim_txt = f"e={thk * 100:.1f} cm"
                    tot_cm = round(thk * 100, 1)
                elif depth is not None:
                    dim_txt = f"h={depth * 100:.1f} cm"
                    tot_cm = round(depth * 100, 1)
                else:
                    dim_txt = ND
                    tot_cm = None

                shape_lbl = f"{prop_type} ({model_type})" if model_type else prop_type
                sections[name] = SectionProperty(
                    name=name,
                    element_family="Area",
                    shape_or_type=shape_lbl,
                    material=mat,
                    dimensions_summary=dim_txt,
                    thickness_cm=tot_cm,
                    modifiers_summary=mods_txt,
                    has_non_default_modifiers=has_mod,
                    area_proptype_raw=prop_type,
                )

        # Wall Property Definitions - * (muros / placas)
        avail = self._discover_tables()
        wall_tables = (
            sorted(t for t in avail if t.startswith("Wall Property Definitions - "))
            if avail is not None
            else ["Wall Property Definitions - Specified"]
        )
        for wt in wall_tables:
            df_wall = self._safe_table(wt, check_available=False)
            if df_wall.empty or "Name" not in df_wall.columns:
                continue
            for _, row in df_wall.iterrows():
                name = _clean_str(row.get("Name"))
                if not name:
                    continue
                model_type = _clean_str(row.get("ModelType"))
                mat = _clean_str(row.get("Material"), ND)
                thk = _to_float(row.get("Thickness"))
                mods_txt, has_mod = _extract_modifiers(row, _AREA_MOD_COLS)
                shape_lbl = f"Wall ({model_type})" if model_type else "Wall"
                wall_dims = {"thickness": thk} if (thk is not None and thk > 0) else {}
                sections[name] = SectionProperty(
                    name=name,
                    element_family="Area",
                    shape_or_type=shape_lbl,
                    material=mat,
                    dimensions_summary=f"e={thk * 100:.1f} cm" if thk is not None else ND,
                    thickness_cm=round(thk * 100, 1) if thk is not None else None,
                    modifiers_summary=mods_txt,
                    has_non_default_modifiers=has_mod,
                    area_proptype_raw="Wall",
                    geometry_dims=wall_dims,
                )

        # Deck Property Definitions (losas colaborantes compuestas)
        df_deck = self._safe_table("Deck Property Definitions")
        if not df_deck.empty:
            for _, row in df_deck.iterrows():
                name = _clean_str(row.get("Name"))
                if not name:
                    continue
                deck_type = _clean_str(row.get("DeckType"), "Deck")
                mat_slb = _clean_str(row.get("MaterialSlb"), ND)
                mat_dck = _clean_str(row.get("MaterialDck"))
                sd = _to_float(row.get("SlabDepth"))
                rd = _to_float(row.get("RibDepth"))
                mods_txt, has_mod = _extract_modifiers(row, _AREA_MOD_COLS)
                if sd is not None and rd is not None:
                    tot = (sd + rd) * 100
                    dim_txt = f"e_tot={tot:.1f} cm (losa {sd * 100:.1f} + deck {rd * 100:.1f} cm)"
                    tot_cm = round(tot, 1)
                elif sd is not None:
                    dim_txt = f"losa={sd * 100:.1f} cm"
                    tot_cm = round(sd * 100, 1)
                else:
                    dim_txt = ND
                    tot_cm = None
                sections[name] = SectionProperty(
                    name=name,
                    element_family="Area",
                    shape_or_type=f"Deck ({deck_type})",
                    material=mat_slb,
                    secondary_material=mat_dck,
                    dimensions_summary=dim_txt,
                    thickness_cm=tot_cm,
                    modifiers_summary=mods_txt,
                    has_non_default_modifiers=has_mod,
                    area_proptype_raw="Deck",
                )

        return sections

    # ── 4. Modificadores por objeto (overrides) ───────────────────────
    def _extract_object_modifiers(
        self, table_name: str, spec: Tuple[Tuple[str, str], ...]
    ) -> Dict[str, str]:
        df = self._safe_table(table_name)
        overrides: Dict[str, str] = {}
        if df.empty or "UniqueName" not in df.columns:
            return overrides
        for _, row in df.iterrows():
            uname = _clean_str(row.get("UniqueName"))
            if not uname:
                continue
            mods_txt, has_mod = _extract_modifiers(row, spec)
            if has_mod:
                overrides[uname] = mods_txt
        return overrides

    # ── 5. Pesos opcionales por sección ───────────────────────────────
    def _extract_weights_by_section(self) -> Dict[str, float]:
        df = self._safe_table("Material List by Section Property")
        weights: Dict[str, float] = {}
        if df.empty or "Section" not in df.columns or "Weight" not in df.columns:
            return weights
        for _, row in df.iterrows():
            sec = _clean_str(row.get("Section"))
            w = _to_float(row.get("Weight"))
            if sec and w is not None:
                weights[sec] = weights.get(sec, 0.0) + w
        return weights

    # ── 6. Áreas en planta desde GeometryExtractor (opcional) ─────────
    def _compute_area_plan_areas(self, audit_notes: List[str]) -> Dict[str, float]:
        if self.geometry is None:
            return {}
        try:
            joints = self.geometry.extract_joints()
            areas = self.geometry.extract_areas()
            if joints is None or joints.empty or not areas:
                return {}
            coords_map = {
                str(row["Joint"]): (float(row["X"]), float(row["Y"]))
                for _, row in joints.iterrows()
            }
            out: Dict[str, float] = {}
            for aname, adata in areas.items():
                pts = [coords_map[str(j)] for j in adata.get("joints", []) if str(j) in coords_map]
                a_m2 = _polygon_area_xy(pts)
                if a_m2 is not None:
                    out[str(aname)] = a_m2
            return out
        except Exception as e:
            audit_notes.append(f"No se pudo calcular el área geométrica de losas: {e}")
            return {}

    # ── 7. Consolidación desde asignaciones reales ────────────────────
    def _extract_and_consolidate_assignments(
        self,
        materials_map: Dict[str, MaterialProperty],
        sections_map: Dict[str, SectionProperty],
        frame_overrides: Dict[str, str],
        area_overrides: Dict[str, str],
        weights_by_sec: Dict[str, float],
        area_geom_m2: Dict[str, float],
        audit_notes: List[str],
    ):
        unassigned: List[UnassignedElementRecord] = []
        used_mats: Set[str] = set()
        used_secs: Set[str] = set()

        # key = (category, section_name)
        grp_count: Counter = Counter()
        grp_stories: Dict[Tuple[str, str], Counter] = defaultdict(Counter)
        grp_length: Dict[Tuple[str, str], float] = defaultdict(float)
        grp_has_length: Set[Tuple[str, str]] = set()
        grp_area: Dict[Tuple[str, str], float] = defaultdict(float)
        grp_has_area: Set[Tuple[str, str]] = set()
        grp_override_count: Counter = Counter()

        # story_key = (story, category)
        st_count: Counter = Counter()
        st_secs: Dict[Tuple[str, str], Counter] = defaultdict(Counter)
        st_len: Dict[Tuple[str, str], float] = defaultdict(float)
        st_has_len: Set[Tuple[str, str]] = set()
        st_area: Dict[Tuple[str, str], float] = defaultdict(float)
        st_has_area: Set[Tuple[str, str]] = set()

        # ── A. Frames (Columnas, Vigas, Arriostres) ───────────────────
        df_frames = self._safe_table("Frame Assignments - Summary")
        if df_frames.empty:
            df_frames = self._safe_table("Frame Assignments - Section Properties")
        if df_frames.empty:
            audit_notes.append("No se encontraron asignaciones de barras (Frame Assignments) en el modelo.")
        else:
            for _, row in df_frames.iterrows():
                story = _clean_str(row.get("Story"), ND)
                label = _clean_str(row.get("Label"), ND)
                uname = _clean_str(row.get("UniqueName"), ND)
                ftype = _clean_str(row.get("Type"), "")
                sec_name = _clean_str(row.get("AnalysisSect")) or _clean_str(row.get("SectProp"))
                length = _to_float(row.get("Length"))

                low_t = ftype.lower()
                if "column" in low_t:
                    cat = "Columnas"
                elif "beam" in low_t:
                    cat = "Vigas"
                elif "brace" in low_t:
                    cat = "Arriostres"
                else:
                    cat = "Otros"

                if not sec_name:
                    unassigned.append(UnassignedElementRecord(
                        "Frame", story, label, uname, ftype or ND,
                        "Elemento sin sección asignada",
                    ))
                    continue

                used_secs.add(sec_name)
                sec_obj = sections_map.get(sec_name)
                if sec_obj is None:
                    unassigned.append(UnassignedElementRecord(
                        "Frame", story, label, uname, ftype or ND,
                        f"Sección '{sec_name}' no encontrada en definiciones",
                    ))
                elif sec_obj.material == ND:
                    unassigned.append(UnassignedElementRecord(
                        "Frame", story, label, uname, ftype or ND,
                        f"Sección '{sec_name}' sin material definido",
                    ))
                else:
                    used_mats.add(sec_obj.material)
                    if sec_obj.rebar_material:
                        used_mats.add(sec_obj.rebar_material)

                gkey = (cat, sec_name)
                grp_count[gkey] += 1
                grp_stories[gkey][story] += 1
                if length is not None:
                    grp_length[gkey] += length
                    grp_has_length.add(gkey)
                if uname in frame_overrides:
                    grp_override_count[gkey] += 1

                skey = (story, cat)
                st_count[skey] += 1
                st_secs[skey][sec_name] += 1
                if length is not None:
                    st_len[skey] += length
                    st_has_len.add(skey)

        # ── B. Áreas (Muros/Placas, Losas, Zapatas/Cimentación) ───────
        df_areas = self._safe_table("Area Assignments - Summary")
        if df_areas.empty:
            df_areas = self._safe_table("Area Assignments - Section Properties")
        openings_count = 0
        if df_areas.empty:
            audit_notes.append("No se encontraron asignaciones de áreas (Area Assignments) en el modelo.")
        else:
            for _, row in df_areas.iterrows():
                story = _clean_str(row.get("Story"), ND)
                label = _clean_str(row.get("Label"), ND)
                uname = _clean_str(row.get("UniqueName"), ND)
                prop_type = _clean_str(row.get("PropType"), "")
                sec_name = _clean_str(row.get("SectProp"))

                if prop_type.lower() == "opening":
                    openings_count += 1
                    continue

                sec_obj = sections_map.get(sec_name) if sec_name else None
                raw_pt = (sec_obj.area_proptype_raw if sec_obj else "") or prop_type
                low_pt = raw_pt.lower()

                if "wall" in low_pt:
                    cat = "Muros / Placas"
                elif low_pt in _FOOTING_PROPTYPES:
                    cat = "Zapatas / Cimentación"
                elif low_pt in ("slab", "deck", "floor", "ribbed", "waffle"):
                    cat = "Losas"
                else:
                    cat = "Otros"

                if not sec_name:
                    unassigned.append(UnassignedElementRecord(
                        "Area", story, label, uname, prop_type or ND,
                        "Área sin propiedad/sección asignada",
                    ))
                    continue

                used_secs.add(sec_name)
                if sec_obj is None:
                    unassigned.append(UnassignedElementRecord(
                        "Area", story, label, uname, prop_type or ND,
                        f"Propiedad '{sec_name}' no encontrada en definiciones",
                    ))
                elif sec_obj.material == ND:
                    unassigned.append(UnassignedElementRecord(
                        "Area", story, label, uname, prop_type or ND,
                        f"Propiedad '{sec_name}' sin material definido",
                    ))
                else:
                    used_mats.add(sec_obj.material)
                    if sec_obj.secondary_material:
                        used_mats.add(sec_obj.secondary_material)

                a_m2 = area_geom_m2.get(uname)
                gkey = (cat, sec_name)
                grp_count[gkey] += 1
                grp_stories[gkey][story] += 1
                if a_m2 is not None:
                    grp_area[gkey] += a_m2
                    grp_has_area.add(gkey)
                if uname in area_overrides:
                    grp_override_count[gkey] += 1

                skey = (story, cat)
                st_count[skey] += 1
                st_secs[skey][sec_name] += 1
                if a_m2 is not None:
                    st_area[skey] += a_m2
                    st_has_area.add(skey)

        if openings_count > 0:
            audit_notes.append(
                f"Se excluyeron {openings_count} objeto(s) de tipo abertura ('Opening') del metrado de elementos resistentes."
            )

        # ── Construir lista consolidada de grupos ─────────────────────
        cat_rank = {c: i for i, c in enumerate(CATEGORY_ORDER)}
        element_groups: List[ElementGroupSummary] = []
        summary_counts: Dict[str, int] = defaultdict(int)

        for gkey, count in sorted(grp_count.items(), key=lambda kv: (cat_rank.get(kv[0][0], 99), kv[0][1])):
            cat, sec_name = gkey
            summary_counts[cat] += count
            sec_obj = sections_map.get(sec_name)
            mat_name = sec_obj.material if sec_obj else ND
            sec_mat = sec_obj.secondary_material if sec_obj else ""
            mat_disp = f"{mat_name} / {sec_mat}" if sec_mat else mat_name

            mat_obj = materials_map.get(mat_name)
            strength_txt = mat_obj.strength_brief() if mat_obj else ND
            if sec_mat and sec_mat in materials_map:
                s_brief = materials_map[sec_mat].strength_brief()
                if s_brief != ND:
                    strength_txt = f"{strength_txt}; {s_brief}" if strength_txt != ND else s_brief

            mods_txt = sec_obj.modifiers_summary if sec_obj else ND
            ov_n = grp_override_count.get(gkey, 0)
            if ov_n > 0:
                mods_txt = f"{mods_txt} (+{ov_n} elem. c/override)" if mods_txt != ND else f"{ov_n} elem. c/override"

            stories_list = sorted(grp_stories[gkey].keys())
            stories_txt = ", ".join(stories_list) if stories_list else ND

            element_groups.append(ElementGroupSummary(
                category=cat,
                section_name=sec_name,
                shape_or_type=sec_obj.shape_or_type if sec_obj else ND,
                dimensions=sec_obj.dimensions_summary if sec_obj else ND,
                material=mat_disp,
                strength_summary=strength_txt,
                cover_summary=sec_obj.cover_summary if sec_obj else ND,
                modifiers_summary=mods_txt,
                count=count,
                stories_summary=stories_txt,
                total_length_m=round(grp_length[gkey], 2) if gkey in grp_has_length else None,
                total_area_m2=round(grp_area[gkey], 2) if gkey in grp_has_area else None,
                total_weight_ton=round(weights_by_sec[sec_name], 3) if sec_name in weights_by_sec else None,
                geometry_dims=dict(sec_obj.geometry_dims) if sec_obj and sec_obj.geometry_dims else {},
            ))

        # Notas por categorías no presentes en el modelo
        absent = [c for c in ("Muros / Placas", "Arriostres", "Zapatas / Cimentación") if summary_counts.get(c, 0) == 0]
        if absent:
            audit_notes.append(
                f"Categorías sin elementos asignados en el modelo: {', '.join(absent)}."
            )

        # Trazabilidad de modificadores distintos de 1.00 (ya que la columna se retiró de tablas 3.3)
        mod_notes = [
            f"{g.section_name} ({g.modifiers_summary})"
            for g in element_groups
            if g.modifiers_summary not in (ND, "Sin reducción (1.00)")
        ]
        if mod_notes:
            sample = ", ".join(mod_notes[:8])
            extra = f" (+{len(mod_notes) - 8} más)" if len(mod_notes) > 8 else ""
            audit_notes.append(
                f"Secciones/elementos con modificadores de rigidez distintos de 1.00: {sample}{extra}."
            )

        # ── Construir consolidado por piso / nivel ────────────────────
        story_breakdown: List[dict] = []
        for skey in sorted(st_count.keys(), key=lambda k: (k[0], cat_rank.get(k[1], 99)), reverse=False):
            story, cat = skey
            secs_formatted = ", ".join(f"{s} ({n})" for s, n in sorted(st_secs[skey].items()))
            metric_txt = ND
            if skey in st_has_len:
                metric_txt = f"{st_len[skey]:.2f} m"
            elif skey in st_has_area:
                metric_txt = f"{st_area[skey]:.2f} m²"
            story_breakdown.append({
                "Piso / Nivel": story,
                "Categoría": cat,
                "Cant.": st_count[skey],
                "Secciones Asignadas": secs_formatted,
            })

        return (
            element_groups,
            story_breakdown,
            unassigned,
            dict(summary_counts),
            used_mats,
            used_secs,
        )

    # ── Constructores de DataFrames listos para tabla ─────────────────
    @staticmethod
    def _build_materials_df(materials: List[MaterialProperty]) -> pd.DataFrame:
        used_only = [m for m in materials if m.is_used]
        if not used_only:
            return pd.DataFrame()
        rows = []
        for m in used_only:
            rows.append({
                "Material": m.name,
                "Tipo": m.mat_type,
                "Grado": m.grade,
                "f'c (kgf/cm²)": _fmt_num(m.fc_kg_cm2, 1),
                "fy (kgf/cm²)": _fmt_num(m.fy_kg_cm2, 1),
                "E (kgf/cm²)": _fmt_num(m.e_kg_cm2, 0),
                "γ (tonf/m³)": _fmt_num(m.unit_weight_ton_m3, 3),
                "ν": _fmt_num(m.poisson, 2),
            })
        return pd.DataFrame(rows)

    @staticmethod
    def _build_sections_overview_df(groups: List[ElementGroupSummary]) -> pd.DataFrame:
        """
        Tabla resumen deduplicada de Secciones / Cortes del Modelo para
        Columnas, Vigas y Muros / Placas (solo incluye categorías presentes).
        Clave de deduplicación: (Categoría, Sección / Corte).
        """
        target_order = ("Columnas", "Vigas", "Muros / Placas")
        rank = {c: i for i, c in enumerate(target_order)}
        seen: Set[Tuple[str, str]] = set()
        rows: List[dict] = []

        ordered = sorted(
            (g for g in groups if g.category in rank),
            key=lambda g: (rank[g.category], str(g.section_name).lower()),
        )
        for g in ordered:
            dedup_key = (g.category, g.section_name)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            mat_val = g.material if g.material and g.material != ND else ""
            str_val = g.strength_summary if g.strength_summary and g.strength_summary != ND else ""
            if mat_val and str_val:
                mat_res = f"{mat_val} ({str_val})"
            elif mat_val:
                mat_res = mat_val
            elif str_val:
                mat_res = str_val
            else:
                mat_res = ND

            stories_val = g.stories_summary if g.stories_summary and g.stories_summary != ND else ND
            presence = f"{stories_val} ({g.count} elem.)" if stories_val != ND else f"{g.count} elem."

            rows.append({
                "Categoría": g.category,
                "Sección / Corte": g.section_name or ND,
                "Forma": g.shape_or_type or ND,
                "Dimensiones": g.dimensions or ND,
                "Material / Resistencia": mat_res,
                "Niveles / Presencia": presence,
            })
        return pd.DataFrame(rows)

    @staticmethod
    def _build_category_length_notes(groups: List[ElementGroupSummary]) -> Dict[str, str]:
        """Genera nota al pie con la longitud total acumulada por categoría de barras."""
        by_cat_len: Dict[str, float] = defaultdict(float)
        by_cat_has: Set[str] = set()
        by_cat_cnt: Counter = Counter()
        for g in groups:
            if g.category in ("Muros / Placas", "Losas", "Zapatas / Cimentación"):
                continue
            by_cat_cnt[g.category] += g.count
            if g.total_length_m is not None:
                by_cat_len[g.category] += g.total_length_m
                by_cat_has.add(g.category)

        notes: Dict[str, str] = {}
        for cat in CATEGORY_ORDER:
            if cat in by_cat_has:
                notes[cat] = (
                    f"Longitud acumulada total de {cat.lower()} en el modelo: "
                    f"{by_cat_len[cat]:.2f} m ({by_cat_cnt[cat]} elemento(s))."
                )
        return notes

    @staticmethod
    def _combine_material_strength(material: str, strength: str) -> str:
        """Unifica Material y Resistencia sin duplicar el valor numérico si ya figura en el nombre."""
        mat = str(material or "").strip()
        st = str(strength or "").strip()
        has_mat = bool(mat and mat != ND)
        has_st = bool(st and st != ND)
        if not has_mat and not has_st:
            return ND
        if has_mat and not has_st:
            return mat
        if has_st and not has_mat:
            return st
        # Detectar si el nombre del material ya expresa la resistencia numérica (ej. "CONC. f'c=210kg/cm2")
        m_low = mat.lower()
        nums = re.findall(r"\d+(?:\.\d+)?", st)
        if nums:
            n_int = nums[0].split(".")[0]
            if n_int in m_low and any(tok in m_low for tok in ("f'c", "fc", "fy", "kg/cm", "kgf/cm")):
                return mat
        return f"{mat} ({st})"

    @staticmethod
    def _build_elements_by_category_dfs(groups: List[ElementGroupSummary]) -> Dict[str, pd.DataFrame]:
        by_cat: Dict[str, List[ElementGroupSummary]] = defaultdict(list)
        for g in groups:
            by_cat[g.category].append(g)

        out: Dict[str, pd.DataFrame] = {}
        for cat in CATEGORY_ORDER:
            items = by_cat.get(cat, [])
            if not items:
                continue
            is_area = cat in ("Muros / Placas", "Losas", "Zapatas / Cimentación")
            rows = []
            for g in items:
                row = {
                    "Sección": g.section_name,
                    "Tipo / Forma": g.shape_or_type,
                    "Dimensiones": g.dimensions,
                    "Material - Resistencia": StructuralElementsExtractor._combine_material_strength(
                        g.material, g.strength_summary
                    ),
                }
                if not is_area:
                    row["Recubr."] = g.cover_summary
                row["Cant."] = g.count
                if is_area:
                    row["Área (m²)"] = _fmt_num(g.total_area_m2, 2)
                row["Peso (tonf)"] = _fmt_num(g.total_weight_ton, 2)
                row["Pisos"] = g.stories_summary
                rows.append(row)
            out[cat] = pd.DataFrame(rows)
        return out

    @staticmethod
    def _build_story_summary_df(story_breakdown: List[dict]) -> pd.DataFrame:
        if not story_breakdown:
            return pd.DataFrame()
        return pd.DataFrame(story_breakdown)

    @staticmethod
    def _build_unassigned_df(unassigned: List[UnassignedElementRecord]) -> pd.DataFrame:
        if not unassigned:
            return pd.DataFrame()
        return pd.DataFrame([
            {
                "Clase": u.object_kind,
                "Piso": u.story,
                "Label": u.label,
                "UniqueName": u.unique_name,
                "Tipo": u.element_type,
                "Observación": u.issue,
            }
            for u in unassigned
        ])
