"""
# plan_renderer.py
Renderiza plantas estructurales por piso usando matplotlib.
Estilo print-friendly (fondo blanco, text negro) para insertar en reportes Word.
"""
import os
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patches import Polygon as MplPolygon, FancyArrowPatch, Rectangle, Patch
from matplotlib.collections import PatchCollection, LineCollection
import matplotlib.patheffects as pe

# Colores para estilo print-friendly (fondo blanco)
COLORS = {
    "beam": "#2563eb",          # Azul — vigas
    "column": "#1e293b",        # Gris oscuro — columnas
    "slab": "#dbeafe",          # Azul claro — losas
    "slab_edge": "#93c5fd",     # Borde de losa
    "wall": "#64748b",          # Gris — muros
    "opening": "#fef2f2",       # Rojo muy claro — aberturas
    "opening_hatch": "#fca5a5", # Rojo claro — hatch de aberturas
    "reentrant_ok": "#22c55e",  # Verde — vértice sin problema
    "reentrant_bad": "#ef4444", # Rojo — esquina entrante irregular
    "dim_line": "#6b7280",      # Gris — líneas de cota
    "grid": "#e5e7eb",          # Gris claro — grid
    "perimeter": "#0f172a",     # Negro — contorno
    "text": "#1e293b",          # Texto principal
    "annotation": "#dc2626",    # Rojo — anotaciones de advertencia
}

# Tamaño de marca de columna (relativo)
COLUMN_SIZE = 0.3  # metros


def _make_fig(figsize=(10, 8)):
    """Crea una figura con estilo print-friendly sin alterar el backend global."""
    fig = Figure(figsize=figsize, dpi=150)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.tick_params(colors=COLORS["text"], labelsize=8)
    ax.xaxis.label.set_color(COLORS["text"])
    ax.yaxis.label.set_color(COLORS["text"])
    ax.title.set_color(COLORS["text"])
    for spine in ax.spines.values():
        spine.set_color(COLORS["grid"])
    ax.grid(True, color=COLORS["grid"], linewidth=0.3, alpha=0.5)
    return fig, ax


def _draw_shapely_polygon(ax, geom, **kwargs):
    """Draw a Shapely Polygon or MultiPolygon onto matplotlib axes.

    Handles both single Polygon and MultiPolygon/GeometryCollection
    by decomposing into individual exterior rings.
    """
    try:
        from shapely.geometry import Polygon as ShapelyPolygon, MultiPolygon
        from shapely.geometry import GeometryCollection
    except ImportError:
        return

    if geom is None or geom.is_empty:
        return

    polygons = []
    if isinstance(geom, ShapelyPolygon):
        polygons = [geom]
    elif isinstance(geom, MultiPolygon):
        polygons = list(geom.geoms)
    elif isinstance(geom, GeometryCollection):
        polygons = [g for g in geom.geoms
                    if isinstance(g, ShapelyPolygon) and g.area > 0]
    else:
        return

    for poly in polygons:
        if poly.is_empty or poly.area <= 0:
            continue
        ext_coords = list(poly.exterior.coords)
        patch = MplPolygon(ext_coords, closed=True, **kwargs)
        ax.add_patch(patch)



def _save(fig, filepath):
    """Guarda la figura como PNG."""
    outdir = os.path.dirname(filepath)
    if outdir:
        os.makedirs(outdir, exist_ok=True)
    fig.savefig(filepath, dpi=150, bbox_inches="tight",
                facecolor="white", edgecolor="none")
    fig.clf()
    print(f"   [SAVED] {filepath}")


def _classify_frames(frames_df, joints_df):
    """
    Clasifica frames en vigas y columnas basándose en la orientación.
    Frames verticales (dZ > 0) son columnas; horizontales son vigas.
    """
    if frames_df.empty or joints_df.empty:
        return [], []

    coords = {
        row["Joint"]: (row["X"], row["Y"], row["Z"])
        for _, row in joints_df.iterrows()
    }

    beams = []
    columns = []

    for _, row in frames_df.iterrows():
        ji, jj = str(row["JointI"]), str(row["JointJ"])
        if ji not in coords or jj not in coords:
            continue
        p1, p2 = coords[ji], coords[jj]
        dx = abs(p2[0] - p1[0])
        dy = abs(p2[1] - p1[1])
        dz = abs(p2[2] - p1[2])

        if dz > max(dx, dy) * 0.5:
            # Vertical → columna
            cx = (p1[0] + p2[0]) / 2
            cy = (p1[1] + p2[1]) / 2
            columns.append((cx, cy))
        else:
            # Horizontal → viga
            beams.append(((p1[0], p1[1]), (p2[0], p2[1])))

    return beams, columns


def render_floor_plan(floor_geometry, irregularity_result=None,
                      output_path=None, show_dimensions=True):
    """
    Dibuja la planta estructural de un piso.

    Parameters
    ----------
    floor_geometry : dict
        Salida de GeometryExtractor.get_floor_geometry()
    irregularity_result : dict, optional
        Salida de check_plan_irregularities_for_floor()
    output_path : str, optional
        Ruta para guardar el PNG. Si None, retorna fig.
    show_dimensions : bool
        Si True, muestra las dimensiones totales y del entrante.

    Returns
    -------
    fig : matplotlib.Figure (si output_path es None)
    str : ruta del archivo guardado (si output_path es dado)
    """
    joints = floor_geometry["joints"]
    frames = floor_geometry["frames"]
    areas = floor_geometry.get("areas", {})
    story_name = floor_geometry.get("story", "")

    fig, ax = _make_fig()

    # --- 1. Dibujar losas (áreas) ---
    for aname, adata in areas.items():
        pts = adata.get("coords", [])
        if len(pts) >= 3:
            poly = MplPolygon(pts, closed=True,
                              facecolor=COLORS["slab"],
                              edgecolor=COLORS["slab_edge"],
                              linewidth=0.8, alpha=0.6, zorder=1)
            ax.add_patch(poly)

    # --- 2. Dibujar vigas y columnas ---
    beams, columns = _classify_frames(frames, joints)

    # Vigas como líneas
    if beams:
        beam_lines = LineCollection(beams, colors=COLORS["beam"],
                                    linewidths=1.5, zorder=3)
        ax.add_collection(beam_lines)

    # Columnas como cuadrados rellenos
    col_size = COLUMN_SIZE
    if columns:
        # Escalar tamaño de columna según las dimensiones del modelo
        all_x = joints["X"].values
        all_y = joints["Y"].values
        if len(all_x) > 1:
            span = max(all_x.max() - all_x.min(),
                       all_y.max() - all_y.min())
            col_size = max(span * 0.012, 0.15)

        for cx, cy in columns:
            rect = Rectangle(
                (cx - col_size / 2, cy - col_size / 2),
                col_size, col_size,
                facecolor=COLORS["column"],
                edgecolor="black",
                linewidth=0.5, zorder=5
            )
            ax.add_patch(rect)

    # --- 3. Dibujar contorno perimetral ---
    if irregularity_result and "perimeter" in irregularity_result:
        perimeter = irregularity_result["perimeter"]
        if perimeter is not None:
            ext_coords = list(perimeter.exterior.coords)
            poly_patch = MplPolygon(
                ext_coords, closed=True,
                fill=False,
                edgecolor=COLORS["perimeter"],
                linewidth=2.0, zorder=4,
                linestyle="-"
            )
            ax.add_patch(poly_patch)

    # --- 4. Marcar esquinas entrantes ---
    if irregularity_result:
        re_result = irregularity_result.get("reentrant", {})
        concave = re_result.get("concave_vertices", [])
        has_re = re_result.get("has_irregularity", False)

        for v in concave:
            px, py = v["point"]
            color = COLORS["reentrant_bad"] if has_re else COLORS["reentrant_ok"]
            ax.plot(px, py, "o", color=color, markersize=10,
                    markeredgecolor="black", markeredgewidth=0.8,
                    zorder=10)
            ax.annotate("⚠", (px, py), fontsize=12,
                        ha="center", va="bottom",
                        xytext=(0, 8), textcoords="offset points",
                        color=color, fontweight="bold", zorder=10)

        # --- 5. Dimensiones y anotaciones ---
        if show_dimensions and re_result:
            lx = re_result.get("Lx_total", 0)
            ly = re_result.get("Ly_total", 0)
            ratio_x = re_result.get("ratio_x", 0)
            ratio_y = re_result.get("ratio_y", 0)
            dx = re_result.get("max_dx", 0)
            dy = re_result.get("max_dy", 0)

            # Texto informativo en la esquina superior izquierda
            info_text = (
                f"Lx = {lx:.2f} m    Ly = {ly:.2f} m\n"
                f"dx = {dx:.2f} m ({ratio_x*100:.1f}%)    "
                f"dy = {dy:.2f} m ({ratio_y*100:.1f}%)\n"
                f"Límite: 20%    "
            )
            if has_re:
                info_text += "→ IRREGULAR (Esquinas Entrantes)"
            else:
                info_text += "→ REGULAR"

            text_color = COLORS["annotation"] if has_re else COLORS["reentrant_ok"]
            ax.text(0.02, 0.98, info_text,
                    transform=ax.transAxes, fontsize=8,
                    verticalalignment="top", fontfamily="monospace",
                    color=text_color,
                    bbox=dict(boxstyle="round,pad=0.3",
                              facecolor="white", edgecolor=text_color,
                              alpha=0.9),
                    zorder=20)

    # --- 6. Configuración del gráfico ---
    ax.set_xlabel("X (m)", fontsize=9)
    ax.set_ylabel("Y (m)", fontsize=9)
    ax.set_title(f"Planta Estructural — {story_name}",
                 fontsize=12, fontweight="bold", pad=10)
    ax.set_aspect("equal")

    # Auto-ajustar límites
    if not joints.empty:
        margin_x = (joints["X"].max() - joints["X"].min()) * 0.1 + 1
        margin_y = (joints["Y"].max() - joints["Y"].min()) * 0.1 + 1
        ax.set_xlim(joints["X"].min() - margin_x,
                     joints["X"].max() + margin_x)
        ax.set_ylim(joints["Y"].min() - margin_y,
                     joints["Y"].max() + margin_y)

    fig.tight_layout()

    if output_path:
        _save(fig, output_path)
        return output_path
    return fig


def render_diaphragm_check(floor_geometry, irregularity_result,
                           output_path=None):
    """
    Dibuja la planta con las aberturas del diafragma resaltadas.

    Parameters
    ----------
    floor_geometry : dict
    irregularity_result : dict
    output_path : str, optional

    Returns
    -------
    fig o str (ruta)
    """
    joints = floor_geometry["joints"]
    areas = floor_geometry.get("areas", {})
    story_name = floor_geometry.get("story", "")

    fig, ax = _make_fig()

    # Draw perimeter outline (structural perimeter from frames)
    perimeter = irregularity_result.get("perimeter")
    if perimeter is not None:
        _draw_shapely_polygon(ax, perimeter, facecolor="none",
                              edgecolor=COLORS["perimeter"], linewidth=2.0,
                              zorder=4)

    # Draw unified slabs (cleaner than individual panels)
    slab_union = irregularity_result.get("slab_union")
    if slab_union is not None:
        _draw_shapely_polygon(ax, slab_union, facecolor=COLORS["slab"],
                              edgecolor=COLORS["slab_edge"], linewidth=0.8,
                              alpha=0.8, zorder=2)
    else:
        # Fallback: draw individual slabs
        for aname, adata in areas.items():
            pts = adata.get("coords", [])
            if len(pts) >= 3:
                poly = MplPolygon(pts, closed=True,
                                  facecolor=COLORS["slab"],
                                  edgecolor=COLORS["slab_edge"],
                                  linewidth=0.8, alpha=0.8, zorder=2)
                ax.add_patch(poly)

    # Draw openings with hatch pattern
    opening_polygons = irregularity_result.get("opening_polygons", [])
    for op in opening_polygons:
        _draw_shapely_polygon(ax, op, facecolor=COLORS["opening"],
                              edgecolor=COLORS["opening_hatch"],
                              linewidth=1.0, hatch="///", alpha=0.5,
                              zorder=3)

    # Anotaciones
    di = irregularity_result.get("diaphragm", {})
    gross = di.get("gross_area", 0)
    slab = di.get("slab_area", 0)
    opening = di.get("opening_area", 0)
    ratio = di.get("ratio", 0)
    has_irreg = di.get("has_irregularity", False)

    info_text = (
        f"Área Bruta: {gross:.2f} m²\n"
        f"Área Losas: {slab:.2f} m²\n"
        f"Aberturas: {opening:.2f} m² ({ratio*100:.1f}%)\n"
        f"Límite: 50%    "
    )
    if has_irreg:
        info_text += "→ IRREGULAR (Disc. Diafragma)"
    else:
        info_text += "→ REGULAR"

    text_color = COLORS["annotation"] if has_irreg else COLORS["reentrant_ok"]
    ax.text(0.02, 0.98, info_text,
            transform=ax.transAxes, fontsize=8,
            verticalalignment="top", fontfamily="monospace",
            color=text_color,
            bbox=dict(boxstyle="round,pad=0.3",
                      facecolor="white", edgecolor=text_color,
                      alpha=0.9),
            zorder=20)

    # Leyenda visual
    legend_elements = [
        Patch(facecolor=COLORS["slab"], edgecolor=COLORS["slab_edge"],
              label="Losa (diafragma)"),
        Patch(facecolor=COLORS["opening"], edgecolor=COLORS["opening_hatch"],
              hatch="///", alpha=0.5, label="Abertura"),
    ]
    ax.legend(handles=legend_elements, loc="lower right",
              fontsize=8, framealpha=0.9)

    ax.set_xlabel("X (m)", fontsize=9)
    ax.set_ylabel("Y (m)", fontsize=9)
    ax.set_title(f"Discontinuidad del Diafragma — {story_name}",
                 fontsize=12, fontweight="bold", pad=10)
    ax.set_aspect("equal")

    if not joints.empty:
        margin_x = (joints["X"].max() - joints["X"].min()) * 0.1 + 1
        margin_y = (joints["Y"].max() - joints["Y"].min()) * 0.1 + 1
        ax.set_xlim(joints["X"].min() - margin_x,
                     joints["X"].max() + margin_x)
        ax.set_ylim(joints["Y"].min() - margin_y,
                     joints["Y"].max() + margin_y)

    fig.tight_layout()

    if output_path:
        _save(fig, output_path)
        return output_path
    return fig


def export_plan_images(geometry_extractor, irregularity_results,
                       output_dir="output/images", stories_to_export=None):
    """
    Genera imágenes de plantas para el reporte.

    Parameters
    ----------
    geometry_extractor : GeometryExtractor
    irregularity_results : dict (salida de run_plan_irregularities)
    output_dir : str
    stories_to_export : iterable of str, optional
        Si se especifica, exporta únicamente los pisos incluidos en la lista.

    Returns
    -------
    dict {key: filepath}
    """
    os.makedirs(output_dir, exist_ok=True)
    paths = {}

    per_story = irregularity_results.get("per_story", {})
    allowed = set(stories_to_export) if stories_to_export is not None else None

    for story_name, result in per_story.items():
        if allowed is not None and story_name not in allowed:
            continue
        floor_geom = geometry_extractor.get_floor_geometry(story_name)
        if floor_geom is None:
            continue

        # Sanitizar nombre para archivo
        safe_name = story_name.replace(" ", "_").replace("/", "_")

        # Planta con esquinas entrantes
        plan_path = os.path.join(output_dir, f"planta_{safe_name}.png")
        render_floor_plan(floor_geom, result, output_path=plan_path)
        paths[f"planta_{safe_name}"] = plan_path

        # Diafragma (solo si hay áreas)
        if floor_geom.get("areas"):
            diaf_path = os.path.join(output_dir,
                                     f"diafragma_{safe_name}.png")
            render_diaphragm_check(floor_geom, result,
                                   output_path=diaf_path)
            paths[f"diafragma_{safe_name}"] = diaf_path

    return paths
