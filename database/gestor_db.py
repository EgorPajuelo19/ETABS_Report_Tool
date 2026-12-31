"""
# gestor_db.py
# Clase para manejar la lectura de la base de datos de zonificación sísmica.
"""
import pandas as pd
import os

class GestorBaseDatos:
    """
    Clase para manejar la lectura de la base de datos Excel de zonificación.
    Incluye lógica de rutas relativa robusta y métodos de filtrado.
    """
    # Diferencias del Excel respecto al Anexo II de la E.030-2026
    _ALIAS_PROVINCIA = {"CARLOS F. FITZCARRALD": "CARLOS FERMÍN FITZCARRALD"}
    _DISTRITOS_ANEXO_II = (("LORETO", "MARISCAL RAMÓN CASTILLA", "SANTA ROSA", "1"),)

    def __init__(self, nombre_archivo_excel="BD_Zonificacion.xlsx"):
        # Lógica robusta para encontrar el archivo
        directorio_actual = os.path.dirname(os.path.abspath(__file__))
        ruta_proyecto = os.path.dirname(directorio_actual)
        self.ruta_completa = os.path.join(ruta_proyecto, "data", nombre_archivo_excel)
        
        # print(f"[DEBUG] Buscando archivo en: {self.ruta_completa}")
        
        if not os.path.exists(self.ruta_completa):
            raise FileNotFoundError(
                f"[ERROR CRITICO] No se encuentra el archivo: {self.ruta_completa}"
            )

        try:
            # dtype=str asegura que códigos como '01' no se conviertan en 1
            self.df = pd.read_excel(self.ruta_completa, dtype=str)
            self._normalizar_datos()
            
            # Mapa de Zonas E.030
            self.mapa_z = {
                "4": 0.45,
                "3": 0.35,
                "2": 0.25,
                "1": 0.10,
            }
            
        except Exception as e:
            raise ValueError(f"[ERROR DB] Fallo al leer Excel: {e}")

    def _normalizar_datos(self):
        """Limpia espacios y convierte a mayúsculas para búsquedas exactas."""
        cols_clave = ['DEPARTAMENTO', 'PROVINCIA', 'DISTRITO']
        for col in cols_clave:
            if col in self.df.columns:
                self.df[col] = (
                    self.df[col].str.upper().str.replace(r"\s+", " ", regex=True).str.strip()
                )
        if set(cols_clave) <= set(self.df.columns):
            self.df['PROVINCIA'] = self.df['PROVINCIA'].replace(self._ALIAS_PROVINCIA)
            existentes = set(map(tuple, self.df[cols_clave].values))
            faltan = [f for f in self._DISTRITOS_ANEXO_II if f[:3] not in existentes]
            if faltan and 'ZONA' in self.df.columns:
                extra = pd.DataFrame(faltan, columns=cols_clave + ['ZONA'])
                self.df = pd.concat([self.df, extra], ignore_index=True)

    def obtener_departamentos(self):
        """Retorna lista única ordenada de departamentos."""
        if 'DEPARTAMENTO' not in self.df.columns:
            return []
        return sorted(self.df['DEPARTAMENTO'].dropna().unique())

    def obtener_provincias(self, dep):
        """Retorna lista de provincias filtrada por departamento."""
        filtro = self.df[self.df['DEPARTAMENTO'] == dep]
        return sorted(filtro['PROVINCIA'].dropna().unique())

    def obtener_distritos(self, dep, prov):
        """Retorna lista de distritos filtrada por provincia."""
        filtro = self.df[
            (self.df['DEPARTAMENTO'] == dep) & 
            (self.df['PROVINCIA'] == prov)
        ]
        return sorted(filtro['DISTRITO'].dropna().unique())

    def obtener_info_zona(self, dep, prov, dist):
        """Busca el factor Z numérico para un distrito específico."""
        fila = self.df[
            (self.df['DEPARTAMENTO'] == dep) & 
            (self.df['PROVINCIA'] == prov) & 
            (self.df['DISTRITO'] == dist)
        ]
        
        if fila.empty:
            return 0.0
        
        zona_str = fila.iloc[0]['ZONA']
        return self.mapa_z.get(zona_str, 0.0)
