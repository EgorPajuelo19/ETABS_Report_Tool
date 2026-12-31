"""
# exportador.py
Exporta DataFrames del espectro a formato .txt compatible con ETABS.
"""
import os
from typing import Tuple

import pandas as pd

from utils.atomic_io import atomic_target

# Gravedad por unidad de aceleración (mismo valor estándar que usa ETABS)
G_POR_UNIDAD = {"m/s²": 9.80665, "cm/s²": 980.665, "mm/s²": 9806.65}
FRACCION_ORTOGONAL = 0.30  # E.030 Art. 28.1: 100 % en una dirección y 30 % en la perpendicular


def factores_escala_etabs(multiplicar_g: bool, unidad: str) -> Tuple[float, float]:
    """
    Scale Factor del caso espectral para (dirección principal, dirección perpendicular).
    Si el archivo ya incluye g son 1 y 0.3; si está en fracción de g, g y 0.3·g.
    """
    principal = 1.0 if multiplicar_g else G_POR_UNIDAD[unidad]
    return principal, FRACCION_ORTOGONAL * principal


def guardar_para_etabs(df: pd.DataFrame, nombre_archivo: str, carpeta_salida="output", multiplicador=1.0):
    """
    Exporta el DataFrame a un formato .txt compatible con ETABS (Tab separated).
    `multiplicador` se aplica a Sa: 1.0 deja fracciones de g.
    """
    ruta_completa = os.path.join(carpeta_salida, f"{nombre_archivo}.txt")
    salida = df[["Periodo", "Aceleracion"]].copy()
    salida["Aceleracion"] *= multiplicador
    with atomic_target(ruta_completa) as tmp:
        salida.to_csv(tmp, sep='\t', index=False, header=False, float_format='%.6f')
    
    print(f"[EXPORT] Archivo generado exitosamente: {ruta_completa}")
    return ruta_completa
