"""
# report_config.py
Configuración persistente de exportación y portada personalizable para reportes Word/PDF.
Mantiene sincronización con company_profile.json para compatibilidad hacia atrás.
"""
from dataclasses import dataclass, field, asdict
from datetime import datetime
import json
import os
import re
from typing import List, Tuple

from config.company_profile import CompanyProfile
from utils.paths import COMPANY_PROFILE_PATH, REPORT_CONFIG_PATH, REPORTS_DIR
from utils.atomic_io import atomic_write_json


VALID_TEMPLATES = (
    "clasica_borde",        # Ref 1: logo izq + texto der + línea + proyecto/fecha abajo
    "ejecutiva_centrada",   # Ref 2: logo sutil arriba + jerarquía centrada + autoría abajo
    "institucional_barra",  # Ref 3: doble logo + barra lateral vertical + metadatos estructurados
    "personalizada",        # Variante editable libre manteniendo 3D extruido centrado
)

VALID_FORMATS = ("docx", "pdf", "both")
VALID_ALIGNMENTS = ("left", "center", "right")
VALID_ZONES = ("top", "bottom")
VALID_BLOCK_COLORS = ("accent", "dark", "muted")
VALID_BLOCK_KINDS = ("text", "image")
VALID_PREVIEW_THEMES = ("dark", "light")

# Jerarquía tipográfica: atributos que aplica cada estilo rápido del editor
BLOCK_STYLES = {
    "titulo": {"label": "Título", "font_size": 20, "bold": True, "italic": False, "uppercase": True, "color": "accent", "space_after": 8},
    "subtitulo": {"label": "Subtítulo", "font_size": 14, "bold": True, "italic": False, "uppercase": False, "color": "dark", "space_after": 6},
    "etiqueta": {"label": "Etiqueta", "font_size": 9, "bold": False, "italic": False, "uppercase": True, "color": "muted", "space_after": 2},
    "cuerpo": {"label": "Cuerpo", "font_size": 11, "bold": False, "italic": False, "uppercase": False, "color": "dark", "space_after": 4},
    "nota": {"label": "Nota", "font_size": 9, "bold": False, "italic": True, "uppercase": False, "color": "muted", "space_after": 2},
}

TEMPLATE_LABELS = {
    "clasica_borde": "1. Clásica con Encabezado",
    "ejecutiva_centrada": "2. Ejecutiva Centrada",
    "institucional_barra": "3. Institucional con Barra",
    "personalizada": "4. Personalizada",
}

FORMAT_LABELS = {
    "docx": "Word (.docx)",
    "pdf": "PDF (.pdf)",
    "both": "Word + PDF (.docx + .pdf)",
}

_MESES_ES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


def spanish_date_today() -> str:
    """Devuelve la fecha actual en formato español ('29 de diciembre de 2026')."""
    now = datetime.now()
    return f"{now.day} de {_MESES_ES[now.month - 1]} de {now.year}"


def _clamp_int(val, lo: int, hi: int, default: int) -> int:
    try:
        v = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _clamp_float(val, lo: float, hi: float, default: float) -> float:
    try:
        v = float(val)
    except (TypeError, ValueError):
        return default
    return round(max(lo, min(hi, v)), 2)


@dataclass
class CoverTextBlock:
    """Bloque de texto configurable para la portada '4. Personalizada'."""
    text: str = ""
    zone: str = "top"          # 'top' (arriba del 3D) | 'bottom' (abajo del 3D)
    align: str = "center"      # 'left' | 'center' | 'right'
    font_size: int = 12        # pt (8..28)
    bold: bool = False
    italic: bool = False
    uppercase: bool = False
    color: str = "dark"        # 'accent' | 'dark' | 'muted' | '#RRGGBB'
    space_after: int = 4       # pt (0..24)
    icon: str = ""             # nombre de ícono incluido o ruta a SVG/PNG
    kind: str = "text"         # 'text' | 'image' (sello, membrete u otra imagen)
    image_path: str = ""
    image_height_cm: float = 2.0  # 0.8..8.0

    def normalized(self) -> "CoverTextBlock":
        self.text = str(self.text or "")
        self.icon = str(self.icon or "")
        self.image_path = str(self.image_path or "")
        if self.kind not in VALID_BLOCK_KINDS:
            self.kind = "text"
        self.image_height_cm = _clamp_float(self.image_height_cm, 0.8, 8.0, 2.0)
        if self.zone not in VALID_ZONES:
            self.zone = "top"
        if self.align not in VALID_ALIGNMENTS:
            self.align = "center"
        self.font_size = _clamp_int(self.font_size, 8, 28, 12)
        self.bold = bool(self.bold)
        self.italic = bool(self.italic)
        self.uppercase = bool(self.uppercase)
        clr = str(self.color or "dark").strip()
        if clr not in VALID_BLOCK_COLORS and not re.match(r"^#[0-9A-Fa-f]{6}$", clr):
            clr = "dark"
        self.color = clr
        self.space_after = _clamp_int(self.space_after, 0, 24, 4)
        return self

    @classmethod
    def from_dict(cls, data: dict) -> "CoverTextBlock":
        if not isinstance(data, dict):
            return cls()
        known = set(cls.__dataclass_fields__.keys())
        filtered = {k: v for k, v in data.items() if k in known}
        return cls(**filtered).normalized()


def preset_blocks_from_template(template_id: str) -> List[CoverTextBlock]:
    """Devuelve bloques editables inspirados en las 3 portadas de referencia."""
    if template_id == "clasica_borde":
        return [
            CoverTextBlock(text="{company}", zone="top", align="center", font_size=9, bold=False, uppercase=True, color="muted", space_after=8),
            CoverTextBlock(text="MEMORIA DE CÁLCULO ESTRUCTURAL", zone="top", align="center", font_size=20, bold=True, uppercase=True, color="accent", space_after=6),
            CoverTextBlock(text="PROYECTO:", zone="bottom", align="left", font_size=11, bold=True, uppercase=True, color="accent", space_after=2),
            CoverTextBlock(text="“{project}”", zone="bottom", align="center", font_size=13, bold=True, color="dark", space_after=10),
            CoverTextBlock(text="Preparado por: {engineer}", zone="bottom", align="left", font_size=10, color="muted", space_after=2),
            CoverTextBlock(text="{location}  •  {date}", zone="bottom", align="right", font_size=10, bold=True, color="dark", space_after=0),
        ]
    if template_id == "ejecutiva_centrada":
        return [
            CoverTextBlock(text="{project}", zone="top", align="center", font_size=21, bold=True, uppercase=True, color="dark", space_after=6),
            CoverTextBlock(text="{location}", zone="top", align="center", font_size=13, bold=True, uppercase=True, color="muted", space_after=8),
            CoverTextBlock(text="MEMORIA DE CÁLCULO ESTRUCTURAL", zone="top", align="center", font_size=15, bold=True, uppercase=True, color="accent", space_after=6),
            CoverTextBlock(text="Preparado por:", zone="bottom", align="left", font_size=11, bold=True, color="dark", space_after=2),
            CoverTextBlock(text="{company}", zone="bottom", align="left", font_size=11, bold=True, color="accent", space_after=2),
            CoverTextBlock(text="{engineer}  •  {date}", zone="bottom", align="left", font_size=10, color="muted", space_after=0),
        ]
    if template_id == "institucional_barra":
        return [
            CoverTextBlock(text="{company}", zone="top", align="center", font_size=11, bold=True, uppercase=True, color="accent", space_after=8),
            CoverTextBlock(text="MEMORIA DE CÁLCULO ESTRUCTURAL", zone="top", align="center", font_size=15, bold=True, uppercase=True, color="dark", space_after=4),
            CoverTextBlock(text="{project}", zone="top", align="center", font_size=13, bold=True, color="accent", space_after=8),
            CoverTextBlock(text="PREPARADO POR:", zone="top", align="center", font_size=9, uppercase=True, color="muted", space_after=2),
            CoverTextBlock(text="{engineer}", zone="top", align="center", font_size=11, bold=True, color="dark", space_after=4),
            CoverTextBlock(text="Ubicación del proyecto:", zone="bottom", align="center", font_size=10, bold=True, color="dark", space_after=1),
            CoverTextBlock(text="{location}", zone="bottom", align="center", font_size=10, color="dark", space_after=6),
            CoverTextBlock(text="Revisa: {reviewer}", zone="bottom", align="center", font_size=10, color="muted", space_after=8),
            CoverTextBlock(text="{date}", zone="bottom", align="right", font_size=10, bold=True, color="dark", space_after=0),
        ]
    # Base equilibrada por defecto
    return [
        CoverTextBlock(text="{company}", zone="top", align="center", font_size=9, uppercase=True, color="muted", space_after=6),
        CoverTextBlock(text="MEMORIA DE CÁLCULO ESTRUCTURAL", zone="top", align="center", font_size=20, bold=True, uppercase=True, color="accent", space_after=4),
        CoverTextBlock(text="{project}", zone="top", align="center", font_size=13, bold=True, color="dark", space_after=6),
        CoverTextBlock(text="Ubicación: {location}", zone="bottom", align="center", font_size=10, color="dark", space_after=2),
        CoverTextBlock(text="{company}", zone="bottom", align="center", font_size=11, bold=True, color="accent", space_after=2),
        CoverTextBlock(text="Preparado por: {engineer}", zone="bottom", align="center", font_size=10, color="dark", space_after=6),
        CoverTextBlock(text="{date}", zone="bottom", align="right", font_size=10, color="muted", space_after=0),
    ]


def metadata_blocks(zone: str = "bottom", align: str = "left") -> List[CoverTextBlock]:
    """Metadatos del informe con su ícono: norma, proyecto, ubicación, fecha y código."""
    return [
        CoverTextBlock(text=text, icon=icon, zone=zone, align=align, font_size=10, space_after=3)
        for icon, text in (
            ("norma", "Norma: {norm}"),
            ("proyecto", "Proyecto: {project}"),
            ("ubicacion", "Ubicación: {location}"),
            ("fecha", "Fecha: {date}"),
            ("codigo", "Código de informe: {code}"),
        )
    ]


def default_custom_blocks() -> List[CoverTextBlock]:
    return preset_blocks_from_template("personalizada")


@dataclass
class CoverConfig:
    """Opciones de portada personalizable (todas mantienen el edificio 3D extruido centrado)."""
    template_id: str = "clasica_borde"
    title: str = "MEMORIA DE CÁLCULO ESTRUCTURAL"
    subtitle: str = ""
    institution_header: str = ""
    company_name: str = ""
    primary_logo_path: str = ""
    show_primary_logo: bool = True
    primary_logo_align: str = "left"
    primary_logo_scale: float = 1.0
    secondary_logo_path: str = ""
    show_secondary_logo: bool = False
    secondary_logo_align: str = "right"
    secondary_logo_scale: float = 1.0
    show_divider_line: bool = True
    author_label: str = "Preparado por:"
    author_name: str = ""
    reviewer_label: str = "Revisa:"
    reviewer_name: str = ""
    location_text: str = ""
    date_text: str = ""
    accent_color: str = "#003366"
    show_sidebar_bar: bool = False
    sidebar_color: str = "#6B7280"
    sidebar_width_pt: int = 10
    structure_image_path: str = ""
    structure_scale: float = 1.0
    structure_align: str = "center"
    custom_blocks: List[CoverTextBlock] = field(default_factory=default_custom_blocks)

    def normalized(self) -> "CoverConfig":
        """Asegura valores válidos en enums, rangos, bloques y colores hex."""
        if self.template_id not in VALID_TEMPLATES:
            self.template_id = "clasica_borde"
        if not re.match(r"^#[0-9A-Fa-f]{6}$", str(self.accent_color or "")):
            self.accent_color = "#003366"
        if not re.match(r"^#[0-9A-Fa-f]{6}$", str(self.sidebar_color or "")):
            self.sidebar_color = "#6B7280"
        self.show_primary_logo = bool(self.show_primary_logo)
        if self.primary_logo_align not in VALID_ALIGNMENTS:
            self.primary_logo_align = "left"
        self.primary_logo_scale = _clamp_float(self.primary_logo_scale, 0.5, 1.8, 1.0)
        self.show_secondary_logo = bool(self.show_secondary_logo)
        if self.secondary_logo_align not in VALID_ALIGNMENTS:
            self.secondary_logo_align = "right"
        self.secondary_logo_scale = _clamp_float(self.secondary_logo_scale, 0.5, 1.8, 1.0)
        self.show_divider_line = bool(self.show_divider_line)
        self.show_sidebar_bar = bool(self.show_sidebar_bar)
        self.sidebar_width_pt = _clamp_int(self.sidebar_width_pt, 4, 24, 10)
        self.structure_scale = _clamp_float(self.structure_scale, 0.6, 1.3, 1.0)
        if self.structure_align not in VALID_ALIGNMENTS:
            self.structure_align = "center"

        norm_blocks: List[CoverTextBlock] = []
        raw_blocks = self.custom_blocks if isinstance(self.custom_blocks, list) else []
        for item in raw_blocks:
            if isinstance(item, CoverTextBlock):
                norm_blocks.append(item.normalized())
            elif isinstance(item, dict):
                norm_blocks.append(CoverTextBlock.from_dict(item))
        self.custom_blocks = norm_blocks
        return self


@dataclass
class ExportConfig:
    """Configuración general de exportación (carpeta, formato y portada)."""
    default_output_dir: str = REPORTS_DIR
    default_format: str = "docx"
    ask_folder_on_export: bool = False
    cover: CoverConfig = field(default_factory=CoverConfig)
    preview_theme: str = "dark"

    def to_dict(self) -> dict:
        self.cover.normalized()
        fmt = self.default_format if self.default_format in VALID_FORMATS else "docx"
        cover_dict = asdict(self.cover)
        return {
            "version": 2,
            "default_output_dir": self.default_output_dir or REPORTS_DIR,
            "default_format": fmt,
            "ask_folder_on_export": bool(self.ask_folder_on_export),
            "preview_theme": self.preview_theme if self.preview_theme in VALID_PREVIEW_THEMES else "dark",
            "cover": cover_dict,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ExportConfig":
        if not isinstance(data, dict):
            return cls()
        raw_cover = data.get("cover") if isinstance(data.get("cover"), dict) else {}
        known_cover_fields = set(CoverConfig.__dataclass_fields__.keys())
        filtered_cover = {k: v for k, v in raw_cover.items() if k in known_cover_fields}
        # Compatibilidad v1: si falta la clave custom_blocks, sembrar bloques por defecto
        if "custom_blocks" in filtered_cover and isinstance(filtered_cover["custom_blocks"], list):
            filtered_cover["custom_blocks"] = [
                CoverTextBlock.from_dict(b) if isinstance(b, dict) else b
                for b in filtered_cover["custom_blocks"]
            ]
        elif "custom_blocks" in filtered_cover:
            filtered_cover.pop("custom_blocks", None)
        cover = CoverConfig(**filtered_cover).normalized()

        fmt = str(data.get("default_format", "docx")).strip().lower()
        if fmt not in VALID_FORMATS:
            fmt = "docx"

        out_dir = str(data.get("default_output_dir") or REPORTS_DIR).strip() or REPORTS_DIR
        return cls(
            default_output_dir=out_dir,
            default_format=fmt,
            ask_folder_on_export=bool(data.get("ask_folder_on_export", False)),
            cover=cover,
            preview_theme=data.get("preview_theme") if data.get("preview_theme") in VALID_PREVIEW_THEMES else "dark",
        )


class ReportConfigManager:
    """Gestiona persistencia, validación de carpetas y saneamiento de nombres."""

    @staticmethod
    def load(filepath: str = None, company_profile_path: str = None) -> ExportConfig:
        target = filepath or REPORT_CONFIG_PATH
        cp_path = company_profile_path or COMPANY_PROFILE_PATH

        if os.path.exists(target):
            try:
                with open(target, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return ExportConfig.from_dict(data)
            except Exception as e:
                print(f"[WARN] No se pudo leer {target}: {e}")

        # Bootstrap desde company_profile.json si existe
        cfg = ExportConfig()
        try:
            cp = CompanyProfile.load_from_file(cp_path)
            if cp.company_name:
                cfg.cover.company_name = cp.company_name
            if cp.logo_path:
                cfg.cover.primary_logo_path = cp.logo_path
        except Exception:
            pass
        return cfg

    @staticmethod
    def save(config: ExportConfig, filepath: str = None, company_profile_path: str = None) -> bool:
        target = filepath or REPORT_CONFIG_PATH
        cp_path = company_profile_path or COMPANY_PROFILE_PATH
        try:
            parent = os.path.dirname(os.path.abspath(target))
            if parent:
                os.makedirs(parent, exist_ok=True)
            atomic_write_json(target, config.to_dict())
            # Sincronizar branding básico con company_profile.json
            cp = CompanyProfile()
            cp.company_name = config.cover.company_name
            cp.logo_path = config.cover.primary_logo_path
            cp.save_to_file(cp_path)
            return True
        except Exception as e:
            print(f"[ERROR] No se pudo guardar configuración de reporte: {e}")
            return False

    @staticmethod
    def validate_output_dir(directory: str) -> Tuple[bool, str]:
        """Valida que la carpeta exista (o pueda crearse) y permita escritura."""
        if not directory or not str(directory).strip():
            return False, "La ruta de la carpeta de salida está vacía."
        target = os.path.abspath(os.path.expanduser(str(directory).strip()))
        try:
            os.makedirs(target, exist_ok=True)
        except OSError as e:
            return False, f"No se pudo crear la carpeta:\n{target}\n\nDetalle: {e}"
        if not os.path.isdir(target):
            return False, f"La ruta especificada no es una carpeta válida:\n{target}"

        probe = os.path.join(target, ".etabs_write_probe.tmp")
        try:
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(probe)
        except OSError as e:
            return False, f"Sin permisos de escritura en la carpeta:\n{target}\n\nDetalle: {e}"
        return True, target

    @staticmethod
    def sanitize_filename(name: str, fallback: str = "Reporte_Estructural") -> str:
        """Elimina caracteres inválidos para nombres de archivo en Windows."""
        raw = str(name or "").strip()
        # Quitar extensión accidental si fue incluida
        cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", raw)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
        return cleaned if cleaned else fallback
