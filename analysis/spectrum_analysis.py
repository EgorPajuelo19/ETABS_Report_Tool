"""
# spectrum_analysis.py
Módulo para la generación del Espectro de Diseño según NTE E.030-2026.
Incluye las 4 ramas del factor C (ascendente, meseta, descendente 1, descendente 2).
"""
import numpy as np
import pandas as pd
from dataclasses import dataclass
from utils.paths import get_image_path


@dataclass
class ParametrosSitio:
    """
    Objeto que almacena los parámetros de diseño sísmico según E.030.
    """
    Z: float   # Factor de zona
    U: float   # Factor de uso e importancia
    S: float   # Factor de suelo
    Tp: float  # Periodo corto del suelo
    Tl: float  # Periodo largo del suelo
    Rx: float  # Coeficiente de reducción (R0 * Ia * Ip) para X
    Ry: float  # Coeficiente de reducción (R0 * Ia * Ip) para Y

    def __post_init__(self):
        if self.Rx <= 0 or self.Ry <= 0:
            raise ValueError("El coeficiente R debe ser mayor a 0.")
        if self.Z <= 0:
            raise ValueError("El factor Z debe ser positivo.")
        if self.U <= 0 or self.S <= 0:
            raise ValueError("Los factores U y S deben ser positivos.")
        if not 0 < self.Tp < self.Tl:
            raise ValueError(f"Se requiere 0 < Tp < Tl (Tp={self.Tp}, Tl={self.Tl}).")


class CalculadoraE030:
    """Motor de cálculo del espectro E.030-2026."""

    def __init__(self, parametros: ParametrosSitio):
        self.p = parametros

    def _calcular_factor_C(self, T):
        """
        Calcula C según la Tabla N° 6 (Art. 18).
        Incluye la nueva rama ascendente para periodos cortos.
        """
        Tp = self.p.Tp
        Tl = self.p.Tl

        if T <= 0:
            return 1.0

        # CASO 1: Periodos muy cortos (Rama ascendente) T < 0.2 Tp
        if T < 0.2 * Tp:
            return 1 + 7.5 * (T / Tp)
        
        # CASO 2: Plataforma (Meseta) 0.2 Tp <= T <= Tp
        elif T <= Tp:
            return 2.5
        
        # CASO 3: Rama descendente 1 (Tp < T < Tl)
        elif T < Tl:
            return 2.5 * (Tp / T)
        
        # CASO 4: Rama descendente 2 (T > Tl)
        else:
            return 2.5 * (Tp * Tl) / (T ** 2)

    def generar_espectro(self, direccion="X", T_max=10.0):
        """
        Genera el DataFrame con Periodo vs Aceleración (Sa).
        Usa dt=0.02 de 0.00 a 0.20 y dt=0.05 hasta T_max, e incluye siempre los
        quiebres 0.2·Tp, Tp y Tl: ETABS interpola linealmente entre los puntos.
        """
        p1 = np.arange(10) * 0.02
        p2 = 0.20 + np.arange(int(round((T_max - 0.20) / 0.05)) + 1) * 0.05
        quiebres = [t for t in (0.2 * self.p.Tp, self.p.Tp, self.p.Tl) if t <= T_max]
        periodos = np.unique(np.round(np.concatenate([p1, p2, quiebres]), 6))
        
        R_actual = self.p.Rx if direccion == "X" else self.p.Ry
        
        aceleraciones = []
        g = 1.0  # Trabajamos en fracción de g para ETABS

        for T in periodos:
            C = self._calcular_factor_C(T)
            Sa = (self.p.Z * self.p.U * C * self.p.S * g) / R_actual
            aceleraciones.append(Sa)

        return pd.DataFrame({
            'Periodo': periodos,
            'Aceleracion': aceleraciones
        })

    def plot_spectrum(self, metadata, filename="Espectro_E030.png"):
        """Genera y guarda el gráfico del espectro para el reporte."""
        import matplotlib.pyplot as plt

        df_x = self.generar_espectro("X")
        df_y = self.generar_espectro("Y")
        
        path = get_image_path(filename)
        
        fig, ax = plt.subplots(figsize=(8, 5))
        
        ax.plot(df_x['Periodo'], df_x['Aceleracion'], 
                color='#0f4c75', linewidth=2.5, 
                label=f'Espectro X-X (R={self.p.Rx:.2f})')
        ax.plot(df_y['Periodo'], df_y['Aceleracion'], 
                color='#c0392b', linewidth=2.0, linestyle='--',
                label=f'Espectro Y-Y (R={self.p.Ry:.2f})')
        
        # Decoración
        ax.set_title(
            f"Espectro de Pseudo-Aceleraciones (NTE E.030-2026)\n"
            f"Z={self.p.Z} U={self.p.U} S={self.p.S}",
            fontsize=11
        )
        ax.set_xlabel("Periodo T (s)", fontsize=10)
        ax.set_ylabel("Pseudo-Aceleración Sa (g)", fontsize=10)
        ax.grid(True, linestyle="--", alpha=0.6)
        ax.set_xlim(0, 10)
        max_sa = max(df_x['Aceleracion'].max(), df_y['Aceleracion'].max())
        ax.set_ylim(0, max_sa * 1.15)
        ax.legend()
        
        # Marcar Tp y Tl
        ax.axvline(x=self.p.Tp, color='r', linestyle=':', alpha=0.6)
        ax.axvline(x=self.p.Tl, color='g', linestyle=':', alpha=0.6)
        ax.text(self.p.Tp, max_sa * 0.5, f" Tp={self.p.Tp}s", color='r', rotation=90)
        ax.text(self.p.Tl, max_sa * 0.5, f" Tl={self.p.Tl}s", color='g', rotation=90)
        
        plt.tight_layout()
        plt.savefig(path, dpi=150)
        plt.close()
        
        return path
