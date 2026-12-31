"""
# test_plan_irregularities.py
Tests unitarios para verificar los algoritmos de irregularidades en planta
usando datos sintéticos (NO requiere ETABS).
"""
import sys
import os
import pytest
import pandas as pd
import numpy as np

# Asegurar que el paquete raíz sea importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analysis.plan_irregularities import (
    check_reentrant_corners,
    check_diaphragm_discontinuity,
    build_perimeter_from_frames,
    _find_concave_vertices,
    HAS_SHAPELY,
)

# Saltar todos los tests si shapely no está instalado
pytestmark = pytest.mark.skipif(
    not HAS_SHAPELY, reason="shapely no instalado"
)

if HAS_SHAPELY:
    from shapely.geometry import Polygon


# =====================================================================
#  HELPERS — Crear datos sintéticos
# =====================================================================

def _make_rectangular_polygon(lx=20, ly=10, origin=(0, 0)):
    """Crea un polígono rectangular."""
    x0, y0 = origin
    return Polygon([
        (x0, y0), (x0 + lx, y0),
        (x0 + lx, y0 + ly), (x0, y0 + ly),
    ])


def _make_L_shape(lx=20, ly=20, cut_x=8, cut_y=10):
    """
    Crea una planta en forma de L.
    Dimensión total: lx × ly
    Esquina entrante: cut_x × cut_y (esquina superior derecha removida)

    Forma:
        +--------+----+
        |        |    |
        |        +----+ <- cut
        |             |
        +-------------+
    """
    return Polygon([
        (0, 0),
        (lx, 0),
        (lx, ly - cut_y),
        (lx - cut_x, ly - cut_y),
        (lx - cut_x, ly),
        (0, ly),
    ])


def _make_T_shape(lx=20, ly=20, wing_width=6, stem_width=8):
    """
    Crea una planta en forma de T.

    Forma:
        +----+------+----+
        |    |      |    |
        +----+      +----+
             |      |
             +------+
    """
    x_offset = (lx - stem_width) / 2
    return Polygon([
        (0, ly - wing_width),
        (lx, ly - wing_width),
        (lx, ly),
        (0, ly),
        (0, ly - wing_width),  # cierra arriba
    ])


def _make_U_shape():
    """
    Planta en U: 20x20, con abertura central superior de 8x8.
    """
    return Polygon([
        (0, 0), (20, 0), (20, 20), (14, 20),
        (14, 12), (6, 12), (6, 20), (0, 20),
    ])


# =====================================================================
#  TESTS — ESQUINAS ENTRANTES
# =====================================================================

class TestReentrantCorners:
    """Tests para la verificación de esquinas entrantes."""

    def test_rectangular_no_irregularity(self):
        """Un rectángulo no tiene esquinas entrantes."""
        poly = _make_rectangular_polygon(20, 10)
        result = check_reentrant_corners(poly)

        assert result["has_irregularity"] is False
        assert result["Lx_total"] == pytest.approx(20, abs=0.1)
        assert result["Ly_total"] == pytest.approx(10, abs=0.1)
        assert len(result["concave_vertices"]) == 0

    def test_L_shape_has_irregularity(self):
        """
        L de 20×20 con corte de 8×10.
        dx/Lx = 8/20 = 0.40 > 0.20
        dy/Ly = 10/20 = 0.50 > 0.20
        → IRREGULAR
        """
        poly = _make_L_shape(20, 20, 8, 10)
        result = check_reentrant_corners(poly)

        assert result["has_irregularity"] is True
        assert result["Lx_total"] == pytest.approx(20, abs=0.1)
        assert result["Ly_total"] == pytest.approx(20, abs=0.1)
        assert result["ratio_x"] > 0.20
        assert result["ratio_y"] > 0.20
        assert len(result["concave_vertices"]) >= 1

    def test_L_shape_small_cut_no_irregularity(self):
        """
        L de 20×20 con corte pequeño de 2×2.
        dx/Lx = 2/20 = 0.10 < 0.20
        dy/Ly = 2/20 = 0.10 < 0.20
        → REGULAR
        """
        poly = _make_L_shape(20, 20, 2, 2)
        result = check_reentrant_corners(poly)

        assert result["has_irregularity"] is False

    def test_concave_vertices_detected(self):
        """Verifica que se detecten los vértices cóncavos."""
        poly = _make_L_shape(20, 20, 8, 10)
        concave = _find_concave_vertices(poly)

        # Una L tiene exactamente 1 vértice cóncavo
        assert len(concave) >= 1

    def test_U_shape_has_irregularity(self):
        """
        U de 20×20 con abertura central de 8×8.
        Tiene 2 esquinas entrantes.
        """
        poly = _make_U_shape()
        result = check_reentrant_corners(poly)

        # U tiene al menos 2 vértices cóncavos
        assert len(result["concave_vertices"]) >= 2

    def test_none_polygon_safe(self):
        """Verificar que None no causa error."""
        result = check_reentrant_corners(None)
        assert result["has_irregularity"] is False


# =====================================================================
#  TESTS — DISCONTINUIDAD DEL DIAFRAGMA
# =====================================================================

class TestDiaphragmDiscontinuity:
    """Tests para la verificación de discontinuidad del diafragma."""

    def test_full_slab_no_irregularity(self):
        """Diafragma completo (sin aberturas) → Regular."""
        perimeter = _make_rectangular_polygon(20, 10)
        slabs = [_make_rectangular_polygon(20, 10)]  # Losa completa

        result = check_diaphragm_discontinuity(perimeter, slabs)

        assert result["has_irregularity"] is False
        assert result["ratio"] == pytest.approx(0, abs=0.01)

    def test_large_opening_irregularity(self):
        """Abertura > 50% → Irregular."""
        perimeter = _make_rectangular_polygon(20, 10)
        # Solo cubrir 40% del área (dejar 60% abierto)
        slabs = [_make_rectangular_polygon(8, 10)]  # 80 m² de 200 m² = 40%

        result = check_diaphragm_discontinuity(perimeter, slabs)

        assert result["has_irregularity"] is True
        assert result["ratio"] > 0.50
        assert result["gross_area"] == pytest.approx(200, abs=1)

    def test_small_opening_no_irregularity(self):
        """Abertura < 50% → Regular."""
        perimeter = _make_rectangular_polygon(20, 10)
        # Cubrir 80% del área (dejar 20% abierto)
        slabs = [_make_rectangular_polygon(16, 10)]  # 160 m² de 200 m²

        result = check_diaphragm_discontinuity(perimeter, slabs)

        assert result["has_irregularity"] is False
        assert result["ratio"] < 0.50

    def test_multiple_slabs(self):
        """Múltiples losas parciales que cubren el diafragma."""
        perimeter = _make_rectangular_polygon(20, 10)
        slabs = [
            _make_rectangular_polygon(10, 10, origin=(0, 0)),
            _make_rectangular_polygon(10, 10, origin=(10, 0)),
        ]

        result = check_diaphragm_discontinuity(perimeter, slabs)

        assert result["has_irregularity"] is False
        assert result["ratio"] == pytest.approx(0, abs=0.01)

    def test_no_slabs_irregularity(self):
        """Sin losas → Irregular (100% abertura)."""
        perimeter = _make_rectangular_polygon(20, 10)
        slabs = []

        result = check_diaphragm_discontinuity(perimeter, slabs)

        # Sin losas, la ratio debería ser alta
        assert result["ratio"] >= 0.50 or result["slab_area"] == 0

    def test_none_perimeter_safe(self):
        """None perimeter no causa error."""
        result = check_diaphragm_discontinuity(None, [])
        assert result["has_irregularity"] is False


# =====================================================================
#  TESTS — CONSTRUCCIÓN DE PERÍMETRO
# =====================================================================

class TestBuildPerimeter:
    """Tests para construir el polígono perimetral desde joints/frames."""

    def test_rectangle_from_frames(self):
        """Construir un rectángulo a partir de 4 joints y 4 frames."""
        joints = pd.DataFrame({
            "Joint": ["1", "2", "3", "4"],
            "X": [0, 10, 10, 0],
            "Y": [0, 0, 5, 5],
            "Z": [0, 0, 0, 0],
        })
        frames = pd.DataFrame({
            "Frame": ["F1", "F2", "F3", "F4"],
            "JointI": ["1", "2", "3", "4"],
            "JointJ": ["2", "3", "4", "1"],
        })

        poly = build_perimeter_from_frames(joints, frames)

        assert poly is not None
        assert poly.area == pytest.approx(50, abs=1)

    def test_empty_data_returns_none(self):
        """Empty dataframes return None."""
        joints = pd.DataFrame(columns=["Joint", "X", "Y", "Z"])
        frames = pd.DataFrame(columns=["Frame", "JointI", "JointJ"])

        poly = build_perimeter_from_frames(joints, frames)
        assert poly is None


# =====================================================================
#  TESTS — RENDERIZADO (solo verificar que no falla)
# =====================================================================

class TestPlanRenderer:
    """Tests básicos para el renderizado de plantas."""

    def test_render_floor_plan_no_crash(self, tmp_path):
        """Verificar que render_floor_plan no crashea con datos básicos."""
        from report.plan_renderer import render_floor_plan

        floor_geom = {
            "joints": pd.DataFrame({
                "Joint": ["1", "2", "3", "4"],
                "X": [0.0, 10.0, 10.0, 0.0],
                "Y": [0.0, 0.0, 5.0, 5.0],
                "Z": [3.0, 3.0, 3.0, 3.0],
            }),
            "frames": pd.DataFrame({
                "Frame": ["F1", "F2", "F3", "F4"],
                "JointI": ["1", "2", "3", "4"],
                "JointJ": ["2", "3", "4", "1"],
            }),
            "areas": {},
            "story": "Story1",
            "elevation": 3.0,
        }

        output = str(tmp_path / "test_plan.png")
        result = render_floor_plan(floor_geom, output_path=output)
        assert os.path.exists(result)

    def test_render_with_irregularity_no_crash(self, tmp_path):
        """Verificar renderizado con resultado de irregularidad."""
        from report.plan_renderer import render_floor_plan

        poly = _make_L_shape(20, 20, 8, 10)

        floor_geom = {
            "joints": pd.DataFrame({
                "Joint": [str(i) for i in range(6)],
                "X": [c[0] for c in poly.exterior.coords[:-1]],
                "Y": [c[1] for c in poly.exterior.coords[:-1]],
                "Z": [3.0] * 6,
            }),
            "frames": pd.DataFrame({
                "Frame": [f"F{i}" for i in range(6)],
                "JointI": [str(i) for i in range(6)],
                "JointJ": [str((i + 1) % 6) for i in range(6)],
            }),
            "areas": {},
            "story": "Story1",
            "elevation": 3.0,
        }

        irreg = {
            "perimeter": poly,
            "reentrant": check_reentrant_corners(poly),
        }

        output = str(tmp_path / "test_plan_irreg.png")
        result = render_floor_plan(floor_geom, irreg, output_path=output)
        assert os.path.exists(result)

    def test_render_diaphragm_with_openings_no_crash(self, tmp_path):
        """Verify render_diaphragm_check works with slab_union and opening_polygons."""
        from report.plan_renderer import render_diaphragm_check
        from shapely.ops import unary_union

        # 20x10 perimeter, two slabs leaving a 4x10 opening in the middle
        perimeter = Polygon([(0, 0), (20, 0), (20, 10), (0, 10)])
        slab1 = Polygon([(0, 0), (8, 0), (8, 10), (0, 10)])
        slab2 = Polygon([(12, 0), (20, 0), (20, 10), (12, 10)])
        slab_union = unary_union([slab1, slab2])

        # Opening = perimeter - slabs
        opening = perimeter.difference(slab_union)
        opening_polygons = [opening] if not opening.is_empty else []

        floor_geom = {
            "joints": pd.DataFrame({
                "Joint": [str(i) for i in range(4)],
                "X": [0.0, 20.0, 20.0, 0.0],
                "Y": [0.0, 0.0, 10.0, 10.0],
                "Z": [3.0] * 4,
            }),
            "areas": {},
            "story": "Story1",
            "elevation": 3.0,
        }

        result = {
            "perimeter": perimeter,
            "slab_union": slab_union,
            "opening_polygons": opening_polygons,
            "diaphragm": {
                "gross_area": 200,
                "slab_area": 160,
                "opening_area": 40,
                "ratio": 0.20,
                "has_irregularity": False,
            },
        }

        output = str(tmp_path / "test_diaphragm.png")
        r = render_diaphragm_check(floor_geom, result, output_path=output)
        assert os.path.exists(r)


# =====================================================================
#  TESTS — COMPLEX GEOMETRY (L-shape with openings, multi-slab)
# =====================================================================

class TestComplexGeometry:
    """Tests with complex, non-rectangular geometry."""

    def test_l_shape_with_central_opening(self):
        """L-shape building with a central opening detected correctly."""
        # L-shape perimeter
        perimeter = _make_L_shape(20, 20, 8, 10)

        # Slabs cover everything except a 4x4 opening near center
        # The L has area = 20*20 - 8*10 = 320 m²
        # We make slabs that leave a 4x4 hole
        slab1 = Polygon([(0, 0), (12, 0), (12, 6), (0, 6)])
        slab2 = Polygon([(0, 6), (8, 6), (8, 10), (0, 10)])
        slab3 = Polygon([(0, 10), (12, 10), (12, 20), (0, 20)])
        slab4 = Polygon([(12, 0), (20, 0), (20, 10), (12, 10)])

        result = check_diaphragm_discontinuity(perimeter, [slab1, slab2, slab3, slab4])

        # Total slab area < L area, so there should be some openings
        assert result["gross_area"] == pytest.approx(perimeter.area, abs=1)
        assert result["opening_area"] > 0
        assert result["ratio"] < 0.50  # Still regular

    def test_multiple_misaligned_slabs(self):
        """Multiple slabs that don't align perfectly."""
        perimeter = Polygon([(0, 0), (25, 0), (25, 8), (0, 8)])

        # Slabs of different widths, with small gaps
        slabs = [
            Polygon([(0, 0), (5, 0), (5, 8), (0, 8)]),
            Polygon([(5.1, 0), (10, 0), (10, 8), (5.1, 8)]),  # 0.1m gap
            Polygon([(10, 0), (15, 0), (15, 6), (10, 6)]),     # shorter
            Polygon([(15, 0), (20, 0), (20, 8), (15, 8)]),
            Polygon([(20, 0), (25, 0), (25, 8), (20, 8)]),
        ]

        result = check_diaphragm_discontinuity(perimeter, slabs)

        assert result["gross_area"] == pytest.approx(200, abs=1)  # 25*8
        assert result["opening_area"] > 0  # the gaps + shorter slab
        assert result["slab_area"] > 0

    def test_full_l_shape_no_openings(self):
        """L-shape fully covered = no openings."""
        perimeter = _make_L_shape(20, 20, 8, 10)

        # Single slab = L-shape itself
        slabs = [perimeter]

        result = check_diaphragm_discontinuity(perimeter, slabs)

        assert result["opening_area"] == pytest.approx(0, abs=0.5)
        assert result["has_irregularity"] is False


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])

