"""
# normative_checks.py
Reglas de la NTE E.030-2026 que cruzan datos del proyecto con el modelo ETABS.
Funciones puras (sin UI ni COM): reciben valores ya leídos y devuelven mensajes o números.
"""
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from config.normativa_e030 import (
    DRIFT_FACTOR_IRREGULAR,
    DRIFT_FACTOR_REGULAR,
    SISTEMAS_PERMITIDOS,
    zona_label_from_z,
)

GRAVEDAD_M_S2 = 9.80665


def _categoria(categoria: str) -> str:
    return str(categoria or "").strip()[:1].upper()


def verificar_sistema_permitido(categoria: str, z: float, sistema: str) -> Optional[str]:
    """Art. 21, Tabla N° 9. Devuelve un mensaje si el sistema no se admite."""
    cat, zona = _categoria(categoria), zona_label_from_z(z, default="")
    permitidos = SISTEMAS_PERMITIDOS.get(cat)
    if zona == "Z1" or permitidos is None or sistema in permitidos:
        return None
    return (
        f"El sistema '{sistema}' no está admitido para categoría {cat} en zona {zona} "
        f"(E.030 Art. 21, Tabla N° 9)."
    )


def verificar_restriccion_irregularidad(
    categoria: str, z: float, hay_irregularidad: bool, hay_extrema: bool,
    n_pisos: Optional[int] = None, altura_m: Optional[float] = None,
) -> Optional[str]:
    """Art. 25, Tabla N° 13. Devuelve un mensaje si la irregularidad está prohibida."""
    cat, zona = _categoria(categoria), zona_label_from_z(z, default="")
    ref = f"categoría {cat} en zona {zona} (E.030 Art. 25, Tabla N° 13)"
    if not zona:
        return None
    if cat == "A" and zona != "Z1":
        return f"No se permiten irregularidades para {ref}." if (hay_irregularidad or hay_extrema) else None
    if not hay_extrema:
        return None
    if cat == "A" or (cat == "B" and zona != "Z1") or (cat == "C" and zona in ("Z4", "Z3")):
        return f"No se permiten irregularidades extremas para {ref}."
    if cat == "C" and zona == "Z2":
        bajo = (n_pisos is not None and n_pisos <= 2) or (altura_m is not None and altura_m <= 8.0)
        return None if bajo else (
            f"No se permiten irregularidades extremas para {ref}, salvo hasta 2 pisos u 8 m de altura."
        )
    return None


def factor_deriva_normativo(r: float, irregular: bool) -> float:
    """Art. 50: 0.75·R para estructuras regulares y 0.85·R para irregulares."""
    return (DRIFT_FACTOR_IRREGULAR if irregular else DRIFT_FACTOR_REGULAR) * r


def factor_deriva_combinacion(
    componentes: Sequence[Tuple[str, str, float]], objetivo: float,
) -> Tuple[float, str]:
    """
    Factor adicional para que una combinación alcance el factor normativo `objetivo`.

    `componentes`: lista (caso, tipo, factor de escala) de la combinación.
    Nunca reduce una combinación que ya amplifica más que la norma (factor mínimo 1.0).
    Devuelve (factor, aviso); aviso vacío si la combinación ya coincide con la norma.
    """
    sismicos = [c for c in componentes if c[1] == "ResponseSpectrum"] or list(componentes)
    escala = max((abs(float(c[2])) for c in sismicos), default=0.0)
    if escala <= 0:
        return 1.0, (
            "No se pudo leer el factor de escala de la combinación; se asumió ya amplificada (×1.0). "
            "Verifique que incluya 0.75·R o 0.85·R."
        )
    if abs(escala - objetivo) <= 0.01 * objetivo:
        return 1.0, ""
    if escala > objetivo:
        return 1.0, (
            f"La combinación amplifica ×{escala:.3f}, más que el ×{objetivo:.3f} de la norma; "
            "se mantuvo por ser conservador."
        )
    factor = objetivo / escala
    return factor, (
        f"La combinación amplifica ×{escala:.3f} y la norma pide ×{objetivo:.3f} con el R declarado; la app "
        f"multiplicó la deriva de ETABS por ×{factor:.3f}. Corrija en ETABS el factor de la combinación a "
        f"{objetivo:.3f}, o el sistema estructural en la app si el espectro se generó con otro R."
    )


def sa_maxima_funcion(tablas: Sequence[pd.DataFrame], funcion: str) -> Optional[float]:
    """Mayor ordenada de una función espectral en las tablas 'Functions - Response Spectrum - *'."""
    for df in tablas:
        if df is None or df.empty or not {"Name", "Value"} <= set(df.columns):
            continue
        vals = pd.to_numeric(df.loc[df["Name"] == funcion, "Value"], errors="coerce").dropna()
        if not vals.empty:
            return float(vals.max())
    return None


def causa_escala_espectro(razon: float) -> str:
    """
    Explica una razón (Sa de ETABS / Sa declarada) que delata un error de unidades o de g.
    Devuelve '' si la razón no corresponde a ninguno de esos casos.
    """
    def _es(valor):
        return abs(razon / valor - 1.0) < 0.005

    corregir = (
        f"Multiplique por {1 / razon:.4g} el Scale Factor de U1 y U2 en este caso" if razon > 0 else ""
    )
    if any(_es(10.0 ** n) for n in (-3, -2, -1, 1, 2, 3)):
        return (
            f"La razón es {razon:.4g}: el archivo y el Scale Factor están en unidades distintas (mm, cm o m). "
            f"{corregir}, o exporte el espectro en la unidad con que escribió los factores."
        )
    for g in (9.80665, 980.665, 9806.65):
        if _es(g):
            return f"La razón es g: la gravedad está aplicada dos veces, en el archivo y en el Scale Factor. {corregir}."
        if _es(1.0 / g):
            return f"La razón es 1/g: falta aplicar la gravedad. {corregir}, o exporte marcando 'Multiplicar por g'."
    return ""


def auditar_caso_espectral(
    df_casos: pd.DataFrame, caso: str, direccion: str,
    sa_esperada_g: Optional[float] = None, tablas_funcion: Sequence[pd.DataFrame] = (),
) -> List[str]:
    """
    Revisa un caso de 'Load Case Definitions - Response Spectrum' (lectura en tonf-m):
    100 % + 30 % (Art. 28.1), excentricidad de 5 % (Art. 45) y Sa máxima declarada.
    """
    if df_casos is None or df_casos.empty or not {"Name", "LoadName"} <= set(df_casos.columns):
        return []
    filas = df_casos[df_casos["Name"].astype(str).str.strip() == str(caso).strip()]
    if filas.empty:
        return []
    msgs: List[str] = []
    principal, ortogonal = ("U1", "U2") if direccion == "X" else ("U2", "U1")
    cargas = set(filas["LoadName"].dropna().astype(str))
    if principal not in cargas:
        msgs.append(f"'{caso}' no aplica {principal}: no corresponde al sismo en {direccion}.")
    if ortogonal not in cargas:
        msgs.append(
            f"'{caso}' solo aplica el sismo en una dirección. La E.030 (Art. 28.1 y 43) pide combinar "
            f"100 % en {direccion} con 30 % en la perpendicular ({ortogonal})."
        )
    elif principal in cargas and "TransAccSF" in filas.columns:
        sf = pd.to_numeric(filas["TransAccSF"], errors="coerce").abs().groupby(filas["LoadName"]).max()
        if sf[principal] > 0 and abs(sf[ortogonal] / sf[principal] - 0.30) > 0.01:
            msgs.append(
                f"'{caso}' usa {sf[ortogonal] / sf[principal]:.0%} del sismo en {ortogonal}; "
                "la E.030 (Art. 28.1) pide 30 %."
            )
    if "EccenRatio" in filas.columns:
        ecc = pd.to_numeric(filas["EccenRatio"], errors="coerce").dropna()
        if ecc.empty or ecc.max() < 0.05 - 1e-6:
            msgs.append(f"'{caso}' no incluye la excentricidad accidental de 5 % (Art. 45).")
    if sa_esperada_g and {"Function", "TransAccSF"} <= set(filas.columns):
        fila = filas[filas["LoadName"] == principal]
        if not fila.empty:
            sa = sa_maxima_funcion(tablas_funcion, fila.iloc[0]["Function"])
            sf = pd.to_numeric(fila["TransAccSF"], errors="coerce").iloc[0]
            if sa is not None and pd.notna(sf):
                sa_g = sa * float(sf) / GRAVEDAD_M_S2
                if abs(sa_g - sa_esperada_g) > 0.03 * sa_esperada_g:
                    causa = causa_escala_espectro(sa_g / sa_esperada_g) or (
                        "Actualice la función espectral o los parámetros (Z, U, S, R)."
                    )
                    msgs.append(
                        f"El espectro de '{caso}' en ETABS llega a Sa = {sa_g:.4f} g y el declarado en la app "
                        f"a {sa_esperada_g:.4f} g. {causa}"
                    )
    return msgs


def factor_c_estatico(t: float, tp: float, tl: float) -> float:
    """C para el cortante estático: 2.5 en todo el rango 0 ≤ T ≤ TP (Art. 18.3)."""
    if t <= tp:
        return 2.5
    return 2.5 * tp / t if t < tl else 2.5 * tp * tl / t ** 2


def verificar_cortante_minimo(
    z: float, u: float, s: float, tp: float, tl: float, r: float,
    t: float, peso: float, v_dinamico: float, irregular: bool,
) -> Dict[str, float]:
    """Art. 34 y 44: V dinámico ≥ 80 % (regular) o 90 % (irregular) del V estático; C/R ≥ 0.11."""
    c_r = max(factor_c_estatico(t, tp, tl) / r, 0.11)
    v_est = z * u * s * c_r * peso
    v_min = (0.90 if irregular else 0.80) * v_est
    return {
        "v_estatico": v_est, "v_minimo": v_min, "v_dinamico": v_dinamico,
        "factor_escala": max(1.0, v_min / v_dinamico) if v_dinamico > 0 else float("inf"),
        "cumple": v_dinamico >= v_min,
    }


def factores_detectados(irreg_results: dict) -> Tuple[float, float, List[str]]:
    """Ia e Ip que resultan de lo detectado en ETABS, y los nombres de esas irregularidades."""
    altura = {
        "rigidez": (0.75, 0.50, "piso blando"),
        "masa": (0.90, 0.90, "masa o peso"),
        "geometria_vertical": (0.90, 0.90, "geometría vertical"),
    }
    planta = {
        "torsion": (0.75, 0.60, "torsión"),
        "esquinas_entrantes": (0.90, 0.90, "esquinas entrantes"),
        "discontinuidad_diafragma": (0.85, 0.85, "discontinuidad del diafragma"),
    }
    ia = ip = 1.0
    nombres: List[str] = []
    for key, res in (irreg_results or {}).items():
        base = str(key).removesuffix("_X").removesuffix("_Y")
        spec = altura.get(base) or planta.get(base)
        if spec is None or not isinstance(res, dict):
            continue
        extrema = bool(res.get("has_extreme"))
        if not (extrema or res.get("has_irregularity")):
            continue
        val = spec[1] if extrema else spec[0]
        if base in altura:
            ia = min(ia, val)
        else:
            ip = min(ip, val)
        nombre = spec[2] + (" extrema" if extrema else "")
        if nombre not in nombres:
            nombres.append(nombre)
    return ia, ip, nombres
