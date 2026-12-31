"""
# normativa_e030.py
Tablas normativas centralizadas de la NTE E.030 "Diseño Sismorresistente" 2026
(RM N° 183-2026-VIVIENDA). La numeración de tablas y artículos es la de esa versión.
"""

NORMA_LABEL = "E.030-2026"
NORMA_REFERENCIA = 'Norma Técnica E.030 "Diseño Sismorresistente" (RM N° 183-2026-VIVIENDA)'

# Tabla N° 4: Factor de suelo "S" según Zona y Perfil.
# Para S2 y S3 la norma da intervalos: sin medición de Vs30 corresponde el mayor valor (nota (*)).
TABLA_S = {
    0.45: {"S0": 0.80, "S1": 1.00, "S2": 1.10, "S3": 1.20, "S4": None},
    0.35: {"S0": 0.80, "S1": 1.00, "S2": 1.15, "S3": 1.20, "S4": 1.30},
    0.25: {"S0": 0.80, "S1": 1.00, "S2": 1.30, "S3": 1.40, "S4": 1.70},
    0.10: {"S0": 0.80, "S1": 1.00, "S2": 1.30, "S3": 1.60, "S4": 2.40},
}

# Tabla N° 5: Períodos Tp y Tl según Perfil de Suelo (S2 y S3: valores sin medición de Vs30)
TABLA_PERIODOS = {
    "S0": (0.30, 3.00),
    "S1": (0.40, 2.50),
    "S2": (0.60, 2.00),
    "S3": (0.90, 1.60),
    "S4": (1.20, 1.60),
}

# Tabla N° 7: Factor de Uso/Importancia U
TABLA_U = {
    "A - Edificaciones Esenciales": 1.50,
    "B - Edificaciones Importantes": 1.30,
    "C - Edificaciones Comunes": 1.00,
}

# Tabla N° 10: Coeficiente Básico de Reducción R0
TABLA_R0 = {
    "Acero: Pórticos Especiales (SMF)": 8,
    "Acero: Pórticos Intermedios (IMF)": 5,
    "Acero: Pórticos Ordinarios (OMF)": 4,
    "Acero: SCBF": 7,
    "Acero: OCBF": 4,
    "Acero: EBF": 8,
    "Concreto Armado: Pórticos": 8,
    "Concreto Armado: Dual": 7,
    "Concreto Armado: Muros Estructurales": 6,
    "Concreto Armado: Muros de Ductilidad Limitada": 3.5,
    "Albañilería Armada o Confinada": 3,
    "Madera": 7,
}

# Factor para obtener desplazamientos/derivas inelásticos desde el análisis
# elástico con fuerzas reducidas (E.030, Art. 50): 0.75·R regulares, 0.85·R irregulares.
# Se aplica solo cuando el caso elegido NO está ya amplificado (ver DriftAnalysis).
DRIFT_FACTOR_REGULAR = 0.75
DRIFT_FACTOR_IRREGULAR = 0.85

# Tabla N° 14: Límites para la distorsión de entrepiso
DRIFT_LIMITS = {
    "Concreto Armado": 0.007,
    "Acero": 0.010,
    "Albañilería": 0.005,
    "Madera": 0.010,
    "Muros de Ductilidad Limitada": 0.004,
}

# Mapeo inverso de factor Z a etiqueta de Zona Sísmica
ZONA_DESDE_Z = {
    0.45: "Z4",
    0.35: "Z3",
    0.25: "Z2",
    0.10: "Z1",
}


def zona_label_from_z(z_val, default="Z4"):
    """Convierte un factor Z numérico (0.45, 0.35, 0.25, 0.10) a etiqueta ('Z4'..'Z1')."""
    try:
        zf = round(float(z_val), 2)
    except (TypeError, ValueError):
        return default
    return ZONA_DESDE_Z.get(zf, default)

# ---------------------------------------------------------
# IRREGULARIDADES ESTRUCTURALES (Tablas N° 11 y 12)
# Formato: (nombre, valor_factor, tipo)
#   tipo: "por_dir" = checkboxes X e Y separados
#         "ambas"   = un solo checkbox que aplica a ambas direcciones
# ---------------------------------------------------------

IRREG_ALTURA = [
    ("Irregularidad de Rigidez – Piso Blando",     0.75, "por_dir"),
    ("Irregularidades de Resistencia – Piso Débil", 0.75, "por_dir"),
    ("Irregularidad Extrema de Rigidez",            0.50, "por_dir"),
    ("Irregularidad Extrema de Resistencia",        0.50, "por_dir"),
    ("Irregularidad de Masa o Peso",                0.90, "ambas"),
    ("Irregularidad Geométrica Vertical",           0.90, "por_dir"),
    ("Discontinuidad en los Sistemas Resistentes",  0.80, "ambas"),
    ("Discontinuidad Extrema de los Sist. Resist.", 0.60, "ambas"),
]

IRREG_PLANTA = [
    ("Irregularidad Torsional",         0.75, "por_dir"),
    ("Irregularidad Torsional Extrema", 0.60, "por_dir"),
    ("Esquinas Entrantes",              0.90, "por_dir"),
    ("Discontinuidad del Diafragma",    0.85, "ambas"),
    ("Sistemas no Paralelos",           0.90, "por_dir"),
]

# Tabla N° 9: sistemas admitidos en zonas 4, 3 y 2 (zona 1 y categoría C: cualquier sistema).
# La categoría A de la app se evalúa como A2; A1 en zonas 4 y 3 exige aislamiento sísmico.
SISTEMAS_PERMITIDOS = {
    "A": (
        "Acero: SCBF", "Acero: EBF",
        "Concreto Armado: Dual", "Concreto Armado: Muros Estructurales",
        "Albañilería Armada o Confinada",
    ),
    "B": (
        "Acero: Pórticos Especiales (SMF)", "Acero: Pórticos Intermedios (IMF)",
        "Acero: SCBF", "Acero: OCBF", "Acero: EBF",
        "Concreto Armado: Pórticos", "Concreto Armado: Dual", "Concreto Armado: Muros Estructurales",
        "Albañilería Armada o Confinada", "Madera",
    ),
}


def combinar_factores_irregularidad(ia_x, ia_y, ip_x, ip_y):
    """Art. 24.3: para Ia e Ip se toma el menor valor obtenido en las dos direcciones."""
    return min(ia_x, ia_y), min(ip_x, ip_y)


def limite_deriva_de_sistema(sistema):
    """Material de la Tabla N° 14 que corresponde a un sistema de la Tabla N° 10."""
    s = str(sistema)
    if "Ductilidad Limitada" in s:
        return "Muros de Ductilidad Limitada"
    for material in ("Concreto Armado", "Acero", "Albañilería", "Madera"):
        if s.startswith(material):
            return material
    return "Concreto Armado"
