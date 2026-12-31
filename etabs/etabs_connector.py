
# etabs_connector.py

import time

import comtypes.client

from utils.win_process import is_process_running

class ETABSConnector:
    def __init__(self):
        self.SapModel = None
        self.EtabsObject = None

    def connect(self, max_retries=3, wait_s=1.0):
        """Intenta conectarse a una instancia activa de ETABS. Retorna SapModel."""
        self.release()
        if is_process_running("ETABS.exe") is False:
            raise ConnectionError(
                "ETABS no está abierto.\nAbra ETABS con su modelo cargado y vuelva a pulsar Conectar."
            )

        last_error = None
        for attempt in range(max_retries):
            try:
                helper = comtypes.client.CreateObject('ETABSv1.Helper')
                helper = helper.QueryInterface(comtypes.gen.ETABSv1.cHelper)
                etabs_obj = helper.GetObject("CSI.ETABS.API.ETABSObject")

                if etabs_obj is not None:
                    self.EtabsObject = etabs_obj
                    self.SapModel = etabs_obj.SapModel
                    print("[OK] Conexión con ETABS exitosa.")
                    return self.SapModel
                print(f"[INFO] ETABS no listo ({attempt+1}/{max_retries})...")
            except Exception as e:
                last_error = e
                print(f"[WARN] Intento {attempt+1} falló: {e}")
            if attempt < max_retries - 1:
                time.sleep(wait_s)

        # All attempts exhausted
        msg = (
            "ETABS está abierto pero no respondió a la conexión.\n"
            "Posibles soluciones:\n"
            "  1. Espere a que termine de cargar el modelo o cierre diálogos abiertos en ETABS\n"
            "  2. Ejecute ETABS y esta herramienta con el mismo nivel de permisos\n"
            "  3. Cierre y vuelva a abrir ETABS"
        )
        if last_error:
            msg += f"\n\nDetalle: {last_error}"
        raise ConnectionError(msg)

    def release(self):
        """Suelta las referencias COM (ETABS sigue abierto)."""
        self.SapModel = None
        self.EtabsObject = None

    def is_alive(self):
        """True si ETABS sigue respondiendo a la API."""
        if self.SapModel is None:
            return False
        try:
            self.SapModel.GetPresentUnits()
            return True
        except Exception:
            return False

    def get_cases_without_results(self, names):
        """
        De una lista de casos o combinaciones, devuelve los casos base sin resultados
        (estado distinto de 4 = terminado). Lista vacía si no se puede consultar.
        """
        try:
            ret = self.SapModel.Analyze.GetCaseStatus()
            status = dict(zip(ret[1], ret[2]))
        except Exception as e:
            print(f"[WARN] No se pudo leer el estado de análisis: {e}")
            return []
        missing = []
        for name in names:
            bases = [c[0] for c in self.get_combo_components(name)] or [name]
            for base in bases:
                if base in status and status[base] != 4 and base not in missing:
                    missing.append(base)
        return missing

    def get_combo_components(self, name, _scale=1.0, _depth=0):
        """
        Componentes de una combinación como [(caso, tipo, factor acumulado)], resolviendo
        combinaciones anidadas. Lista vacía si `name` no es combinación o no se puede leer.
        """
        if not self.SapModel or not name or _depth > 5:
            return []
        try:
            ret = self.SapModel.RespCombo.GetCaseList(name)
            if not ret or ret[-1] != 0 or not ret[0]:
                return []
            kinds, names, factors = ret[1], ret[2], ret[3]
        except Exception as e:
            print(f"[WARN] No se pudieron leer los factores de '{name}': {e}")
            return []
        out = []
        for kind, child, sf in zip(kinds, names, factors):
            total = _scale * float(sf)
            if int(kind) == 1:  # eCNameType.LoadCombo
                out.extend(self.get_combo_components(child, total, _depth + 1))
            else:
                out.append((child, self._load_case_type(child), total))
        return out

    def find_scaled_combo(self, case, factor, max_factor=2.0):
        """
        Combinación formada solo por `case` con escala suficiente para el cortante mínimo:
        (nombre, escala) o None. `max_factor` descarta las de deriva (0.75·R u 0.85·R).
        """
        for name in self.get_load_combinations():
            comps = self.get_combo_components(name)
            if len(comps) == 1 and comps[0][0] == case:
                scale = abs(comps[0][2])
                if factor * 0.999 <= scale <= max_factor:
                    return name, scale
        return None

    def snapshot_display_selection(self):
        """Casos y combinaciones marcados por el usuario en 'Show Tables'."""
        try:
            db = self.SapModel.DatabaseTables
            cases = db.GetLoadCasesSelectedForDisplay()
            combos = db.GetLoadCombinationsSelectedForDisplay()
            return list(cases[1] or []), list(combos[1] or [])
        except Exception as e:
            print(f"[WARN] No se pudo leer la selección de tablas: {e}")
            return None

    def restore_display_selection(self, snapshot):
        if not snapshot:
            return
        try:
            db = self.SapModel.DatabaseTables
            db.SetLoadCasesSelectedForDisplay(snapshot[0])
            db.SetLoadCombinationsSelectedForDisplay(snapshot[1])
        except Exception as e:
            print(f"[WARN] No se pudo restaurar la selección de tablas: {e}")

    def get_model(self):
        if self.SapModel is None:
            raise ConnectionError("No hay conexión activa con ETABS.")
        return self.SapModel

    def get_load_combinations(self):
        """Devuelve una lista con los nombres de las combinaciones de carga."""
        if not self.SapModel: return []
        try:
            # 0 = All items
            ret = self.SapModel.RespCombo.GetNameList()
            # ret es una tupla: (NumberNames, MyName, ret)
            # En Python comtypes, a veces devuelve diferente segun la version
            if ret and len(ret) > 1 and ret[0] > 0:
                return list(ret[1])
            return []
        except Exception as e:
            print(f"[WARN] Error obteniendo combinaciones: {e}")
            return []

    # eLoadCaseType de la API de ETABS
    _CASE_TYPES = {1: "LinearStatic", 2: "NonlinearStatic", 3: "Modal", 4: "ResponseSpectrum",
                   5: "LinearHistory", 6: "NonlinearHistory", 7: "LinearDynamic",
                   8: "NonlinearDynamic", 9: "MovingLoad", 10: "Buckling",
                   11: "SteadyState", 12: "PowerSpectralDensity", 13: "LinearStaticMultiStep",
                   14: "HyperStatic"}

    def get_case_kind(self, name):
        """
        Tipo del caso o combinación seleccionado:
        'Combination', 'ResponseSpectrum', 'LinearStatic', ... o 'Unknown'.
        """
        if not self.SapModel or not name:
            return "Unknown"
        key = str(name).strip().lower()
        combos_lower = {str(c).strip().lower() for c in self.get_load_combinations()}
        if key in combos_lower:
            return "Combination"
        return self._load_case_type(name)

    def _load_case_type(self, name):
        try:
            ret = self.SapModel.LoadCases.GetTypeOAPI(name)
            code = ret[0] if isinstance(ret, (list, tuple)) else ret
            return self._CASE_TYPES.get(int(code), "Unknown")
        except Exception as e:
            print(f"[WARN] No se pudo leer el tipo de '{name}': {e}")
            return "Unknown"

    def get_model_key(self):
        """Retorna una clave identificadora del modelo activo en ETABS."""
        if not self.SapModel:
            return ""
        try:
            ret = self.SapModel.GetModelFilename()
            if isinstance(ret, (list, tuple)):
                return str(ret[0]) if ret else str(id(self.SapModel))
            return str(ret) if ret else str(id(self.SapModel))
        except Exception:
            return str(id(self.SapModel))

    def set_units_ton_m(self):
        """
        Fija unidades tonf-m-C (las tablas de la plantilla se leen en t y m). Retorna las previas.
        Lanza RuntimeError si ETABS no las aplica: leer en otras unidades daría resultados falsos.
        """
        prev, detalle = None, ""
        try:
            prev = self.SapModel.GetPresentUnits()
            self.SapModel.SetPresentUnits(12)  # eUnits.Ton_m_C
            if int(self.SapModel.GetPresentUnits()) == 12:
                return prev
        except Exception as e:
            detalle = f"\n\nDetalle: {e}"
        self.restore_units(prev)
        raise RuntimeError(
            "ETABS no aceptó el cambio a unidades tonf-m, necesario para leer los resultados. "
            "Cierre los diálogos abiertos en ETABS y vuelva a intentarlo." + detalle
        )

    def get_acceleration_unit(self):
        """Unidad de aceleración ('m/s²', 'cm/s²' o 'mm/s²') de las unidades activas, o None."""
        try:
            units = int(self.SapModel.GetPresentUnits())
        except Exception:
            return None
        if units in (5, 7, 9, 11):
            return "mm/s²"
        if units in (6, 8, 10, 12):
            return "m/s²"
        return "cm/s²" if units in (13, 14, 15, 16) else None

    def restore_units(self, prev):
        """Devuelve el modelo a sus unidades. False si ETABS no las restauró."""
        if prev is None:
            return True
        try:
            self.SapModel.SetPresentUnits(prev)
            return int(self.SapModel.GetPresentUnits()) == int(prev)
        except Exception as e:
            print(f"[WARN] No se pudieron restaurar las unidades del modelo: {e}")
            return False

    def get_load_cases(self):
        """Devuelve una lista con los nombres de los casos de carga."""
        if not self.SapModel: return []
        try:
            # 0 = All items
            ret = self.SapModel.LoadCases.GetNameList()
            if ret and len(ret) > 1 and ret[0] > 0:
                return list(ret[1])
            return []
        except Exception as e:
            print(f"[WARN] Error obteniendo casos de carga: {e}")
            return []