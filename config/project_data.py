"""
# project_data.py
Gestión de metadatos del proyecto (administrativos y de ubicación).
Incluye utilidades para serialización (Guardar/Cargar configuración).
"""

import json
import os
from datetime import datetime
from utils.paths import LAST_SESSION_PATH
from utils.atomic_io import atomic_write_json
from config.normativa_e030 import TABLA_PERIODOS, zona_label_from_z

# Lista constante para estandarizar la entrada de datos en la GUI
DEPARTAMENTOS_PERU = [
    "Amazonas", "Áncash", "Apurímac", "Arequipa", "Ayacucho", "Cajamarca",
    "Callao", "Cusco", "Huancavelica", "Huánuco", "Ica", "Junín",
    "La Libertad", "Lambayeque", "Lima", "Loreto", "Madre de Dios",
    "Moquegua", "Pasco", "Piura", "Puno", "San Martín", "Tacna",
    "Tumbes", "Ucayali"
]

class ProjectMetadata:
    """
    Clase que almacena toda la información administrativa del proyecto.
    Actúa como un objeto de transferencia de datos entre la GUI y el Reporte.
    """
    def __init__(self):
        # Información General
        self.project_name = "Edificio Multifamiliar"
        self.client_name = "Cliente General"
        self.engineer_name = "Ing. Responsable"
        self.code_project = "PROY-001"
        
        # Ubicación
        self.department = "Lima"
        self.province = "Lima"
        self.district = "Cercado"
        
        # Fecha (por defecto hoy)
        self.date = datetime.now().strftime("%d/%m/%Y")
        
        # Configuración Técnica Global
        self.structural_system = "Concreto Armado: Pórticos"
        self.drift_limit = 0.007
        
        # Parámetros Sísmicos (E.030)
        self.seismic_zone = "Z4"
        self.occupancy_category = "C - Edificaciones Comunes"
        self.soil_profile = "S2"
        self.z_factor = 0.45
        
        # Factores dependientes (calculados o manuales)
        self.s_factor = 1.10
        self.tp, self.tl = TABLA_PERIODOS[self.soil_profile]
        self.u_factor = 1.0

        # Sistema Estructural por Dirección
        self.system_x = "Concreto Armado: Pórticos"
        self.system_y = "Concreto Armado: Pórticos"
        self.r0_x = 8.0
        self.r0_y = 8.0

        # Factores de Irregularidad
        self.ia_x = 1.0
        self.ia_y = 1.0
        self.ip_x = 1.0
        self.ip_y = 1.0

        # Estado de checkboxes de irregularidades
        self.checked_ia = {}
        self.checked_ip = {}

        # Parámetros manuales EMS (cuando Suelo S4 en Zona 4)
        self.s_manual = None
        self.tp_manual = None
        self.tl_manual = None

        # Exportación del espectro: multiplicar por g y unidad de aceleración
        self.spectrum_times_g = False
        self.spectrum_unit = "cm/s²"

        # R final = R0 * Ia * Ip (por dirección)
        self.rx = 8.0
        self.ry = 8.0

    def update_location(self, dept, prov, dist):
        """Actualiza los datos de ubicación en bloque."""
        self.department = dept
        self.province = prov
        self.district = dist

    def update_info(self, project, client, engineer, code):
        """Actualiza la información administrativa."""
        self.project_name = project
        self.client_name = client
        self.engineer_name = engineer
        self.code_project = code

    def get_full_location(self):
        """Retorna la ubicación formateada para el reporte."""
        return f"{self.district}, {self.province} - {self.department}"

    def calculate_r(self):
        """Calcula R = R0 * Ia * Ip para cada dirección."""
        self.rx = self.r0_x * self.ia_x * self.ip_x
        self.ry = self.r0_y * self.ia_y * self.ip_y

    # ---------------------------------------------------------
    # PERSISTENCIA (GUARDAR Y CARGAR)
    # ---------------------------------------------------------
    def to_dict(self):
        """Convierte el objeto a diccionario para guardar en JSON."""
        return {
            "project_name": self.project_name,
            "client_name": self.client_name,
            "engineer_name": self.engineer_name,
            "code_project": self.code_project,
            "department": self.department,
            "province": self.province,
            "district": self.district,
            "structural_system": self.structural_system,
            "drift_limit": self.drift_limit,
            "seismic_zone": self.seismic_zone,
            "occupancy_category": self.occupancy_category,
            "soil_profile": self.soil_profile,
            "z_factor": self.z_factor,
            "s_factor": self.s_factor,
            "tp": self.tp,
            "tl": self.tl,
            "u_factor": self.u_factor,
            "system_x": self.system_x,
            "system_y": self.system_y,
            "r0_x": self.r0_x,
            "r0_y": self.r0_y,
            "ia_x": self.ia_x,
            "ia_y": self.ia_y,
            "ip_x": self.ip_x,
            "ip_y": self.ip_y,
            "checked_ia": self.checked_ia,
            "checked_ip": self.checked_ip,
            "s_manual": self.s_manual,
            "tp_manual": self.tp_manual,
            "tl_manual": self.tl_manual,
            "spectrum_times_g": self.spectrum_times_g,
            "spectrum_unit": self.spectrum_unit,
            "rx": self.rx,
            "ry": self.ry,
        }

    def load_from_dict(self, data):
        """Carga los datos desde un diccionario."""
        self.project_name = data.get("project_name", "")
        self.client_name = data.get("client_name", "")
        self.engineer_name = data.get("engineer_name", "")
        self.code_project = data.get("code_project", "")
        
        self.department = data.get("department", "Lima")
        self.province = data.get("province", "")
        self.district = data.get("district", "")
        
        self.structural_system = data.get("structural_system", "Concreto Armado: Pórticos")
        self.drift_limit = data.get("drift_limit", 0.007)
        
        self.seismic_zone = data.get("seismic_zone", "Z4")
        self.occupancy_category = data.get("occupancy_category", "C - Edificaciones Comunes")
        self.soil_profile = data.get("soil_profile", "S2")
        self.z_factor = data.get("z_factor", 0.45)
        self.s_factor = data.get("s_factor", 1.10)
        tp_norma, tl_norma = TABLA_PERIODOS.get(self.soil_profile, TABLA_PERIODOS["S2"])
        self.tp = data.get("tp", tp_norma)
        self.tl = data.get("tl", tl_norma)
        self.u_factor = data.get("u_factor", 1.0)

        self.system_x = data.get("system_x", "Concreto Armado: Pórticos")
        self.system_y = data.get("system_y", "Concreto Armado: Pórticos")
        self.r0_x = data.get("r0_x", 8.0)
        self.r0_y = data.get("r0_y", 8.0)

        raw_zone = data.get("seismic_zone", "")
        if raw_zone in {"Z1", "Z2", "Z3", "Z4"}:
            self.seismic_zone = raw_zone
        else:
            self.seismic_zone = zona_label_from_z(self.z_factor)

        self.ia_x = data.get("ia_x", 1.0)
        self.ia_y = data.get("ia_y", 1.0)
        self.ip_x = data.get("ip_x", 1.0)
        self.ip_y = data.get("ip_y", 1.0)

        self.checked_ia = data.get("checked_ia", {}) or {}
        self.checked_ip = data.get("checked_ip", {}) or {}

        self.s_manual = data.get("s_manual", None)
        self.tp_manual = data.get("tp_manual", None)
        self.tl_manual = data.get("tl_manual", None)

        self.spectrum_times_g = bool(data.get("spectrum_times_g", False))
        unit = data.get("spectrum_unit")
        self.spectrum_unit = unit if unit in ("m/s²", "cm/s²", "mm/s²") else "cm/s²"

        self.rx = data.get("rx", 8.0)
        self.ry = data.get("ry", 8.0)

    def save_to_file(self, filepath=None):
        """Guarda la configuración actual en un archivo JSON."""
        if filepath is None:
            filepath = LAST_SESSION_PATH
        try:
            atomic_write_json(filepath, self.to_dict())
            print(f"[SAVE] Datos del proyecto guardados en {filepath}")
        except Exception as e:
            print(f"[ERROR] Error guardando datos: {e}")

    @classmethod
    def load_from_file(cls, filepath=None):
        """Crea una instancia nueva cargando datos de un archivo."""
        if filepath is None:
            filepath = LAST_SESSION_PATH
        instance = cls()
        if os.path.exists(filepath):
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                instance.load_from_dict(data)
                print(f"[LOAD] Datos recuperados de {filepath}")
            except Exception as e:
                print(f"[WARN] Error leyendo archivo guardado: {e}")
        return instance