"""
# plan_irregularities.py
Verificación de irregularidades geométricas en planta según NTE E.030-2026:
  - Esquinas Entrantes (Tabla N°12, Ip3)
  - Discontinuidad del Diafragma (Tabla N°12, Ip4)

Requiere: pip install shapely
"""
import re

import numpy as np
import pandas as pd

try:
    from shapely.geometry import Polygon, MultiPolygon, LineString, Point
    from shapely.ops import unary_union
    HAS_SHAPELY = True
except ImportError:
    HAS_SHAPELY = False
    print("[WARN] shapely no instalado. Instalar con: pip install shapely")


_BASEMENT_PATTERN = re.compile(
    r"(s[oó]tano|basement|subsuelo|nivel\s*-|^s\d+$|^ss\d*$)",
    re.IGNORECASE,
)


def is_basement_story(story_name, stories_elev=None):
    """Detecta si un nivel corresponde a un sótano por nombre o elevación <= 0."""
    name = str(story_name).strip()
    if _BASEMENT_PATTERN.search(name):
        return True
    if stories_elev and name in stories_elev:
        try:
            if float(stories_elev[name]) <= 0:
                return True
        except (TypeError, ValueError):
            pass
    return False


# =====================================================================
#  UTILIDADES GEOMÉTRICAS
# =====================================================================

def build_perimeter_from_frames(joints_df, frames_df):
    """
    Construye el polígono perimetral de una planta a partir de los
    joints y frames horizontales.

    Parameters
    ----------
    joints_df : DataFrame con [Joint, X, Y, Z]
    frames_df : DataFrame con [Frame, JointI, JointJ]

    Returns
    -------
    shapely.Polygon o None
    """
    if not HAS_SHAPELY:
        return None

    if joints_df.empty or frames_df.empty:
        return None

    # Crear diccionario de coordenadas
    coords = {
        row["Joint"]: (row["X"], row["Y"])
        for _, row in joints_df.iterrows()
    }

    # Crear líneas a partir de frames
    lines = []
    for _, row in frames_df.iterrows():
        ji, jj = str(row["JointI"]), str(row["JointJ"])
        if ji in coords and jj in coords:
            p1, p2 = coords[ji], coords[jj]
            if p1 != p2:
                lines.append(LineString([p1, p2]))

    if not lines:
        return None

    # Unir todas las líneas y extraer el polígono
    try:
        merged = unary_union(lines)
        # polygonize creates one polygon per closed cell in the frame grid
        from shapely.ops import polygonize
        polygons = list(polygonize(merged))
        if polygons:
            # Union ALL cells to get the full building envelope
            full_envelope = unary_union(polygons)
            # Clean up with small buffer
            full_envelope = full_envelope.buffer(0.05).buffer(-0.05)
            if isinstance(full_envelope, MultiPolygon):
                full_envelope = max(full_envelope.geoms, key=lambda g: g.area)
            if isinstance(full_envelope, Polygon) and full_envelope.area > 0:
                return full_envelope
    except Exception:
        pass

    # Fallback: convex hull de los puntos usados en frames
    try:
        used_joints = set()
        for _, row in frames_df.iterrows():
            used_joints.add(str(row["JointI"]))
            used_joints.add(str(row["JointJ"]))

        points = [coords[j] for j in used_joints if j in coords]
        if len(points) >= 3:
            from shapely.geometry import MultiPoint
            hull = MultiPoint(points).convex_hull
            if isinstance(hull, Polygon):
                return hull
    except Exception:
        pass

    return None


def build_perimeter_from_areas(floor_areas, joints_df):
    """
    Construye el polígono perimetral uniendo todas las áreas (losas) del piso.

    Parameters
    ----------
    floor_areas : dict {AreaName: {'coords': [(x,y), ...]}}
    joints_df : DataFrame (no se usa directamente, pero sirve de fallback)

    Returns
    -------
    shapely.Polygon o None
    """
    if not HAS_SHAPELY or not floor_areas:
        return None

    polygons = []
    for aname, adata in floor_areas.items():
        pts = adata.get("coords", [])
        if len(pts) >= 3:
            try:
                poly = Polygon(pts)
                if poly.is_valid and poly.area > 0:
                    polygons.append(poly)
            except Exception:
                pass

    if not polygons:
        return None

    # Union all slabs to get actual building outline
    try:
        merged = unary_union(polygons)
        # Small buffer to merge slabs sharing edges
        merged = merged.buffer(0.05).buffer(-0.05)
        if isinstance(merged, Polygon):
            return merged
        elif isinstance(merged, MultiPolygon):
            return max(merged.geoms, key=lambda p: p.area)
    except Exception:
        pass

    return None


def get_bounding_box(polygon):
    """Retorna (Lx, Ly, xmin, ymin, xmax, ymax) del bounding box."""
    if polygon is None:
        return None
    bounds = polygon.bounds  # (minx, miny, maxx, maxy)
    lx = bounds[2] - bounds[0]
    ly = bounds[3] - bounds[1]
    return lx, ly, bounds[0], bounds[1], bounds[2], bounds[3]


# =====================================================================
#  1. ESQUINAS ENTRANTES (Tabla N°12, Ip3)
#     Factor: 0.90
#     Criterio: dimensiones del entrante > 20% en AMBAS direcciones
# =====================================================================

def _find_concave_vertices(polygon):
    """
    Detecta vértices cóncavos (esquinas entrantes) de un polígono.

    Returns
    -------
    list of dict: [{'point': (x,y), 'index': int, 'angle': float}]
    """
    if polygon is None:
        return []

    coords = list(polygon.exterior.coords)
    n = len(coords) - 1  # El último punto == el primero (cerrado)

    concave = []
    for i in range(n):
        p_prev = np.array(coords[(i - 1) % n])
        p_curr = np.array(coords[i])
        p_next = np.array(coords[(i + 1) % n])

        v1 = p_curr - p_prev
        v2 = p_next - p_curr

        # Producto cruzado (z-component)
        cross = v1[0] * v2[1] - v1[1] * v2[0]

        # Para polígono en sentido antihorario:
        #   cross < 0 → vértice cóncavo (esquina entrante)
        # Para sentido horario: cross > 0
        # Usamos la orientación del polígono para decidir
        if not polygon.exterior.is_ccw:
            cross = -cross

        if cross < -1e-8:  # Cóncavo
            angle = np.degrees(np.arctan2(abs(cross),
                                          np.dot(v1, v2)))
            concave.append({
                "point": (coords[i][0], coords[i][1]),
                "index": i,
                "angle": angle,
            })

    return concave


def _measure_reentrant_depths(polygon):
    """
    Mide las esquinas entrantes como regiones entre el convex hull y el contorno exterior.
    Los huecos interiores (patios, ductos) no son esquinas entrantes: se evalúan como
    discontinuidad del diafragma.

    Returns
    -------
    (dx, dy, regions)
        dx, dy : dimensiones del entrante que gobierna, es decir, el que tiene mayor
                 min(dx/Lx, dy/Ly). La norma exige que el MISMO entrante supere el 20 %
                 en ambas direcciones.
        regions : list of Polygon — regiones de esquinas entrantes
    """
    if polygon is None:
        return (0, 0, [])

    outline = Polygon(polygon.exterior)
    diff = outline.convex_hull.difference(outline)
    regions = [g for g in getattr(diff, "geoms", [diff])
               if isinstance(g, Polygon) and g.area > 1e-6]
    if not regions:
        return (0, 0, [])

    lx, ly = get_bounding_box(outline)[:2]
    sizes = [(b[2] - b[0], b[3] - b[1]) for b in (r.bounds for r in regions)]
    dx, dy = max(sizes, key=lambda d: (min(d[0] / lx, d[1] / ly), d[0] * d[1]))
    return (dx, dy, regions)


def check_reentrant_corners(perimeter_polygon):
    """
    Verifica la irregularidad por Esquinas Entrantes (E.030 Tabla N°12).

    Criterio: Las dimensiones de la esquina entrante superan el 20%
    de la dimensión total en planta en AMBAS direcciones.

    Método: Calcula la diferencia entre el convex hull y el polígono
    real. Cada región de diferencia es una esquina entrante cuyas
    dimensiones se miden con su bounding box.

    Parameters
    ----------
    perimeter_polygon : shapely.Polygon
        Polígono del perímetro del piso.

    Returns
    -------
    dict con:
        'has_irregularity': bool
        'Lx_total': float   — dimensión total en X
        'Ly_total': float   — dimensión total en Y
        'max_dx': float     — máxima profundidad en X de esquina entrante
        'max_dy': float     — máxima profundidad en Y de esquina entrante
        'ratio_x': float    — max_dx / Lx_total
        'ratio_y': float    — max_dy / Ly_total
        'concave_vertices': list  — vértices cóncavos detectados
        'limit': float      — 0.20 (20%)
    """
    if perimeter_polygon is None:
        return {"has_irregularity": False, "error": "Sin polígono perimetral"}

    bbox = get_bounding_box(perimeter_polygon)
    if bbox is None:
        return {"has_irregularity": False, "error": "Sin bounding box"}

    lx, ly = bbox[0], bbox[1]
    concave = _find_concave_vertices(perimeter_polygon)

    # Entrante que gobierna (ambas dimensiones del mismo entrante)
    max_dx, max_dy, regions = _measure_reentrant_depths(perimeter_polygon)

    # Asociar profundidades a vértices cóncavos
    for v in concave:
        v["depth_x"] = max_dx
        v["depth_y"] = max_dy

    ratio_x = max_dx / lx if lx > 0 else 0
    ratio_y = max_dy / ly if ly > 0 else 0

    # Irregular si AMBAS ratios superan 20%
    has_irreg = (ratio_x > 0.20) and (ratio_y > 0.20)

    return {
        "has_irregularity": has_irreg,
        "Lx_total": lx,
        "Ly_total": ly,
        "max_dx": max_dx,
        "max_dy": max_dy,
        "ratio_x": ratio_x,
        "ratio_y": ratio_y,
        "concave_vertices": concave,
        "limit": 0.20,
    }


# =====================================================================
#  2. DISCONTINUIDAD DEL DIAFRAGMA (Tabla N°12, Ip4)
#     Factor: 0.85
#     Criterio: aberturas > 50% del área bruta del diafragma
# =====================================================================

def min_net_section_ratio(perimeter_polygon, slab_union, min_strip=0.05):
    """
    Menor relación (longitud neta de losa / dimensión total en planta) entre las secciones
    transversales del diafragma en X e Y. Se evalúa a media distancia entre vértices
    consecutivos y se ignoran franjas menores que `min_strip` de la dimensión total.
    """
    xmin, ymin, xmax, ymax = perimeter_polygon.bounds
    outline = unary_union([perimeter_polygon.boundary, slab_union.boundary])
    pts = [c for g in getattr(outline, "geoms", [outline]) for c in g.coords]
    ratios = []
    for axis, lo, hi, tlo, thi in ((0, xmin, xmax, ymin, ymax), (1, ymin, ymax, xmin, xmax)):
        cuts = sorted({round(p[axis], 3) for p in pts} | {lo, hi})
        for a, b in zip(cuts, cuts[1:]):
            if (b - a) < min_strip * (hi - lo):
                continue
            c = (a + b) / 2
            line = LineString([(c, tlo), (c, thi)] if axis == 0 else [(tlo, c), (thi, c)])
            ratios.append(line.intersection(slab_union).length / (thi - tlo))
    return min(ratios) if ratios else None


def check_diaphragm_discontinuity(perimeter_polygon, slab_polygons):
    """
    Verifica la irregularidad por Discontinuidad del Diafragma (E.030 Tabla N°12).

    Criterio: Aberturas mayores al 50% del área bruta del diafragma.

    Parameters
    ----------
    perimeter_polygon : shapely.Polygon
        Polígono envolvente del piso (contorno exterior).
    slab_polygons : list of shapely.Polygon
        Lista de polígonos de las losas que cubren el diafragma.

    Returns
    -------
    dict con:
        'has_irregularity': bool
        'gross_area': float    — área bruta del envolvente
        'slab_area': float     — área total de losas
        'opening_area': float  — área de aberturas
        'ratio': float         — opening_area / gross_area
        'limit': float         — 0.50 (50%)
    """
    if perimeter_polygon is None:
        return {"has_irregularity": False, "error": "Sin polígono perimetral"}

    gross_area = perimeter_polygon.area

    if not slab_polygons or gross_area <= 0:
        return {
            "has_irregularity": False,
            "gross_area": gross_area,
            "slab_area": 0,
            "opening_area": gross_area,
            "ratio": 1.0 if gross_area > 0 else 0,
            "limit": 0.50,
            "no_data": True,
        }

    # Unir todas las losas
    try:
        valid_slabs = [p for p in slab_polygons
                       if isinstance(p, Polygon) and p.is_valid and p.area > 0]
        if not valid_slabs:
            return {
                "has_irregularity": False,
                "gross_area": gross_area,
                "slab_area": 0,
                "opening_area": gross_area,
                "ratio": 1.0,
                "limit": 0.50,
                "no_data": True,
            }

        slab_union = unary_union(valid_slabs)
        slab_area = slab_union.area

        # La abertura es la diferencia entre el envolvente y las losas
        # Pero limitamos al área dentro del envolvente
        slab_within = perimeter_polygon.intersection(slab_union)
        slab_area_within = slab_within.area

        opening_area = gross_area - slab_area_within
        ratio = opening_area / gross_area if gross_area > 0 else 0

        has_irreg = ratio > 0.50

        return {
            "has_irregularity": has_irreg,
            "gross_area": gross_area,
            "slab_area": slab_area_within,
            "opening_area": opening_area,
            "ratio": ratio,
            "limit": 0.50,
            "net_section_ratio": min_net_section_ratio(perimeter_polygon, slab_within),
        }

    except Exception as e:
        print(f"   [ERROR] Error calculando discontinuidad: {e}")
        return {"has_irregularity": False, "error": str(e)}


# =====================================================================
#  VERIFICACIÓN COMPLETA POR PISO
# =====================================================================

def check_plan_irregularities_for_floor(floor_geometry):
    """
    Ejecuta todas las verificaciones de irregularidades en planta
    para un piso dado.

    Parameters
    ----------
    floor_geometry : dict
        Salida de GeometryExtractor.get_floor_geometry()

    Returns
    -------
    dict con:
        'story': str
        'perimeter': shapely.Polygon o None
        'reentrant': dict (resultado de check_reentrant_corners)
        'diaphragm': dict (resultado de check_diaphragm_discontinuity)
    """
    if not HAS_SHAPELY:
        return {
            "story": floor_geometry.get("story", ""),
            "error": "shapely no instalado",
            "reentrant": {"has_irregularity": False},
            "diaphragm": {"has_irregularity": False},
        }

    joints = floor_geometry["joints"]
    frames = floor_geometry["frames"]
    areas = floor_geometry.get("areas", {})
    story = floor_geometry.get("story", "")

    # 1. Construir polígono perimetral estructural
    #    Prioridad: frames (grilla completa, incluye zonas con viga sin losa)
    #    Fallback:  áreas (solo losas)
    perimeter_from_areas = build_perimeter_from_areas(areas, joints)
    perimeter_from_frames = build_perimeter_from_frames(joints, frames)

    # Use the LARGEST perimeter as the structural envelope
    # (frames capture beam-enclosed areas without slabs)
    perimeter = None
    if perimeter_from_frames is not None and perimeter_from_areas is not None:
        if perimeter_from_frames.area > perimeter_from_areas.area * 1.01:
            # Frames define a larger area → use union to get full envelope
            try:
                combined = unary_union([perimeter_from_frames, perimeter_from_areas])
                combined = combined.buffer(0.05).buffer(-0.05)
                if isinstance(combined, MultiPolygon):
                    combined = max(combined.geoms, key=lambda g: g.area)
                if combined.is_valid and combined.area > 0:
                    perimeter = combined
                else:
                    perimeter = perimeter_from_frames
            except Exception:
                perimeter = perimeter_from_frames
        else:
            perimeter = perimeter_from_areas
    else:
        perimeter = perimeter_from_frames or perimeter_from_areas

    if perimeter is None:
        return {
            "story": story,
            "error": "No se pudo construir polígono perimetral",
            "reentrant": {"has_irregularity": False},
            "diaphragm": {"has_irregularity": False},
        }

    # 2. Esquinas Entrantes (uses structural perimeter)
    reentrant = check_reentrant_corners(perimeter)

    # 3. Discontinuidad del Diafragma
    slab_polys = []
    for aname, adata in areas.items():
        pts = adata.get("coords", [])
        if len(pts) >= 3:
            try:
                p = Polygon(pts)
                if not p.is_valid:
                    p = p.buffer(0)  # fix self-intersections
                if p.is_valid and p.area > 0:
                    slab_polys.append(p)
            except Exception:
                pass

    # Direct Shapely approach: use structural perimeter as gross envelope,
    # compute openings as perimeter.difference(slab_union).
    slab_union = None
    opening_polygons = []

    if slab_polys:
        try:
            slab_union = unary_union(slab_polys)
            # Small buffer to merge slabs sharing edges
            slab_union = slab_union.buffer(0.05).buffer(-0.05)

            # Compute openings = gross envelope minus slabs
            if perimeter is not None:
                diff = perimeter.difference(slab_union)
                if not diff.is_empty:
                    # Extract individual opening polygons
                    from shapely.geometry import GeometryCollection
                    if isinstance(diff, Polygon):
                        if diff.area > 0.01:  # ignore slivers
                            opening_polygons.append(diff)
                    elif isinstance(diff, (MultiPolygon, GeometryCollection)):
                        for g in diff.geoms:
                            if isinstance(g, Polygon) and g.area > 0.01:
                                opening_polygons.append(g)
        except Exception as e:
            print(f"   [WARN] Error computing openings: {e}")

    diaphragm = check_diaphragm_discontinuity(perimeter, slab_polys)

    return {
        "story": story,
        "perimeter": perimeter,
        "slab_union": slab_union,
        "opening_polygons": opening_polygons,
        "reentrant": reentrant,
        "diaphragm": diaphragm,
    }


def run_plan_irregularities(geometry_extractor):
    """
    Ejecuta la verificación de irregularidades en planta para TODOS los pisos
    y retorna un resumen consolidado.

    Parameters
    ----------
    geometry_extractor : GeometryExtractor

    Returns
    -------
    dict con:
        'per_story': {story_name: result_dict}
        'esquinas_entrantes': {
            'has_irregularity': bool (True si ALGÚN piso es irregular),
            'df': DataFrame resumen
        }
        'discontinuidad_diafragma': {
            'has_irregularity': bool,
            'df': DataFrame resumen
        }
    """
    stories = geometry_extractor.extract_stories()
    if not stories:
        return {
            "per_story": {},
            "esquinas_entrantes": {"has_irregularity": False,
                                    "df": pd.DataFrame()},
            "discontinuidad_diafragma": {"has_irregularity": False,
                                          "df": pd.DataFrame()},
        }

    per_story = {}
    rows_esquinas = []
    rows_diafragma = []
    any_reentrant = False
    any_diaphragm = False
    review_stories = []

    for story_name in stories:
        print(f"\n[PLAN_IRREG] Analizando piso: {story_name}")
        floor_geom = geometry_extractor.get_floor_geometry(story_name)
        if floor_geom is None:
            continue

        result = check_plan_irregularities_for_floor(floor_geom)
        per_story[story_name] = result

        # Esquinas Entrantes
        re = result.get("reentrant", {})
        has_re = re.get("has_irregularity", False)
        if has_re:
            any_reentrant = True
        rows_esquinas.append({
            "Story": story_name,
            "Lx (m)": f"{re.get('Lx_total', 0):.2f}",
            "Ly (m)": f"{re.get('Ly_total', 0):.2f}",
            "dx (m)": f"{re.get('max_dx', 0):.2f}",
            "dy (m)": f"{re.get('max_dy', 0):.2f}",
            "dx/Lx": f"{re.get('ratio_x', 0):.3f}",
            "dy/Ly": f"{re.get('ratio_y', 0):.3f}",
            "Verificación": "NO CUMPLE" if has_re else "CUMPLE",
        })

        # Discontinuidad del Diafragma
        di = result.get("diaphragm", {})
        has_di = di.get("has_irregularity", False)
        if has_di:
            any_diaphragm = True
        net = di.get("net_section_ratio")
        if di.get("no_data") or di.get("error"):
            verif_di = "SIN DATOS"
        elif has_di:
            verif_di = "NO CUMPLE"
        elif net is not None and net < 0.50:
            verif_di = "REVISAR"  # Sección neta < 50 % de la dimensión total: criterio del ingeniero
            review_stories.append(story_name)
        else:
            verif_di = "CUMPLE"
        rows_diafragma.append({
            "Story": story_name,
            "Área Bruta (m²)": f"{di.get('gross_area', 0):.2f}",
            "Área Losas (m²)": f"{di.get('slab_area', 0):.2f}",
            "Aberturas (m²)": f"{di.get('opening_area', 0):.2f}",
            "Ratio": f"{di.get('ratio', 0):.3f}",
            "Sección neta mín.": f"{net:.2f}" if net is not None else "-",
            "Verificación": verif_di,
        })

    return {
        "per_story": per_story,
        "esquinas_entrantes": {
            "has_irregularity": any_reentrant,
            "df": pd.DataFrame(rows_esquinas),
            "type": "Esquinas Entrantes",
        },
        "discontinuidad_diafragma": {
            "has_irregularity": any_diaphragm,
            "df": pd.DataFrame(rows_diafragma),
            "no_data": bool(rows_diafragma) and all(r["Verificación"] == "SIN DATOS" for r in rows_diafragma),
            "review_stories": review_stories,
            "type": "Discontinuidad del Diafragma",
        },
        "geometria_vertical": check_vertical_geometric_irregularity(
            per_story, list(stories.keys()),
            basements={s for s in stories if is_basement_story(s, stories)},
        ),
    }


def check_vertical_geometric_irregularity(per_story, story_order, basements=()):
    """
    Verifica la Irregularidad Geometrica Vertical (NTE E.030,
    Tabla N 11):

    Es irregular cuando la dimension en planta de la estructura
    resistente a cargas laterales es mayor que 1.30 veces la
    correspondiente dimension en un piso adyacente.
    No aplica en azoteas ni en sotanos.

    Parameters
    ----------
    per_story : dict  {story_name: result_dict con 'perimeter'}
    story_order : list  nombres de pisos de ARRIBA hacia ABAJO
    basements : niveles de sótano, excluidos de la comparación

    Returns
    -------
    dict con 'has_irregularity', 'df', 'dimensions', 'type'
    """
    RATIO_LIMIT = 1.30

    # 1. Calcular dimensiones Lx, Ly por piso (del bounding box del perimetro)
    dimensions = {}  # {story: (Lx, Ly)}
    for sname in story_order:
        res = per_story.get(sname, {})
        peri = res.get("perimeter")
        if peri is not None and hasattr(peri, "bounds"):
            minx, miny, maxx, maxy = peri.bounds
            lx = maxx - minx
            ly = maxy - miny
            dimensions[sname] = (lx, ly)
        else:
            dimensions[sname] = (0.0, 0.0)

    # 2. Comparar pisos adyacentes (de arriba a abajo)
    #    story_order = [Story6, Story5, ..., Story1]
    #    Excluir azotea (primer piso = techo) de la comparacion
    rows = []
    any_irreg = False

    for i, sname in enumerate(story_order):
        lx_i, ly_i = dimensions.get(sname, (0, 0))

        # Piso adyacente inferior
        if i + 1 < len(story_order):
            adj_name = story_order[i + 1]
            lx_adj, ly_adj = dimensions.get(adj_name, (0, 0))
        else:
            adj_name = "-"
            lx_adj, ly_adj = lx_i, ly_i  # Base: sin comparacion

        # Calcular ratios (bidireccional: el mayor / el menor)
        # La norma dice "mayor que 1.3 veces la correspondiente dimension
        # en un piso adyacente", por lo tanto se compara en ambas direcciones.
        if lx_adj > 0 and lx_i > 0:
            ratio_x = max(lx_i, lx_adj) / min(lx_i, lx_adj)
        else:
            ratio_x = 1.0
        if ly_adj > 0 and ly_i > 0:
            ratio_y = max(ly_i, ly_adj) / min(ly_i, ly_adj)
        else:
            ratio_y = 1.0
        max_ratio = max(ratio_x, ratio_y)

        # Verificar (excluir azotea = primer piso en la lista, y base)
        is_rooftop = (i == 0)
        is_last = (i == len(story_order) - 1)
        is_basement = sname in basements
        exempt = is_rooftop or is_last or is_basement or adj_name in basements

        if not exempt and max_ratio > RATIO_LIMIT:
            has_irreg = True
            any_irreg = True
        else:
            has_irreg = False

        verif = "CUMPLE"
        if exempt:
            verif = "EXCLUIDO" if (is_rooftop or is_basement) else "CUMPLE"
        elif has_irreg:
            verif = "NO CUMPLE"

        rows.append({
            "Story": sname,
            "Lx (m)": f"{lx_i:.2f}",
            "Ly (m)": f"{ly_i:.2f}",
            "Adj.": adj_name,
            "Lx adj (m)": f"{lx_adj:.2f}",
            "Ly adj (m)": f"{ly_adj:.2f}",
            "Ratio X": f"{ratio_x:.3f}",
            "Ratio Y": f"{ratio_y:.3f}",
            "Verif.": verif,
        })

    return {
        "has_irregularity": any_irreg,
        "df": pd.DataFrame(rows),
        "dimensions": dimensions,
        "type": "Geom. Vertical",
    }

