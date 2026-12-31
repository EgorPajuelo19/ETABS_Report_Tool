"""
# company_profile.py
Gestión del perfil de empresa (logo y nombre).
Persistencia independiente en company_profile.json.
"""

import json
import os
from utils.paths import COMPANY_PROFILE_PATH
from utils.atomic_io import atomic_write_json


class CompanyProfile:
    """
    Almacena la configuración de branding de la empresa.
    Se guarda/carga desde company_profile.json de forma independiente.
    """
    def __init__(self):
        self.company_name = ""
        self.logo_path = ""

    def to_dict(self):
        """Convierte el objeto a diccionario para guardar en JSON."""
        return {
            "company_name": self.company_name,
            "logo_path": self.logo_path,
        }

    def load_from_dict(self, data):
        """Carga los datos desde un diccionario."""
        self.company_name = data.get("company_name", "")
        self.logo_path = data.get("logo_path", "")

    def save_to_file(self, filepath=None):
        """Guarda la configuración actual en un archivo JSON."""
        if filepath is None:
            filepath = COMPANY_PROFILE_PATH
        try:
            atomic_write_json(filepath, self.to_dict())
            print(f"[SAVE] Perfil de empresa guardado en {filepath}")
        except Exception as e:
            print(f"[ERROR] Error guardando perfil de empresa: {e}")

    @classmethod
    def load_from_file(cls, filepath=None):
        """Crea una instancia nueva cargando datos de un archivo."""
        if filepath is None:
            filepath = COMPANY_PROFILE_PATH
        instance = cls()
        if os.path.exists(filepath):
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                instance.load_from_dict(data)
                print(f"[LOAD] Perfil de empresa recuperado de {filepath}")
            except Exception as e:
                print(f"[WARN] Error leyendo perfil de empresa: {e}")
        return instance
