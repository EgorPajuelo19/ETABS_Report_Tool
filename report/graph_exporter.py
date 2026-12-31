"""
# graph_exporter.py
Renders contextual graphs to PNG images for Word/PDF report embedding.
Uses print-friendly styling (white background, dark text).
"""
import os
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from utils.paths import get_image_path, IMAGES_DIR


# ── Print-friendly palette ────────────────────────────────────────────
_COLORS = {
    'bg':         '#ffffff',
    'grid':       '#e0e0e0',
    'spine':      '#cccccc',
    'text':       '#333333',
    'text_muted': '#666666',
    'line_blue':  '#1f77b4',
    'line_green': '#2ca02c',
    'line_red':   '#d62728',
    'line_orange':'#ff7f0e',
    'fill':       '#1f77b4',
    'limit_red':  '#d62728',
    'limit_orange':'#e68a00',
    'neon_green': '#2ca02c',
    'neon_red':   '#d62728',
    'lavender':   '#7b68ee',
    'zone_red':   '#ffcccc',
}


def _order_bottom_to_top(rows_list):
    """
    Preserva el orden real de elevación de ETABS (Top->Bottom) invirtiéndolo
    a Bottom->Top y colocando 'BASE' siempre al inicio (abajo).
    """
    reversed_rows = list(reversed(rows_list))
    base_rows = [r for r in reversed_rows if str(r[0]).strip().upper() == 'BASE']
    other_rows = [r for r in reversed_rows if str(r[0]).strip().upper() != 'BASE']
    return base_rows + other_rows


def _make_fig():
    """Create a standard figure with print-friendly styling without changing global backend."""
    fig = Figure(figsize=(7, 5), dpi=200)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    fig.set_facecolor(_COLORS['bg'])
    ax.set_facecolor(_COLORS['bg'])
    ax.tick_params(colors=_COLORS['text_muted'], labelsize=9)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color(_COLORS['spine'])
    ax.spines['bottom'].set_color(_COLORS['spine'])
    ax.grid(True, color=_COLORS['grid'], linestyle=':', linewidth=0.5, alpha=0.7)
    return fig, ax


def _save(fig, filename):
    """Save figure to images dir and release figure resources."""
    os.makedirs(IMAGES_DIR, exist_ok=True)
    path = get_image_path(filename)
    fig.tight_layout(pad=1.5)
    fig.savefig(path, dpi=200, bbox_inches='tight', facecolor=fig.get_facecolor())
    fig.clf()
    return path


# =====================================================================
# 1. RIGIDEZ (Piso Blando) — Ki/K(i+1) ratio graph
# =====================================================================
def shade_stiffness_zones(ax, ratios, irregular_color, regular_color):
    """
    Colorea la gráfica de piso blando. Los límites son mínimos: a la izquierda de 0.70 el
    entrepiso es irregular; a la derecha es regular.
    """
    x_max = max(1.0, max(ratios) * 1.08)
    ax.set_xlim(0, x_max)
    ax.axvspan(0, 0.70, color=irregular_color, alpha=0.12, zorder=0)
    ax.axvspan(0.70, x_max, color=regular_color, alpha=0.08, zorder=0)
    for x, text, color in ((0.48, 'IRREGULAR', irregular_color),
                           ((0.70 + x_max) / 2, 'REGULAR', regular_color)):
        ax.text(x, 0.5, text, transform=ax.get_xaxis_transform(), color=color, alpha=0.75,
                fontsize=11, fontweight='bold', ha='center', va='center', zorder=1)


def _export_rigidez(df, direction):
    """
    df columns: Story, K_X (or K_Y), Ki/K(i+1), Ki/Prom3, Blando, Extremo
    """
    fig, ax = _make_fig()

    stories = []
    ratios = []
    for _, row in df.iterrows():
        ratio_text = str(row.get('Ki/K(i+1)', '-')).strip()
        if ratio_text == '-':
            continue
        try:
            stories.append(str(row['Story']))
            ratios.append(float(ratio_text))
        except (ValueError, TypeError):
            continue

    if not stories:
        fig.clf()
        return None

    paired = _order_bottom_to_top(list(zip(stories, ratios)))
    stories_sorted = [p[0] for p in paired]
    values_sorted = [p[1] for p in paired]
    y_pos = list(range(len(stories_sorted)))

    ax.plot(values_sorted, y_pos, color=_COLORS['line_blue'], linewidth=2.2,
            marker='o', markersize=7, markerfacecolor=_COLORS['line_blue'],
            markeredgecolor='white', markeredgewidth=1.2, zorder=3,
            label='Respuesta Estructural')
    shade_stiffness_zones(ax, values_sorted, _COLORS['limit_red'], _COLORS['neon_green'])

    # Limit lines
    ax.axvline(x=0.70, color=_COLORS['limit_red'], linewidth=1.8, linestyle='--',
               label='Mínimo: irregular si < 0.70')
    ax.axvline(x=0.60, color=_COLORS['limit_orange'], linewidth=1.8, linestyle='--',
               label='Extrema si < 0.60')
    ax.text(0.70, 0.98, ' 0.70', transform=ax.get_xaxis_transform(), color=_COLORS['limit_red'],
            fontsize=8, fontweight='bold', va='top')
    ax.text(0.60, 0.98, ' 0.60', transform=ax.get_xaxis_transform(), color=_COLORS['limit_orange'],
            fontsize=8, fontweight='bold', va='top')

    ax.set_yticks(y_pos)
    ax.set_yticklabels(stories_sorted)
    ax.set_xlabel('Ki / K(i+1)', color=_COLORS['text_muted'], fontsize=10)
    ax.set_ylabel('Piso', color=_COLORS['text_muted'], fontsize=10)
    ax.set_title(f'Rigidez — Dirección {direction}', color=_COLORS['text'],
                 fontsize=12, fontweight='bold', pad=10)
    ax.legend(loc='lower left', fontsize=8)

    return _save(fig, f'ctx_rigidez_{direction}.png')


# =====================================================================
# 2. MASA — max ratio with color-coded points
# =====================================================================
def _export_masa(df):
    """
    df columns: Story, Peso (ton), Mi/M(i+1), Mi/M(i-1), Verificación
    """
    fig, ax = _make_fig()

    stories = []
    ratios = []
    verifs = []
    for _, row in df.iterrows():
        r1_text = str(row.get('Mi/M(i+1)', '-')).strip()
        r2_text = str(row.get('Mi/M(i-1)', '-')).strip()

        r1 = r2 = None
        try: r1 = float(r1_text) if r1_text != '-' else None
        except ValueError: pass
        try: r2 = float(r2_text) if r2_text != '-' else None
        except ValueError: pass

        if r1 is None and r2 is None:
            continue

        ratio_max = max(v for v in (r1, r2) if v is not None)
        verif = str(row.get('Verificación', 'CUMPLE')).strip()

        stories.append(str(row['Story']))
        ratios.append(ratio_max)
        verifs.append(verif)

    if not stories:
        fig.clf()
        return None

    paired = _order_bottom_to_top(list(zip(stories, ratios, verifs)))
    stories_sorted = [p[0] for p in paired]
    values_sorted = [p[1] for p in paired]
    verifs_sorted = [p[2] for p in paired]
    y_pos = list(range(len(stories_sorted)))

    # Connecting line
    ax.plot(values_sorted, y_pos, color=_COLORS['lavender'], linewidth=1.2,
            linestyle='-', alpha=0.6, zorder=2)
    ax.fill_betweenx(y_pos, 0, values_sorted, alpha=0.06, color=_COLORS['lavender'])

    # Color-coded scatter
    added_green = added_red = False
    for xv, yv, vf in zip(values_sorted, y_pos, verifs_sorted):
        if 'NO CUMPLE' in vf:
            c = _COLORS['neon_red']
            lbl = 'Irregular (NO CUMPLE)' if not added_red else None
            added_red = True
        else:
            c = _COLORS['neon_green']
            lbl = 'Cumple' if not added_green else None
            added_green = True
        ax.plot(xv, yv, marker='o', markersize=9, color=c,
                markeredgecolor='white', markeredgewidth=1.5,
                zorder=4, label=lbl, linestyle='None')

    # Limit at 1.5
    ax.axvline(x=1.5, color=_COLORS['limit_red'], linewidth=2.0, linestyle='-',
               label='Límite 1.50')
    ax.text(1.5, y_pos[-1] + 0.3, ' 1.50', color=_COLORS['limit_red'],
            fontsize=8, fontweight='bold', va='bottom')

    # Shaded zone
    x_max = max(max(values_sorted) * 1.15, 1.8)
    ax.axvspan(1.5, x_max, color=_COLORS['zone_red'], alpha=0.35, zorder=1)
    ax.text((1.5 + x_max) / 2, y_pos[0] - 0.3, 'Zona Irregular',
            color=_COLORS['limit_red'], fontsize=8, fontstyle='italic',
            ha='center', va='top', alpha=0.8)
    ax.set_xlim(right=x_max)

    ax.set_yticks(y_pos)
    ax.set_yticklabels(stories_sorted)
    ax.set_xlabel('Ratio de Masa (max Mi/Madj)', color=_COLORS['text_muted'], fontsize=10)
    ax.set_ylabel('Piso', color=_COLORS['text_muted'], fontsize=10)
    ax.set_title('Irregularidad de Masa', color=_COLORS['text'],
                 fontsize=12, fontweight='bold', pad=10)
    ax.legend(loc='lower right', fontsize=8)

    return _save(fig, 'ctx_masa.png')


# =====================================================================
# 3. TORSION — Ratio Max/Avg with limits 1.3 / 1.5
# =====================================================================
def _export_torsion(df, direction):
    """
    df columns: Story, Ratio Max/Avg, Torsional (>1.3), Extrema (>1.5)
    """
    fig, ax = _make_fig()

    stories = []
    ratios = []
    for _, row in df.iterrows():
        ratio_text = str(row.get('Ratio Max/Avg', '-')).strip()
        if ratio_text == '-':
            continue
        try:
            stories.append(str(row['Story']))
            ratios.append(float(ratio_text))
        except (ValueError, TypeError):
            continue

    if not stories:
        fig.clf()
        return None

    paired = _order_bottom_to_top(list(zip(stories, ratios)))
    stories_sorted = [p[0] for p in paired]
    values_sorted = [p[1] for p in paired]
    y_pos = list(range(len(stories_sorted)))

    line_color = '#2ca02c'
    ax.plot(values_sorted, y_pos, color=line_color, linewidth=2.2,
            marker='o', markersize=7, markerfacecolor=line_color,
            markeredgecolor='white', markeredgewidth=1.2, zorder=3,
            label='Respuesta Estructural')
    ax.fill_betweenx(y_pos, 0, values_sorted, alpha=0.08, color=line_color)

    ax.axvline(x=1.3, color=_COLORS['limit_red'], linewidth=1.8, linestyle='--',
               label='Irregularidad (1.30)')
    ax.axvline(x=1.5, color=_COLORS['limit_orange'], linewidth=1.8, linestyle='--',
               label='Extrema (1.50)')
    ax.text(1.3, y_pos[-1] + 0.3, ' 1.30', color=_COLORS['limit_red'],
            fontsize=8, fontweight='bold', va='bottom')
    ax.text(1.5, y_pos[-1] + 0.3, ' 1.50', color=_COLORS['limit_orange'],
            fontsize=8, fontweight='bold', va='bottom')

    ax.set_yticks(y_pos)
    ax.set_yticklabels(stories_sorted)
    ax.set_xlabel('Ratio Max/Avg', color=_COLORS['text_muted'], fontsize=10)
    ax.set_ylabel('Piso', color=_COLORS['text_muted'], fontsize=10)
    ax.set_title(f'Torsión — Dirección {direction}', color=_COLORS['text'],
                 fontsize=12, fontweight='bold', pad=10)
    ax.legend(loc='lower right', fontsize=8)

    return _save(fig, f'ctx_torsion_{direction}.png')


# =====================================================================
# 4. DERIVAS — Drift with material limit
# =====================================================================
def _export_derivas(df, direction, material, drift_limit):
    """
    df columns: Story, OutputCase, Direction, Drift, Limit, Verification
    """
    fig, ax = _make_fig()

    stories = []
    drifts = []
    for _, row in df.iterrows():
        try:
            d = float(row['Drift'])
        except (ValueError, TypeError, KeyError):
            continue
        stories.append(str(row['Story']))
        drifts.append(d)

    if not stories:
        fig.clf()
        return None

    paired = _order_bottom_to_top(list(zip(stories, drifts)))
    stories_sorted = [p[0] for p in paired]
    values_sorted = [p[1] for p in paired]
    y_pos = list(range(len(stories_sorted)))

    ax.plot(values_sorted, y_pos, color=_COLORS['line_blue'], linewidth=2.2,
            marker='o', markersize=7, markerfacecolor=_COLORS['line_blue'],
            markeredgecolor='white', markeredgewidth=1.2, zorder=3,
            label='Respuesta Estructural')
    ax.fill_betweenx(y_pos, 0, values_sorted, alpha=0.08, color=_COLORS['fill'])

    ax.axvline(x=drift_limit, color=_COLORS['limit_red'], linewidth=1.8,
               linestyle='--', label=f'Límite {material} ({drift_limit})')
    ax.text(drift_limit, y_pos[-1] + 0.3, f' {drift_limit}',
            color=_COLORS['limit_red'], fontsize=8, fontweight='bold', va='bottom')

    ax.set_yticks(y_pos)
    ax.set_yticklabels(stories_sorted)
    ax.set_xlabel('Drift', color=_COLORS['text_muted'], fontsize=10)
    ax.set_ylabel('Piso', color=_COLORS['text_muted'], fontsize=10)
    ax.set_title(f'Derivas — Dirección {direction}', color=_COLORS['text'],
                 fontsize=12, fontweight='bold', pad=10)
    ax.legend(loc='lower right', fontsize=8)

    return _save(fig, f'ctx_derivas_{direction}.png')


# =====================================================================
# 5. PISO DÉBIL (Informativo) — Cortante de entrepiso V_X / V_Y
# =====================================================================
def _export_piso_debil(df, direction):
    """df columns: Story, V_X (or V_Y), V(i)/V(i+1)"""
    fig, ax = _make_fig()
    col_v = f'V_{direction}'
    stories, vals = [], []
    for _, row in df.iterrows():
        txt = str(row.get(col_v, '-')).replace(',', '').strip()
        if txt in ('-', ''):
            continue
        try:
            stories.append(str(row['Story']))
            vals.append(float(txt))
        except (ValueError, TypeError):
            continue

    if not stories:
        fig.clf()
        return None

    paired = _order_bottom_to_top(list(zip(stories, vals)))
    stories_sorted = [p[0] for p in paired]
    values_sorted = [p[1] for p in paired]
    y_pos = list(range(len(stories_sorted)))

    ax.barh(y_pos, values_sorted, color='#3b82f6', alpha=0.85, height=0.6,
            edgecolor='#1e3a8a', linewidth=0.5, label=f'Cortante {col_v} (tonf)')
    ax.set_yticks(y_pos)
    ax.set_yticklabels(stories_sorted)
    ax.set_xlabel(f'Cortante actuante V_{direction} (tonf)', color=_COLORS['text_muted'], fontsize=10)
    ax.set_ylabel('Piso', color=_COLORS['text_muted'], fontsize=10)
    ax.set_title(f'Cortante de Entrepiso (Piso Débil – Informativo) — {direction}',
                 color=_COLORS['text'], fontsize=11, fontweight='bold', pad=10)
    ax.legend(loc='lower right', fontsize=8)
    return _save(fig, f'ctx_debil_{direction}.png')


# =====================================================================
# 6. CLASIFICACIÓN DE SISTEMA — Barras apiladas % Muros vs % Columnas
# =====================================================================
def _export_sistema(df, direction):
    """df columns: Story, V Total, V Muros, V Columnas, % Muros, % Columnas, Sistema"""
    fig, ax = _make_fig()
    stories, pct_muros, pct_cols = [], [], []
    for _, row in df.iterrows():
        try:
            pm = float(str(row.get('% Muros', '0')).replace('%', '').strip())
            pc = float(str(row.get('% Columnas', '0')).replace('%', '').strip())
            stories.append(str(row['Story']))
            pct_muros.append(pm)
            pct_cols.append(pc)
        except (ValueError, TypeError):
            continue

    if not stories:
        fig.clf()
        return None

    paired = _order_bottom_to_top(list(zip(stories, pct_muros, pct_cols)))
    stories_sorted = [p[0] for p in paired]
    pm_sorted = np.array([p[1] for p in paired])
    pc_sorted = np.array([p[2] for p in paired])
    y_pos = np.arange(len(stories_sorted))

    ax.barh(y_pos, pm_sorted, color='#1f77b4', alpha=0.88, height=0.6, label='% Muros')
    ax.barh(y_pos, pc_sorted, left=pm_sorted, color='#ff7f0e', alpha=0.85, height=0.6, label='% Columnas')

    ax.axvline(x=20, color='#e68a00', linewidth=1.6, linestyle='--', label='Dual (20%)')
    ax.axvline(x=70, color='#d62728', linewidth=1.6, linestyle='--', label='Muros (70%)')

    ax.set_yticks(y_pos)
    ax.set_yticklabels(stories_sorted)
    ax.set_xlim(0, max(105.0, float((pm_sorted + pc_sorted).max()) * 1.05))
    ax.set_xlabel('Participación en cortante (%)', color=_COLORS['text_muted'], fontsize=10)
    ax.set_ylabel('Piso', color=_COLORS['text_muted'], fontsize=10)
    ax.set_title(f'Clasificación del Sistema Estructural — Dirección {direction}',
                 color=_COLORS['text'], fontsize=11, fontweight='bold', pad=10)
    ax.legend(loc='lower right', fontsize=8)
    return _save(fig, f'ctx_sistema_{direction}.png')


# =====================================================================
# 7. GEOMETRÍA VERTICAL — Barras Lx y Ly por piso
# =====================================================================
def _export_geometria_vertical(res):
    dims = (res or {}).get('dimensions', {})
    if not dims:
        return None

    fig, ax = _make_fig()
    story_names = list(reversed(list(dims.keys())))
    lx_vals = [dims[s][0] for s in story_names]
    ly_vals = [dims[s][1] for s in story_names]
    y_pos = np.arange(len(story_names))
    bar_h = 0.35

    ax.barh(y_pos + bar_h / 2, lx_vals, bar_h, color='#1f77b4', alpha=0.88, label='Lx (m)')
    ax.barh(y_pos - bar_h / 2, ly_vals, bar_h, color='#2ca02c', alpha=0.85, label='Ly (m)')

    ax.set_yticks(y_pos)
    ax.set_yticklabels(story_names)
    ax.set_xlabel('Dimensión en planta (m)', color=_COLORS['text_muted'], fontsize=10)
    ax.set_ylabel('Piso', color=_COLORS['text_muted'], fontsize=10)
    ax.set_title('Irregularidad Geométrica Vertical (Ia5)',
                 color=_COLORS['text'], fontsize=12, fontweight='bold', pad=10)
    ax.legend(loc='lower right', fontsize=8)
    return _save(fig, 'ctx_geom_vertical.png')


def select_representative_plan_stories(per_story):
    """
    Selecciona pisos para incrustar en el reporte Word:
    todos los pisos con irregularidad en planta + 1 piso típico representativo.
    """
    if not per_story:
        return []

    valid = [s for s, r in per_story.items() if isinstance(r, dict) and r.get('perimeter') is not None]
    if not valid:
        valid = list(per_story.keys())

    irregular = []
    regular = []
    for s in valid:
        r = per_story.get(s, {})
        has_re = bool((r.get('reentrant') or {}).get('has_irregularity', False))
        has_di = bool((r.get('diaphragm') or {}).get('has_irregularity', False))
        if has_re or has_di:
            irregular.append(s)
        else:
            regular.append(s)

    selected = list(irregular)
    if regular:
        typical = regular[len(regular) // 2]
        if typical not in selected:
            selected.append(typical)
    elif not selected and valid:
        selected.append(valid[len(valid) // 2])
    return selected


# =====================================================================
# PUBLIC API
# =====================================================================
def export_context_graphs(irreg_results, drift_results, material, drift_limit,
                          geometry_extractor=None, system_results=None,
                          stories_to_export=None):
    """
    Render all contextual graphs to PNG and return a dict of paths.

    Parameters
    ----------
    irreg_results : dict   — output of IrregularityAnalysis.run_all()
    drift_results : dict   — {'X': DriftAnalysis.run('X'), 'Y': ...}
    material      : str    — predominant material name
    drift_limit   : float  — drift limit value
    geometry_extractor : GeometryExtractor, optional
        If provided, export floor plan images for plan irregularities.
    system_results : dict, optional
        {'X': SystemClassification.classify('X'), 'Y': ...}
    stories_to_export : iterable of str, optional
        Subset of stories to render floor plans for (defaults to irregular + 1 typical).

    Returns
    -------
    dict  — paths keyed by section key (plus 'planta_*' / 'diafragma_*').
    """
    images = {}

    # Irregularities
    for key, res in (irreg_results or {}).items():
        if key.startswith('_') or not isinstance(res, dict):
            continue
        df = res.get('df')

        if key == 'geometria_vertical':
            path = _export_geometria_vertical(res)
        elif df is None or df.empty:
            continue
        elif key == 'rigidez_X':
            path = _export_rigidez(df, 'X')
        elif key == 'rigidez_Y':
            path = _export_rigidez(df, 'Y')
        elif key == 'masa':
            path = _export_masa(df)
        elif key == 'torsion_X':
            path = _export_torsion(df, 'X')
        elif key == 'torsion_Y':
            path = _export_torsion(df, 'Y')
        elif key == 'debil_X':
            path = _export_piso_debil(df, 'X')
        elif key == 'debil_Y':
            path = _export_piso_debil(df, 'Y')
        else:
            continue

        if path:
            images[key] = path

    # Drifts
    for dir_key in ('X', 'Y'):
        res = (drift_results or {}).get(dir_key)
        if res and res.get('df') is not None and not res['df'].empty:
            path = _export_derivas(res['df'], dir_key, material, drift_limit)
            if path:
                images[f'derivas_{dir_key}'] = path

    # System Classification
    for dir_key in ('X', 'Y'):
        res = (system_results or {}).get(dir_key)
        if res and res.get('df') is not None and not res['df'].empty:
            path = _export_sistema(res['df'], dir_key)
            if path:
                images[f'sistema_{dir_key}'] = path

    # Plan irregularities (floor plan images — irregular stories + 1 typical by default)
    plan_per_story = (irreg_results or {}).get('_plan_per_story', {})
    if plan_per_story and geometry_extractor is not None:
        try:
            from report.plan_renderer import export_plan_images
            selected = (
                list(stories_to_export)
                if stories_to_export is not None
                else select_representative_plan_stories(plan_per_story)
            )
            plan_images = export_plan_images(
                geometry_extractor, {'per_story': plan_per_story},
                output_dir=IMAGES_DIR,
                stories_to_export=selected,
            )
            images.update(plan_images)
        except Exception as e:
            print(f"[WARN] Error exportando plantas: {e}")

    return images


# =====================================================================
# 6. MODAL — Participation per mode + Cumulative mass (light theme)
# =====================================================================
def export_modal_graphs(modal_data):
    """
    Render modal participation graphs to PNG for Word report.

    Parameters
    ----------
    modal_data : dict — output of ModalAnalysis.run()

    Returns
    -------
    str or None — path to saved image
    """
    import numpy as np

    if not modal_data or modal_data.get('df') is None:
        return None

    df = modal_data['df']
    modes = df['Mode'].astype(int).values
    x = np.arange(len(modes))
    bar_width = 0.25

    fig = Figure(figsize=(14, 5), dpi=200)
    FigureCanvasAgg(fig)
    ax1, ax2 = fig.subplots(1, 2)
    fig.set_facecolor(_COLORS['bg'])

    # ── Left: Participation per mode (grouped bars) ──
    ax1.set_facecolor(_COLORS['bg'])
    ax1.spines['top'].set_visible(False)
    ax1.spines['right'].set_visible(False)
    ax1.spines['left'].set_color(_COLORS['spine'])
    ax1.spines['bottom'].set_color(_COLORS['spine'])
    ax1.tick_params(colors=_COLORS['text_muted'], labelsize=9)
    ax1.grid(True, axis='y', color=_COLORS['grid'], linestyle=':', linewidth=0.5, alpha=0.7)

    ux_vals = (df['UX'].values * 100) if 'UX' in df.columns else np.zeros(len(modes))
    uy_vals = (df['UY'].values * 100) if 'UY' in df.columns else np.zeros(len(modes))
    rz_vals = (df['RZ'].values * 100) if 'RZ' in df.columns else np.zeros(len(modes))

    ax1.bar(x - bar_width, ux_vals, bar_width, color='#1f77b4', label='UX', alpha=0.85)
    ax1.bar(x, uy_vals, bar_width, color='#ff7f0e', label='UY', alpha=0.85)
    ax1.bar(x + bar_width, rz_vals, bar_width, color='#2ca02c', label='RZ', alpha=0.85)

    ax1.set_xticks(x)
    ax1.set_xticklabels([str(m) for m in modes])
    ax1.set_xlabel('Modo', color=_COLORS['text_muted'], fontsize=10)
    ax1.set_ylabel('Participación (%)', color=_COLORS['text_muted'], fontsize=10)
    ax1.set_title('Participación Modal por Modo', color=_COLORS['text'],
                   fontsize=12, fontweight='bold', pad=10)
    ax1.legend(fontsize=9)

    # ── Right: Cumulative mass (lines) ──
    ax2.set_facecolor(_COLORS['bg'])
    ax2.spines['top'].set_visible(False)
    ax2.spines['right'].set_visible(False)
    ax2.spines['left'].set_color(_COLORS['spine'])
    ax2.spines['bottom'].set_color(_COLORS['spine'])
    ax2.tick_params(colors=_COLORS['text_muted'], labelsize=9)
    ax2.grid(True, color=_COLORS['grid'], linestyle=':', linewidth=0.5, alpha=0.7)

    sum_ux = (df['SumUX'].values * 100) if 'SumUX' in df.columns else np.zeros(len(modes))
    sum_uy = (df['SumUY'].values * 100) if 'SumUY' in df.columns else np.zeros(len(modes))

    ax2.plot(x, sum_ux, color='#1f77b4', linewidth=2.5, marker='o', markersize=6,
             markerfacecolor='#1f77b4', markeredgecolor='white', markeredgewidth=1,
             label='SumUX', zorder=3)
    ax2.plot(x, sum_uy, color='#ff7f0e', linewidth=2.5, marker='s', markersize=6,
             markerfacecolor='#ff7f0e', markeredgecolor='white', markeredgewidth=1,
             label='SumUY', zorder=3)

    # 90% threshold
    ax2.axhline(y=90, color=_COLORS['limit_red'], linewidth=1.5, linestyle='--',
                 alpha=0.8, label='90% (mínimo E.030)')
    ax2.text(x[-1] + 0.3, 90, '90%', color=_COLORS['limit_red'], fontsize=9,
             fontweight='bold', va='center')

    ax2.set_xticks(x)
    ax2.set_xticklabels([str(m) for m in modes])
    ax2.set_xlabel('Modo', color=_COLORS['text_muted'], fontsize=10)
    ax2.set_ylabel('Masa Acumulada (%)', color=_COLORS['text_muted'], fontsize=10)
    ax2.set_title('Masa Acumulada', color=_COLORS['text'],
                   fontsize=12, fontweight='bold', pad=10)
    ax2.set_ylim(0, 105)
    ax2.legend(fontsize=9)

    return _save(fig, 'ctx_modal.png')
