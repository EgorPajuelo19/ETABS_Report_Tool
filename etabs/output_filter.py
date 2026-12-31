"""
# output_filter.py
Selección genérica de resultados de ETABS para CUALQUIER caso o combinación de carga.

Las tablas de ETABS (Story Drifts, Story Forces, Story Stiffness, Pier Forces,
Story Max Over Avg Drifts, ...) traen una o varias filas por piso según el tipo
de caso seleccionado:

  - Caso estático lineal / combinación lineal ........ StepType vacío (1 fila)
  - Espectro de respuesta / combinación con espectro .. StepType = "Max"
  - Envolvente (Envelope) ............................. StepType = "Max" y "Min"
  - Modal, tiempo-historia, multi-paso, no lineal ..... StepType = "Mode" / "Step By Step" / números

La plantilla original solo funcionaba si existía StepType = "Max" (caso espectral).
Aquí se reduce cualquiera de esos formatos a UNA fila por grupo (ej. por piso)
tomando el valor de mayor magnitud (envolvente en valor absoluto).
"""
import pandas as pd

OUTPUT_COLS = ("OutputCase", "Output Case")
STEP_COLS = ("StepType", "Step Type")


def find_col(df, candidates):
    """Devuelve el primer nombre de columna existente de la lista."""
    for c in candidates:
        if c in df.columns:
            return c
    return None


def match_case(df, case):
    """
    Filtra las filas del caso/combinación `case`.
    Coincidencia exacta y, si no hay, sin distinguir mayúsculas ni espacios.
    """
    if not case:
        return df
    col = find_col(df, OUTPUT_COLS)
    if col is None:
        return df
    out = df[df[col] == case]
    if out.empty:
        key = str(case).strip().lower()
        out = df[df[col].astype(str).str.strip().str.lower() == key]
    return out


def available_cases(df):
    col = find_col(df, OUTPUT_COLS)
    return [] if col is None else df[col].dropna().unique().tolist()


def step_kind(df):
    """Describe el tipo de resultado presente (para mensajes de log)."""
    col = find_col(df, STEP_COLS)
    if col is None:
        return "sin StepType"
    vals = set(df[col].fillna("").astype(str).str.strip().unique())
    if vals <= {""}:
        return "estático / combinación lineal"
    if vals == {"Max"}:
        return "espectral (Max)"
    if {"Max", "Min"} <= vals:
        return "envolvente (Max/Min)"
    return "multi-paso (" + ", ".join(sorted(v for v in vals if v)[:4]) + ")"


def reduce_steps(df, group_cols, value_cols, signed_cols=()):
    """
    Reduce a una fila por grupo tomando, para cada columna de `value_cols`,
    el valor de mayor magnitud (|x|) entre todos los pasos (Max, Min, modos, pasos).

    - Los valores se devuelven en valor absoluto, salvo las columnas de `signed_cols`
      (se conserva el signo del valor de mayor magnitud).
    - Se mantiene el orden de aparición de los grupos (ETABS lista de arriba hacia abajo).
    - Las demás columnas se toman de la primera fila del grupo.
    """
    if df.empty:
        return df
    group_cols = [c for c in group_cols if c in df.columns]
    value_cols = [c for c in value_cols if c in df.columns]
    work = df.copy()
    for c in value_cols:
        work[c] = pd.to_numeric(work[c], errors="coerce")
    if not group_cols:
        group_cols = ["__all__"]
        work["__all__"] = 0

    order = work[group_cols].drop_duplicates().reset_index(drop=True)
    first = work.drop_duplicates(subset=group_cols, keep="first").set_index(group_cols)
    for c in value_cols:
        idx = work[c].abs().groupby([work[g] for g in group_cols]).idxmax().dropna()
        vals = work.loc[idx.values, group_cols + [c]].set_index(group_cols)[c]
        first[c] = vals if c in signed_cols else vals.abs()
    out = order.merge(first.reset_index(), on=group_cols, how="left")
    if "__all__" in out.columns:
        out = out.drop(columns="__all__")
    return out


def select_results(df, case, group_cols, value_cols, signed_cols=(), log=print):
    """
    Atajo: filtra por caso/combinación y reduce los pasos a una fila por grupo.
    Retorna un DataFrame vacío (y lo informa) si el caso no existe en la tabla.
    """
    sub = match_case(df, case)
    if case and sub.empty:
        log(f"   [WARN] '{case}' no tiene resultados en esta tabla. "
            f"Casos disponibles: {available_cases(df)}")
        return sub
    if log:
        log(f"   [INFO] '{case}': resultados de tipo {step_kind(sub)}")
    return reduce_steps(sub, group_cols, value_cols, signed_cols)
