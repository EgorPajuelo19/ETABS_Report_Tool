"""
# paths.py
"""
import os

# Directorio raíz del proyecto
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Archivos de configuración persistentes
LAST_SESSION_PATH = os.path.join(ROOT_DIR, "last_session.json")
COMPANY_PROFILE_PATH = os.path.join(ROOT_DIR, "company_profile.json")
REPORT_CONFIG_PATH = os.path.join(ROOT_DIR, "report_config.json")

# Carpetas de salida
OUTPUT_DIR = os.path.join(ROOT_DIR, "output")
REPORTS_DIR = os.path.join(OUTPUT_DIR, "reports")
IMAGES_DIR = os.path.join(OUTPUT_DIR, "images")

def get_report_path(filename):
    return os.path.join(REPORTS_DIR, filename)

def get_image_path(filename):
    return os.path.join(IMAGES_DIR, filename)