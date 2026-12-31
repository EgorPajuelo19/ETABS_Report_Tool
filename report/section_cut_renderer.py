"""
# section_cut_renderer.py
Renderizador técnico 2D de cortes transversales de secciones estructurales
(Columnas, Vigas, Muros / Placas y Arriostres) SIN aceros de refuerzo,
enfocado exclusivamente en la geometría y dimensiones del análisis sísmico.

Usa Matplotlib OO (`Figure` + `FigureCanvasAgg`) sin `pyplot` global para
garantizar estabilidad en PyQt6, hilos y entornos headless.
"""
import os
import re
from typing import Dict, List, Optional, Set, Tuple

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Circle, Polygon, Rectangle

CUT_CATEGORIES = ("Columnas", "Vigas", "Muros / Placas", "Arriostres")

# Paleta inspirada en plano estructural limpio
_CONCRETE_FILL = "#cfd6df"
_STEEL_FILL = "#94a3b8"
_EDGE_COLOR = "#111827"
_DIM_COLOR = "#3b3f8c"
_TEXT_DARK = "#0f172a"
_TEXT_MUTED = "#475569"


def _safe_filename(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", str(text or "sec"))
    return cleaned.strip("_") or "sec"


def _fmt_m(val: float) -> str:
    return f"{val:.2f}"


def _fmt_cm_pair(b_m: float, h_m: float) -> str:
    b_cm = b_m * 100.0
    h_cm = h_m * 100.0
    bs = f"{b_cm:.0f}" if abs(b_cm - round(b_cm)) < 0.05 else f"{b_cm:.1f}"
    hs = f"{h_cm:.0f}" if abs(h_cm - round(h_cm)) < 0.05 else f"{h_cm:.1f}"
    return f"({bs} × {hs} cm)"


class SectionCutRenderer:
    """Genera imágenes PNG acotadas de los cortes de sección únicos por categoría."""

    def render_all_cuts(
        self,
        elements_results,
        output_dir: str,
    ) -> Dict[str, List[dict]]:
        """
        Retorna dict ordenado por categoría presente:
        {
          "Columnas": [{"section_name", "dimensions", "shape", "count", "material", "image_path"}, ...],
          "Vigas": [...],
          ...
        }
        Deduplica estrictamente por `(category, section_name)`.
        """
        if elements_results is None:
            return {}
        groups = getattr(elements_results, "element_groups", []) or []
        if not groups:
            return {}

        os.makedirs(output_dir, exist_ok=True)
        rank = {c: i for i, c in enumerate(CUT_CATEGORIES)}
        seen: Set[Tuple[str, str]] = set()
        result: Dict[str, List[dict]] = {}

        ordered = sorted(
            (g for g in groups if g.category in rank),
            key=lambda g: (rank[g.category], str(g.section_name).lower()),
        )
        for g in ordered:
            key = (g.category, g.section_name)
            if key in seen:
                continue
            seen.add(key)

            fname = f"{_safe_filename(g.category)}__{_safe_filename(g.section_name)}.png"
            out_path = os.path.join(output_dir, fname)
            self._render_single_cut(g, out_path)
            result.setdefault(g.category, []).append({
                "section_name": g.section_name,
                "dimensions": g.dimensions,
                "shape": g.shape_or_type,
                "count": g.count,
                "material": g.material,
                "image_path": out_path,
            })

        return result

    # ── Render de una sección individual ──────────────────────────────
    def _render_single_cut(self, group, output_path: str) -> str:
        dims = getattr(group, "geometry_dims", None) or {}
        shape = str(getattr(group, "shape_or_type", "") or "").lower()
        cat = str(getattr(group, "category", "") or "")
        sec_name = str(getattr(group, "section_name", "") or "N/D")
        count = int(getattr(group, "count", 0) or 0)
        is_steel = ("steel" in shape) or ("a992" in str(getattr(group, "material", "")).lower())
        fill_color = _STEEL_FILL if is_steel else _CONCRETE_FILL

        fig = Figure(figsize=(2.45, 2.70), dpi=180)
        FigureCanvasAgg(fig)
        fig.patch.set_facecolor("white")
        ax = fig.add_axes([0.04, 0.22, 0.92, 0.72])
        ax.set_facecolor("white")
        ax.set_aspect("equal")
        ax.axis("off")

        dim_caption = ""
        extra_note = ""

        # 1) Muro / Placa
        if cat == "Muros / Placas" or "wall" in shape:
            t = dims.get("thickness")
            if t and t > 0:
                dim_caption, extra_note = self._draw_wall_section(ax, t, fill_color)
            else:
                dim_caption = self._draw_fallback(ax, group)

        # 2) Circular / Pipe
        elif ("circle" in shape or "pipe" in shape or "diameter" in dims):
            d = dims.get("diameter") or dims.get("t3")
            tw = dims.get("tw")
            if d and d > 0:
                dim_caption, extra_note = self._draw_circle_section(ax, d, tw, fill_color)
            else:
                dim_caption = self._draw_fallback(ax, group)

        # 3) Sección en L
        elif ("concrete l" in shape or shape.endswith(" l") or "angle" in shape):
            t3 = dims.get("t3")
            t2 = dims.get("t2")
            tf = dims.get("tf") or (t3 * 0.35 if t3 else None)
            tw = dims.get("tw") or (t2 * 0.35 if t2 else None)
            if t3 and t2 and tf and tw and tf < t3 and tw < t2:
                dim_caption, extra_note = self._draw_l_section(ax, t2, t3, tf, tw, fill_color)
            elif t3 and t2:
                dim_caption, extra_note = self._draw_rect_section(ax, t2, t3, fill_color)
            else:
                dim_caption = self._draw_fallback(ax, group)

        # 4) Sección en T
        elif ("tee" in shape or "concrete t" in shape):
            t3 = dims.get("t3")
            t2 = dims.get("t2")
            tf = dims.get("tf") or (t3 * 0.25 if t3 else None)
            tw = dims.get("tw") or (t2 * 0.35 if t2 else None)
            if t3 and t2 and tf and tw and tf < t3 and tw < t2:
                dim_caption, extra_note = self._draw_tee_section(ax, t2, t3, tf, tw, fill_color)
            elif t3 and t2:
                dim_caption, extra_note = self._draw_rect_section(ax, t2, t3, fill_color)
            else:
                dim_caption = self._draw_fallback(ax, group)

        # 5) Perfil metálico I / Wide Flange
        elif ("wide flange" in shape or " i/" in shape or shape.startswith("i ") or "i-shape" in shape):
            t3 = dims.get("t3")
            t2 = dims.get("t2")
            tf = dims.get("tf") or (t3 * 0.08 if t3 else None)
            tw = dims.get("tw") or (t2 * 0.05 if t2 else None)
            if t3 and t2 and tf and tw and 2 * tf < t3 and tw < t2:
                dim_caption, extra_note = self._draw_i_section(ax, t2, t3, tf, tw, fill_color)
            elif t3 and t2:
                dim_caption, extra_note = self._draw_rect_section(ax, t2, t3, fill_color)
            else:
                dim_caption = self._draw_fallback(ax, group)

        # 6) Box / Tube hueco
        elif ("tube" in shape or "box" in shape):
            t3 = dims.get("t3")
            t2 = dims.get("t2")
            tf = dims.get("tf") or dims.get("tw")
            if t3 and t2 and tf and 2 * tf < min(t2, t3):
                dim_caption, extra_note = self._draw_box_section(ax, t2, t3, tf, fill_color)
            elif t3 and t2:
                dim_caption, extra_note = self._draw_rect_section(ax, t2, t3, fill_color)
            else:
                dim_caption = self._draw_fallback(ax, group)

        # 7) Rectangular (caso estándar de vigas y columnas)
        elif dims.get("t2") and dims.get("t3"):
            dim_caption, extra_note = self._draw_rect_section(ax, dims["t2"], dims["t3"], fill_color)

        else:
            dim_caption = self._draw_fallback(ax, group)

        # Pie técnico debajo del dibujo (sin aceros)
        fig.text(
            0.5, 0.160, dim_caption, ha="center", va="center",
            fontsize=8.2, fontweight="bold", color=_TEXT_DARK,
        )
        fig.text(
            0.5, 0.095, f"SECCIÓN {sec_name}", ha="center", va="center",
            fontsize=8.6, fontweight="bold", color=_DIM_COLOR,
        )
        sub_line = f"{count} elem." + (f" • {extra_note}" if extra_note else "")
        fig.text(
            0.5, 0.042, sub_line, ha="center", va="center",
            fontsize=6.8, color=_TEXT_MUTED,
        )

        fig.savefig(output_path, dpi=180, facecolor="white")
        fig.clf()
        return output_path

    # ── Helpers de acotado limpio ─────────────────────────────────────
    @staticmethod
    def _set_padded_bounds(ax, x_min, x_max, y_min, y_max):
        w = max(x_max - x_min, 0.1)
        h = max(y_max - y_min, 0.1)
        span = max(w, h)
        cx = (x_min + x_max) / 2.0
        cy = (y_min + y_max) / 2.0
        half = span * 0.68
        # Desplazar ligeramente a la derecha/arriba para dar sitio a cotas izq/inf
        ax.set_xlim(cx - half * 1.18, cx + half * 0.90)
        ax.set_ylim(cy - half * 1.14, cy + half * 0.92)
        return span

    @staticmethod
    def _draw_dim_h(ax, x0, x1, y, label, tick_h):
        ax.plot([x0, x1], [y, y], color=_DIM_COLOR, linewidth=1.0)
        ax.plot([x0, x0], [y - tick_h, y + tick_h], color=_DIM_COLOR, linewidth=1.0)
        ax.plot([x1, x1], [y - tick_h, y + tick_h], color=_DIM_COLOR, linewidth=1.0)
        ax.text(
            (x0 + x1) / 2.0, y - tick_h * 1.15, label,
            ha="center", va="top", fontsize=7.6, color=_DIM_COLOR, fontweight="bold",
        )

    @staticmethod
    def _draw_dim_v(ax, y0, y1, x, label, tick_w):
        ax.plot([x, x], [y0, y1], color=_DIM_COLOR, linewidth=1.0)
        ax.plot([x - tick_w, x + tick_w], [y0, y0], color=_DIM_COLOR, linewidth=1.0)
        ax.plot([x - tick_w, x + tick_w], [y1, y1], color=_DIM_COLOR, linewidth=1.0)
        ax.text(
            x - tick_w * 1.3, (y0 + y1) / 2.0, label,
            ha="right", va="center", fontsize=7.6, color=_DIM_COLOR, fontweight="bold",
        )

    # ── Formas geométricas ────────────────────────────────────────────
    def _draw_rect_section(self, ax, b: float, h: float, fill_color: str):
        rect = Rectangle((0, 0), b, h, facecolor=fill_color, edgecolor=_EDGE_COLOR, linewidth=1.9)
        ax.add_patch(rect)
        span = self._set_padded_bounds(ax, 0, b, 0, h)
        off = span * 0.14
        tick = span * 0.045
        self._draw_dim_v(ax, 0, h, -off, _fmt_m(h), tick)
        self._draw_dim_h(ax, 0, b, -off, _fmt_m(b), tick)
        return _fmt_cm_pair(b, h), ""

    def _draw_l_section(self, ax, b: float, h: float, tf: float, tw: float, fill_color: str):
        pts = [(0, 0), (b, 0), (b, tf), (tw, tf), (tw, h), (0, h)]
        poly = Polygon(pts, closed=True, facecolor=fill_color, edgecolor=_EDGE_COLOR, linewidth=1.8)
        ax.add_patch(poly)
        span = self._set_padded_bounds(ax, 0, b, 0, h)
        off = span * 0.14
        tick = span * 0.045
        self._draw_dim_v(ax, 0, h, -off, _fmt_m(h), tick)
        self._draw_dim_h(ax, 0, b, -off, _fmt_m(b), tick)
        note = f"tf={tf * 100:.0f}, tw={tw * 100:.0f} cm"
        return _fmt_cm_pair(b, h), note

    def _draw_tee_section(self, ax, b: float, h: float, tf: float, tw: float, fill_color: str):
        x_w0 = (b - tw) / 2.0
        x_w1 = (b + tw) / 2.0
        pts = [
            (x_w0, 0), (x_w1, 0), (x_w1, h - tf), (b, h - tf),
            (b, h), (0, h), (0, h - tf), (x_w0, h - tf),
        ]
        poly = Polygon(pts, closed=True, facecolor=fill_color, edgecolor=_EDGE_COLOR, linewidth=1.8)
        ax.add_patch(poly)
        span = self._set_padded_bounds(ax, 0, b, 0, h)
        off = span * 0.14
        tick = span * 0.045
        self._draw_dim_v(ax, 0, h, -off, _fmt_m(h), tick)
        self._draw_dim_h(ax, 0, b, -off, _fmt_m(b), tick)
        note = f"tf={tf * 100:.0f}, tw={tw * 100:.0f} cm"
        return _fmt_cm_pair(b, h), note

    def _draw_i_section(self, ax, b: float, h: float, tf: float, tw: float, fill_color: str):
        x_w0 = (b - tw) / 2.0
        x_w1 = (b + tw) / 2.0
        pts = [
            (0, 0), (b, 0), (b, tf), (x_w1, tf),
            (x_w1, h - tf), (b, h - tf), (b, h), (0, h),
            (0, h - tf), (x_w0, h - tf), (x_w0, tf), (0, tf),
        ]
        poly = Polygon(pts, closed=True, facecolor=fill_color, edgecolor=_EDGE_COLOR, linewidth=1.6)
        ax.add_patch(poly)
        span = self._set_padded_bounds(ax, 0, b, 0, h)
        off = span * 0.14
        tick = span * 0.045
        self._draw_dim_v(ax, 0, h, -off, _fmt_m(h), tick)
        self._draw_dim_h(ax, 0, b, -off, _fmt_m(b), tick)
        note = f"tf={tf * 100:.1f}, tw={tw * 100:.1f} cm"
        return _fmt_cm_pair(b, h), note

    def _draw_box_section(self, ax, b: float, h: float, e: float, fill_color: str):
        outer = Rectangle((0, 0), b, h, facecolor=fill_color, edgecolor=_EDGE_COLOR, linewidth=1.8)
        inner = Rectangle((e, e), b - 2 * e, h - 2 * e, facecolor="white", edgecolor=_EDGE_COLOR, linewidth=1.2)
        ax.add_patch(outer)
        ax.add_patch(inner)
        span = self._set_padded_bounds(ax, 0, b, 0, h)
        off = span * 0.14
        tick = span * 0.045
        self._draw_dim_v(ax, 0, h, -off, _fmt_m(h), tick)
        self._draw_dim_h(ax, 0, b, -off, _fmt_m(b), tick)
        return _fmt_cm_pair(b, h), f"e={e * 100:.1f} cm"

    def _draw_circle_section(self, ax, d: float, tw: Optional[float], fill_color: str):
        r = d / 2.0
        outer = Circle((r, r), r, facecolor=fill_color, edgecolor=_EDGE_COLOR, linewidth=1.8)
        ax.add_patch(outer)
        extra = ""
        if tw and 0 < tw < r:
            inner = Circle((r, r), r - tw, facecolor="white", edgecolor=_EDGE_COLOR, linewidth=1.2)
            ax.add_patch(inner)
            extra = f"e={tw * 100:.1f} cm"
        span = self._set_padded_bounds(ax, 0, d, 0, d)
        off = span * 0.14
        tick = span * 0.045
        self._draw_dim_h(ax, 0, d, -off, f"Ø {_fmt_m(d)}", tick)
        d_cm = d * 100.0
        ds = f"{d_cm:.0f}" if abs(d_cm - round(d_cm)) < 0.05 else f"{d_cm:.1f}"
        return f"(Ø {ds} cm)", extra

    def _draw_wall_section(self, ax, thickness: float, fill_color: str):
        # Corte esquemático horizontal de muro/placa mostrando espesor real y continuidad
        vis_len = max(thickness * 4.2, 0.80)
        rect = Rectangle(
            (0, 0), vis_len, thickness,
            facecolor=fill_color, edgecolor=_EDGE_COLOR, linewidth=1.8,
        )
        ax.add_patch(rect)
        # Símbolos de corte en ambos extremos (muestra longitud variable)
        for x_end in (0.0, vis_len):
            ax.plot(
                [x_end, x_end], [-thickness * 0.25, thickness * 1.25],
                color=_TEXT_MUTED, linestyle="--", linewidth=0.9,
            )
        span = self._set_padded_bounds(ax, 0, vis_len, -thickness * 0.25, thickness * 1.25)
        off = span * 0.12
        tick = span * 0.04
        self._draw_dim_v(ax, 0, thickness, -off, _fmt_m(thickness), tick)
        ax.text(
            vis_len / 2.0, -thickness * 0.55, "L (según planta)",
            ha="center", va="top", fontsize=6.6, color=_TEXT_MUTED, style="italic",
        )
        e_cm = thickness * 100.0
        es = f"{e_cm:.0f}" if abs(e_cm - round(e_cm)) < 0.05 else f"{e_cm:.1f}"
        return f"(e = {es} cm)", "placa / muro"

    def _draw_fallback(self, ax, group) -> str:
        box = Rectangle(
            (0.0, 0.0), 1.0, 0.72,
            facecolor="#f1f5f9", edgecolor=_TEXT_MUTED, linestyle="--", linewidth=1.4,
        )
        ax.add_patch(box)
        dims = getattr(group, "geometry_dims", None) or {}
        area = dims.get("area_m2")
        inner_txt = f"A = {area:.4f} m²" if area else "Geometría\nno acotada"
        ax.text(0.5, 0.36, inner_txt, ha="center", va="center", fontsize=7.8, color=_TEXT_MUTED)
        ax.set_xlim(-0.18, 1.18)
        ax.set_ylim(-0.18, 0.90)
        return str(getattr(group, "dimensions", "N/D") or "N/D")
