"""
# table_extractor.py
"""
import pandas as pd
import numpy as np


class TableExtractor:
    # Modelos en los que ya se seleccionaron todos los casos/combinaciones para las tablas
    _selected_models = set()

    def __init__(self, sap_model):
        self.sap_model = sap_model

    @classmethod
    def reset_cache(cls):
        """Limpia la caché de modelos con casos ya seleccionados para tablas."""
        cls._selected_models.clear()

    def _model_cache_key(self):
        model_filename = ""
        try:
            ret = self.sap_model.GetModelFilename()
            if isinstance(ret, (list, tuple)):
                model_filename = str(ret[0]) if ret else ""
            elif ret:
                model_filename = str(ret)
        except Exception:
            model_filename = ""
        return (id(self.sap_model), model_filename)

    def select_all_cases_for_display(self, force=False):
        """
        Las tablas de resultados de ETABS solo traen los casos/combinaciones marcados
        en 'Select Load Cases/Combos' (Display > Show Tables). La plantilla original
        asumía que todos estaban marcados; aquí se marcan todos por API para que
        cualquier caso o combinación elegido en la herramienta tenga resultados.
        """
        key = self._model_cache_key()
        if key in TableExtractor._selected_models and not force:
            return
        try:
            cases = self.sap_model.LoadCases.GetNameList()
            combos = self.sap_model.RespCombo.GetNameList()
            names_c = list(cases[1]) if cases and cases[0] > 0 else []
            names_k = list(combos[1]) if combos and combos[0] > 0 else []
            if names_c:
                self.sap_model.DatabaseTables.SetLoadCasesSelectedForDisplay(names_c)
            if names_k:
                self.sap_model.DatabaseTables.SetLoadCombinationsSelectedForDisplay(names_k)
            TableExtractor._selected_models.add(key)
            print(f"   [INFO] Tablas: {len(names_c)} casos y {len(names_k)} combinaciones seleccionados")
        except Exception as e:
            print(f"[WARN] No se pudieron seleccionar casos/combinaciones para tablas: {e}")

    def get_table(self, table_name, columns_to_keep=None):
        """
        Extrae una tabla de ETABS y devuelve un DataFrame limpio.
        """
        print(f"   ... Extrayendo tabla: {table_name}")
        self.select_all_cases_for_display()
        try:
            table = self.sap_model.DatabaseTables.GetTableForDisplayArray(
                table_name, GroupName=""
            )

            # Verificar si la tabla tiene datos
            if not table or len(table) < 5 or table[2] is None:
                print(f"[WARN] Advertencia: La tabla {table_name} está vacía o no existe.")
                return pd.DataFrame()

            cols = table[2]
            noOfRows = table[3]
            data = table[4]
            if not noOfRows:
                print(f"[WARN] Advertencia: La tabla {table_name} no tiene filas.")
                return pd.DataFrame()

            # Convertir a DataFrame
            df = pd.DataFrame(np.array_split(data, noOfRows))
            df.columns = cols

            # Filtrar columnas si se solicita
            if columns_to_keep:
                # Solo mantenemos las columnas que existen en el DF
                valid_cols = [c for c in columns_to_keep if c in df.columns]
                df = df[valid_cols]

            return df

        except Exception as e:
            print(f"[ERROR] Error extrayendo tabla {table_name}: {e}")
            return pd.DataFrame()
