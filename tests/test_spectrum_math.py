"""
test_spectrum_math.py
Verifica la lógica matemática del módulo de espectro E.030-2025.
Usa la API actual: ParametrosSitio + CalculadoraE030.
"""
import sys
import os

# Añadir raíz al path
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from analysis.spectrum_analysis import ParametrosSitio, CalculadoraE030


def test_factor_c_branches():
    """Verifica las 4 ramas del factor C."""
    print("Test: Ramas del Factor C (E.030-2025)")
    
    params = ParametrosSitio(Z=0.45, U=1.0, S=1.0, Tp=0.4, Tl=2.5, Rx=8.0, Ry=8.0)
    calc = CalculadoraE030(params)
    
    # Rama ascendente: T < 0.2*Tp = 0.08
    T = 0.04
    C = calc._calcular_factor_C(T)
    expected = 1 + 7.5 * (0.04 / 0.4)  # = 1 + 0.75 = 1.75
    print(f"  T={T}s -> C={C:.4f} (esperado: {expected:.4f})")
    assert abs(C - expected) < 0.001, f"Rama ascendente falló: {C} != {expected}"
    
    # Meseta: 0.2*Tp <= T <= Tp
    T = 0.2
    C = calc._calcular_factor_C(T)
    print(f"  T={T}s -> C={C:.4f} (esperado: 2.5)")
    assert abs(C - 2.5) < 0.001, f"Meseta falló: {C} != 2.5"
    
    # Rama descendente 1: Tp < T < Tl
    T = 1.0
    C = calc._calcular_factor_C(T)
    expected = 2.5 * (0.4 / 1.0)  # = 1.0
    print(f"  T={T}s -> C={C:.4f} (esperado: {expected:.4f})")
    assert abs(C - expected) < 0.001, f"Rama descendente 1 falló: {C} != {expected}"
    
    # Rama descendente 2: T > Tl
    T = 5.0
    C = calc._calcular_factor_C(T)
    expected = 2.5 * (0.4 * 2.5) / (5.0 ** 2)  # = 2.5 * 1.0 / 25 = 0.1
    print(f"  T={T}s -> C={C:.4f} (esperado: {expected:.4f})")
    assert abs(C - expected) < 0.001, f"Rama descendente 2 falló: {C} != {expected}"
    
    print("[OK] Test de ramas de C APROBADO.\n")


def test_spectrum_generation():
    """Verifica que el espectro se genere correctamente con valores coherentes."""
    print("Test: Generación de Espectro Sa")
    
    params = ParametrosSitio(Z=0.45, U=1.0, S=1.0, Tp=0.4, Tl=2.5, Rx=8.0, Ry=6.0)
    calc = CalculadoraE030(params)
    
    df_x = calc.generar_espectro("X")
    df_y = calc.generar_espectro("Y")
    
    # Verificar que el DataFrame tiene las columnas correctas
    assert "Periodo" in df_x.columns, "Falta columna 'Periodo'"
    assert "Aceleracion" in df_x.columns, "Falta columna 'Aceleracion'"
    
    # Sa_x en meseta = (0.45 * 1.0 * 2.5 * 1.0) / 8.0 = 0.140625
    sa_max_x = df_x['Aceleracion'].max()
    expected_x = (0.45 * 1.0 * 2.5 * 1.0) / 8.0
    print(f"  Sa_max_X = {sa_max_x:.6f} (esperado: {expected_x:.6f})")
    assert abs(sa_max_x - expected_x) < 0.001, f"Sa max X falló"
    
    # Sa_y en meseta = (0.45 * 1.0 * 2.5 * 1.0) / 6.0 = 0.1875
    sa_max_y = df_y['Aceleracion'].max()
    expected_y = (0.45 * 1.0 * 2.5 * 1.0) / 6.0
    print(f"  Sa_max_Y = {sa_max_y:.6f} (esperado: {expected_y:.6f})")
    assert abs(sa_max_y - expected_y) < 0.001, f"Sa max Y falló"
    
    # Y debe ser mayor que X (menor R -> mayor Sa)
    assert sa_max_y > sa_max_x, "Sa_Y debería ser mayor que Sa_X con menor R"
    
    # Periodos deben empezar en 0
    assert df_x['Periodo'].iloc[0] == 0.0, "Periodo debe empezar en 0"
    
    print("[OK] Test de generacion de espectro APROBADO.\n")


def test_different_rx_ry():
    """Verifica que R distinto en X e Y produzca espectros diferentes."""
    print("Test: Espectros con R diferentes")
    
    params = ParametrosSitio(Z=0.45, U=1.0, S=1.1, Tp=0.6, Tl=3.0, Rx=8.0, Ry=3.0)
    calc = CalculadoraE030(params)
    
    df_x = calc.generar_espectro("X")
    df_y = calc.generar_espectro("Y")
    
    ratio = df_y['Aceleracion'].max() / df_x['Aceleracion'].max()
    expected_ratio = 8.0 / 3.0  # Inversamente proporcional a R
    print(f"  Ratio Sa_Y/Sa_X = {ratio:.4f} (esperado: {expected_ratio:.4f})")
    assert abs(ratio - expected_ratio) < 0.01, f"Ratio falló"
    
    print("[OK] Test de R diferentes APROBADO.\n")


if __name__ == "__main__":
    test_factor_c_branches()
    test_spectrum_generation()
    test_different_rx_ry()
    print("=" * 50)
    print("TODOS LOS TESTS MATEMATICOS APROBADOS [OK]")
