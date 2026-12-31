"""
# generar_espectros_lote.py
Genera espectros E.030 (motor CalculadoraE030 de esta herramienta) para VARIOS casos
a la vez, sin abrir la interfaz. Útil cuando un proyecto tiene varios bloques o módulos.

Uso:
    python generar_espectros_lote.py <config.json> [carpeta_salida]

config.json:
{
  "ubicacion": {"departamento": "UCAYALI", "provincia": "CORONEL PORTILLO", "distrito": "CAMPOVERDE"},
  "suelo": "S2",
  "categoria": "A - Edificaciones Esenciales",
  "T_max": 10.0,
  "casos": [
    {"nombre": "MOD-01", "sistema_x": "Concreto Armado: Dual", "sistema_y": "Concreto Armado: Dual",
     "ia_x": 1.0, "ia_y": 1.0, "ip_x": 1.0, "ip_y": 1.0},
    ...
  ]
}
Cada caso puede sobrescribir cualquier dato general (Z, U, S, Tp, Tl, suelo, categoria, R0_x, R0_y).

Salida por caso: Espectro_<nombre>_X.txt / _Y.txt (Period vs Value, en g, sin encabezado,
listo para ETABS) y Espectro_<nombre>.png; además resumen_espectros.csv con los parámetros
y los avisos de las Tablas N° 9 y N° 13 (sistema o irregularidad no permitidos).
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from analysis.spectrum_analysis import ParametrosSitio, CalculadoraE030
from analysis.normative_checks import verificar_restriccion_irregularidad, verificar_sistema_permitido
from config.normativa_e030 import (
    TABLA_S, TABLA_PERIODOS, TABLA_U, TABLA_R0, combinar_factores_irregularidad,
)
from database.gestor_db import GestorBaseDatos
from utils.exportador import guardar_para_etabs


def avisos_normativos(categoria, z, sistemas, ia, ip):
    """Sistema (Tabla N° 9) e irregularidades (Tabla N° 13) no permitidos. No detienen el cálculo."""
    avisos = [verificar_sistema_permitido(categoria, z, s) for s in dict.fromkeys(sistemas) if s]
    # Ia o Ip ≤ 0.60 solo lo dan las irregularidades extremas (Tablas N° 11 y N° 12)
    avisos.append(verificar_restriccion_irregularidad(categoria, z, min(ia, ip) < 1.0, min(ia, ip) <= 0.60))
    return [a for a in avisos if a]


def resolver_parametros(general, caso):
    d = {**general, **caso}
    z = d.get("Z")
    if z is None:
        u = d["ubicacion"]
        z = GestorBaseDatos().obtener_info_zona(u["departamento"].upper(), u["provincia"].upper(),
                                                 u["distrito"].upper())
        if not z:
            raise ValueError(f"Distrito no encontrado en BD_Zonificacion: {u}")
    suelo = d["suelo"]
    s = d.get("S", TABLA_S[z][suelo])
    if s is None:
        raise ValueError(f"El perfil {suelo} no está permitido en la zona Z={z} (Tabla N°4)")
    tp, tl = TABLA_PERIODOS[suelo]
    tp, tl = d.get("Tp", tp), d.get("Tl", tl)
    u = d.get("U", TABLA_U[d["categoria"]])
    r0x = d.get("R0_x", TABLA_R0[d["sistema_x"]])
    r0y = d.get("R0_y", TABLA_R0[d["sistema_y"]])
    ia_x, ia_y = d.get("ia_x", 1.0), d.get("ia_y", 1.0)
    ip_x, ip_y = d.get("ip_x", 1.0), d.get("ip_y", 1.0)
    ia, ip = combinar_factores_irregularidad(ia_x, ia_y, ip_x, ip_y)  # Art. 24.3
    avisos = avisos_normativos(d.get("categoria", ""), z, (d.get("sistema_x"), d.get("sistema_y")), ia, ip)
    return dict(nombre=d["nombre"], Z=z, U=u, S=s, suelo=suelo, Tp=tp, Tl=tl,
                sistema_x=d.get("sistema_x", ""), sistema_y=d.get("sistema_y", ""),
                R0_x=r0x, R0_y=r0y, Ia_x=ia_x, Ia_y=ia_y, Ip_x=ip_x, Ip_y=ip_y,
                Ia=ia, Ip=ip,
                Rx=r0x * ia * ip, Ry=r0y * ia * ip, T_max=d.get("T_max", 10.0),
                avisos=" ".join(avisos))


def graficar(p, df_x, df_y, ruta):
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(df_x["Periodo"], df_x["Aceleracion"], color="#0f4c75", lw=2.5, label=f"X-X (R={p['Rx']:.2f})")
    ax.plot(df_y["Periodo"], df_y["Aceleracion"], color="#c0392b", lw=2.0, ls="--", label=f"Y-Y (R={p['Ry']:.2f})")
    ax.axvline(p["Tp"], color="r", ls=":", alpha=.6)
    ax.axvline(p["Tl"], color="g", ls=":", alpha=.6)
    ax.set_title(f"Espectro E.030 — {p['nombre']}\nZ={p['Z']} U={p['U']} S={p['S']} "
                 f"({p['suelo']}) Tp={p['Tp']} Tl={p['Tl']}", fontsize=11)
    ax.set_xlabel("Periodo T (s)")
    ax.set_ylabel("Sa (g)")
    ax.set_xlim(0, p["T_max"])
    ax.grid(True, ls="--", alpha=.6)
    ax.legend()
    fig.tight_layout()
    fig.savefig(ruta, dpi=150)
    plt.close(fig)


def main(cfg_path, out_dir=None):
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(cfg_path)), "salida")
    os.makedirs(out_dir, exist_ok=True)
    general = {k: v for k, v in cfg.items() if k != "casos"}
    filas = []
    for caso in cfg["casos"]:
        p = resolver_parametros(general, caso)
        calc = CalculadoraE030(ParametrosSitio(p["Z"], p["U"], p["S"], p["Tp"], p["Tl"], p["Rx"], p["Ry"]))
        df_x = calc.generar_espectro("X", p["T_max"])
        df_y = calc.generar_espectro("Y", p["T_max"])
        fx = guardar_para_etabs(df_x, f"Espectro_{p['nombre']}_X", out_dir)
        fy = guardar_para_etabs(df_y, f"Espectro_{p['nombre']}_Y", out_dir)
        graficar(p, df_x, df_y, os.path.join(out_dir, f"Espectro_{p['nombre']}.png"))
        p.update(Sa_max_X=df_x["Aceleracion"].max(), Sa_max_Y=df_y["Aceleracion"].max(),
                 n_puntos=len(df_x), archivo_X=os.path.basename(fx), archivo_Y=os.path.basename(fy))
        filas.append(p)
        print(f"[OK] {p['nombre']}: Z={p['Z']} U={p['U']} S={p['S']} Tp={p['Tp']} Tl={p['Tl']} "
              f"Rx={p['Rx']:.2f} Ry={p['Ry']:.2f} -> Sa_max X={p['Sa_max_X']:.4f}g Y={p['Sa_max_Y']:.4f}g")
        if p["avisos"]:
            print(f"[AVISO] {p['nombre']}: {p['avisos']}")
    pd.DataFrame(filas).to_csv(os.path.join(out_dir, "resumen_espectros.csv"), index=False, encoding="utf-8-sig")
    return filas


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
