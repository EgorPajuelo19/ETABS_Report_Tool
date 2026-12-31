"""
# main_window.py
# Interfaz Gráfica Principal Unificada (PyQt6) – v4.0 Premium UI.
# Rediseño: Arquitectura de 3 zonas con navegación lateral y Dashboards contextuales.
"""
import sys
import os
import re
import traceback
from datetime import datetime

import copy
import filecmp
import shutil
import tempfile
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QMessageBox, QFrame, QStackedWidget, QStatusBar, QSplitter,
    QTableWidgetItem, QFileDialog, QColorDialog
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QColor, QBrush, QPixmap, QImage

# Integración Matplotlib con PyQt6
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

# Módulos del proyecto
from config.project_data import ProjectMetadata
from config.company_profile import CompanyProfile
from config.report_config import (
    BLOCK_STYLES, ReportConfigManager, ExportConfig, CoverConfig, CoverTextBlock,
    metadata_blocks, preset_blocks_from_template, TEMPLATE_LABELS, FORMAT_LABELS,
)
from config.normativa_e030 import (
    IRREG_ALTURA, IRREG_PLANTA, TABLA_R0, TABLA_U, TABLA_S, TABLA_PERIODOS,
    DRIFT_LIMITS, NORMA_LABEL, zona_label_from_z, combinar_factores_irregularidad,
    limite_deriva_de_sistema,
)
from utils.atomic_io import atomic_target
from utils.exportador import G_POR_UNIDAD, guardar_para_etabs
from utils.paths import (
    LAST_SESSION_PATH, COMPANY_PROFILE_PATH, REPORT_CONFIG_PATH, IMAGES_DIR,
    get_image_path,
)
from database.gestor_db import GestorBaseDatos
from analysis.spectrum_analysis import ParametrosSitio, CalculadoraE030
from analysis.irregularity_analysis import IrregularityAnalysis
from analysis.drift_analysis import DriftAnalysis
from analysis.modal_analysis import ModalAnalysis
from analysis.system_classification import SystemClassification
from analysis.etabs_audit import EtabsAudit
from analysis.normative_checks import (
    factor_deriva_combinacion, factor_deriva_normativo, factores_detectados,
    verificar_restriccion_irregularidad, verificar_sistema_permitido,
)
from analysis.structural_elements_extractor import StructuralElementsExtractor
from etabs.etabs_connector import ETABSConnector
from etabs.table_extractor import TableExtractor
from report.report_builder import ReportBuilder
from report.report_models import (
    ReportPayload, ReportSectionsSelection, build_traceability_matrix,
)
from report.image_utils import (
    resolve_image_path,
    render_3d_structure_from_geometry,
    render_structure_placeholder,
    capture_etabs_viewport,
)
from report.cover_icons import ICON_LABELS
from report.cover_layout import compute_cover_layout
from report.cover_preview import (
    apply_preview_theme,
    render_cover_preview_image,
    render_document_preview_html,
    resolve_block_text,
)
from report.graph_exporter import (
    export_context_graphs, export_modal_graphs, shade_stiffness_zones,
)
from report.section_cut_renderer import SectionCutRenderer
from analysis.conclusions_engine import generar_textos_conclusiones

# GUI Components
from gui.styles import APP_STYLESHEET
from gui.pdf_worker import PdfPreviewWorker
from gui.spectrum_export_dialog import SpectrumExportDialog, scale_factor_help
from gui.widgets import StatusBadge, SummaryItem, SummaryDivider
from gui.ui_pages import (
    SidebarWidget, LocationPage, StructurePage, 
    IrregularitiesPage, EtabsPage, ReportPage
)

def _placeholder_path():
    path = os.path.join(tempfile.gettempdir(), "etabs_cover_placeholder.png")
    if not os.path.isfile(path):
        render_structure_placeholder(path)
    return path


class MplCanvas(FigureCanvas):
    """Lienzo para gráficos matplotlib embebido."""
    def __init__(self, parent=None, width=5, height=4, dpi=100):
        self.fig = Figure(figsize=(width, height), dpi=dpi,
                          facecolor='#161b22', edgecolor='#30363d')
        self.axes = self.fig.add_subplot(111)
        self.axes.set_facecolor('#0d1117')
        self.axes.tick_params(colors='#8b949e')
        for spine in self.axes.spines.values():
            spine.set_color('#30363d')
        self.axes.xaxis.label.set_color('#8b949e')
        self.axes.yaxis.label.set_color('#8b949e')
        self.axes.title.set_color('#e6edf3')
        self.axes.grid(True, color='#21262d', linewidth=0.5, alpha=0.5)
        super().__init__(self.fig)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ETABS Report Tool – Suite v4.0 | " + NORMA_LABEL)
        self.setMinimumSize(1024, 640)
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(1380, max(1024, int(avail.width() * 0.90)))
            h = min(820, max(640, int(avail.height() * 0.88)))
            self.resize(w, h)
            self.move(
                avail.left() + (avail.width() - w) // 2,
                avail.top() + (avail.height() - h) // 2,
            )
        else:
            self.resize(1280, 760)
        
        # --- Lógica ---
        self.metadata = ProjectMetadata.load_from_file(LAST_SESSION_PATH)
        self.company_profile = CompanyProfile.load_from_file(COMPANY_PROFILE_PATH)
        self.report_config = ReportConfigManager.load(REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self.sap_model = None
        self.connector = None
        self.df_resultado_x = None
        self.df_resultado_y = None
        self._last_irreg_results = {}
        self._last_drift_results = {}
        self._last_system_results = {}
        self._last_modal_results = None
        self._last_elements_results = None
        self._last_cases_used = {}
        self._is_ems_mode = False
        # Estado del borrador temporal (Borrador -> Previsualizar -> Exportar)
        self._draft_dir = None
        self._draft_docx_path = None
        self._draft_payload = None
        self._draft_graph_images = {}
        self._draft_warnings = []
        self._draft_dirty = True
        self._draft_pdf_path = None
        self._draft_html = ""
        self._pdf_worker = None
        # Avisos de la última verificación y configuración con la que se hizo
        self._audit_warnings = []
        self._verified_with = None
        self._results_model_key = None
        self._drift_notes = {}
        self._graph_timer = QTimer(self)
        self._graph_timer.setSingleShot(True)
        self._graph_timer.setInterval(200)
        self._graph_timer.timeout.connect(self._update_graph)
        
        self._db_error = ""
        try:
            self.db = GestorBaseDatos("BD_Zonificacion.xlsx")
        except Exception as e:
            self.db = None
            self._db_error = str(e)
            print(f"Error BD: {e}")
            QTimer.singleShot(0, self._warn_db_unavailable)

        # --- UI Setup ---
        self.setStyleSheet(APP_STYLESHEET)
        self._init_ui()
        self._setup_connections()
        self._load_initial_data()
        
        # Inject graph canvas into the first page on startup
        self._on_page_changed(0)
        
        # Trigger initial calculation and spectrum plot
        self._actualizar_resumen()
        self._update_graph()

    def _init_ui(self):
        """Construye la arquitectura Header + Sidebar + Stack."""
        central = QWidget()
        self.setCentralWidget(central)
        
        # Layout Principal (Vertical)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        
        # 1. HEADER
        self._create_header(root_layout)
        
        # 2. BODY (Sidebar + Stack)
        body_widget = QWidget()
        body_layout = QHBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        
        # Sidebar
        self.sidebar = SidebarWidget()
        body_layout.addWidget(self.sidebar)
        
        # Stack Central
        self.stack = QStackedWidget()
        
        # --- PAGINAS ---
        # Shared Graph Canvas
        self.graph_canvas = MplCanvas(self)
        
        self.page_loc = LocationPage()
        self.page_struc = StructurePage()
        self.page_irreg = IrregularitiesPage()
        self.page_etabs = EtabsPage()
        self.page_report = ReportPage()
        
        # Dedicated graph canvas for Irregularities page
        self.irreg_graph_canvas = MplCanvas(self, width=5, height=4, dpi=100)
        self.page_irreg.right_layout.addWidget(self.irreg_graph_canvas)
        
        # Contextual graph canvas for ETABS page
        self.etabs_graph_canvas = MplCanvas(self, width=6, height=3, dpi=100)
        self.page_etabs.ctx_canvas = self.etabs_graph_canvas
        self.page_etabs.ctx_placeholder.hide()
        self.page_etabs.ctx_graph_layout.addWidget(self.etabs_graph_canvas)
        self._draw_empty_ctx_placeholder()
        
        self.stack.addWidget(self.page_loc)   # Index 0
        self.stack.addWidget(self.page_struc) # Index 1
        self.stack.addWidget(self.page_irreg) # Index 2
        self.stack.addWidget(self.page_etabs) # Index 3
        self.stack.addWidget(self.page_report)# Index 4
        
        body_layout.addWidget(self.stack)
        root_layout.addWidget(body_widget, 1)

        # 3. FOOTER (Resumen R)
        self._create_footer(root_layout)

    def _create_header(self, layout):
        header = QFrame()
        header.setObjectName("header_bar")
        header.setFixedHeight(56)
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(20, 0, 20, 0)
        
        title = QLabel("ETABS Report Tool")
        title.setObjectName("header_title")
        subtitle = QLabel("  |  v4.0 Premium")
        subtitle.setStyleSheet("color: #8b949e; font-size: 14px;")
        
        h_lay.addWidget(title)
        h_lay.addWidget(subtitle)
        h_lay.addStretch()
        
        # Chips de Resumen (Static)
        self.chip_z = self._create_chip("Z: -")
        self.chip_s = self._create_chip("S: -")
        h_lay.addWidget(self.chip_z)
        h_lay.addWidget(self.chip_s)
        
        h_lay.addSpacing(20)
        self.badge_app_status = StatusBadge("disconnected") # Global status if needed
        h_lay.addWidget(self.badge_app_status)
        
        layout.addWidget(header)

    def _create_chip(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet("""
            background-color: #21262d; color: #58a6ff; 
            padding: 4px 12px; border-radius: 12px; 
            font-family: 'Consolas'; font-weight: bold; font-size: 12px;
        """)
        return lbl

    def _create_footer(self, layout):
        footer = QFrame()
        footer.setObjectName("summary_bar")
        footer.setFixedHeight(50)
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(20, 0, 20, 0)
        
        lbl_head = QLabel("FACTORES DE REDUCCIÓN (R) EN TIEMPO REAL:")
        lbl_head.setStyleSheet("font-weight: bold; color: #8b949e; font-size: 11px;")
        f_lay.addWidget(lbl_head)
        f_lay.addSpacing(10)
        
        self.sum_rx = QLabel("Rx: -")
        self.sum_ry = QLabel("Ry: -")
        # Style dynamic
        style_r = "color: #e6edf3; font-weight: bold; font-size: 14px; padding: 0 10px;"
        self.sum_rx.setStyleSheet(style_r)
        self.sum_ry.setStyleSheet(style_r)
        
        f_lay.addWidget(self.sum_rx)
        f_lay.addWidget(self.sum_ry)
        f_lay.addStretch()
        
        layout.addWidget(footer)

    # ==================================================================
    #   CONNECTIONS & LOGIC
    # ==================================================================
    def _setup_connections(self):
        # Sidebar Navigation
        self.sidebar.currentRowChanged.connect(self._on_page_changed)
        
        # Page 1: Location Inputs
        self.page_loc.combo_dep.currentTextChanged.connect(self._on_dep_changed)
        self.page_loc.combo_prov.currentTextChanged.connect(self._on_prov_changed)
        self.page_loc.combo_dist.currentTextChanged.connect(self._on_dist_changed)
        self.page_loc.combo_perfil.currentTextChanged.connect(self._update_site_params)
        self.page_loc.combo_categoria.currentTextChanged.connect(self._update_site_params)
        self.page_loc.txt_s.textChanged.connect(self._on_manual_site_param_changed)
        self.page_loc.txt_tp.textChanged.connect(self._on_manual_site_param_changed)
        self.page_loc.txt_tl.textChanged.connect(self._on_manual_site_param_changed)
        self.page_loc.btn_graficar.clicked.connect(self._update_graph)
        self.page_loc.btn_export_txt.clicked.connect(self._export_spectrum_txt)
        
        for le in (self.page_loc.txt_project, self.page_loc.txt_client,
                   self.page_loc.txt_engineer, self.page_loc.txt_code):
            le.textChanged.connect(self._on_project_info_changed)

        # Page 2: Structure Inputs
        self.page_struc.combo_sistema_x.currentTextChanged.connect(self._actualizar_resumen)
        self.page_struc.combo_sistema_y.currentTextChanged.connect(self._actualizar_resumen)
        for combo in (self.page_struc.combo_sistema_x, self.page_struc.combo_sistema_y):
            combo.currentTextChanged.connect(self._sync_drift_material)
        self.page_struc.btn_graficar.clicked.connect(self._update_graph)
        self.page_struc.btn_export_txt.clicked.connect(self._export_spectrum_txt)
        
        # Page 3: Irregularities
        self._populate_irregularities_matrix()
        self.page_irreg.btn_recalc.clicked.connect(self._update_graph)
        self.page_irreg.btn_export_txt.clicked.connect(self._export_spectrum_txt)
        
        # Page 4: ETABS
        self.page_etabs.btn_connect.clicked.connect(self.connect_etabs)
        self.page_etabs.btn_verify.clicked.connect(self.verify_from_etabs)
        self._init_etabs_result_tabs()
        self.page_etabs.active_result_changed.connect(self._update_context_graph)
        self.page_etabs.combo_material.currentTextChanged.connect(
            lambda: self._update_context_graph(
                self.page_etabs.get_active_result_key() or ""
            )
        )

        # Page 5: Report (Cover Editor + Live Preview + Draft->Export Flow)
        pr = self.page_report
        pr.btn_preview.clicked.connect(self.generate_report_draft)
        pr.btn_export.clicked.connect(self.export_report_final)
        pr.btn_select_logo.clicked.connect(self._select_logo)
        pr.btn_clear_logo.clicked.connect(self._clear_logo)
        pr.btn_select_logo2.clicked.connect(self._select_secondary_logo)
        pr.btn_clear_logo2.clicked.connect(self._clear_secondary_logo)
        pr.btn_capture_etabs.clicked.connect(self._capture_etabs_cover)
        pr.btn_select_struct_img.clicked.connect(self._select_structure_image)
        pr.btn_auto_3d.clicked.connect(self._render_auto_3d_cover)
        pr.btn_clear_struct_img.clicked.connect(self._clear_structure_image)
        pr.btn_accent_color.clicked.connect(self._pick_accent_color)
        pr.btn_sidebar_color.clicked.connect(self._pick_sidebar_color)
        pr.btn_browse_output_dir.clicked.connect(self._browse_default_output_dir)

        pr.combo_template.currentIndexChanged.connect(self._on_cover_config_changed)
        pr.combo_export_format.currentIndexChanged.connect(self._on_export_prefs_changed)
        pr.chk_ask_folder.stateChanged.connect(self._on_export_prefs_changed)
        pr.chk_secondary_logo.stateChanged.connect(self._on_cover_config_changed)
        pr.chk_sidebar_bar.stateChanged.connect(self._on_cover_config_changed)
        for le in (
            pr.txt_cover_title, pr.txt_cover_subtitle, pr.txt_institution_header,
            pr.txt_company_name, pr.txt_cover_location, pr.txt_cover_date,
            pr.txt_cover_author, pr.txt_cover_reviewer,
        ):
            le.textChanged.connect(self._on_cover_config_changed)
        for chk in (pr.chk_spectrum, pr.chk_modal, pr.chk_drifts, pr.chk_irreg, pr.chk_system, pr.chk_elements):
            chk.stateChanged.connect(self._mark_draft_dirty)

        # Controles del Editor Libre (4. Personalizada)
        pr.chk_primary_logo.stateChanged.connect(self._on_cover_config_changed)
        pr.chk_divider_line.stateChanged.connect(self._on_cover_config_changed)
        pr.combo_logo1_align.currentIndexChanged.connect(self._on_cover_config_changed)
        pr.combo_logo2_align.currentIndexChanged.connect(self._on_cover_config_changed)
        pr.spin_logo1_scale.valueChanged.connect(self._on_cover_config_changed)
        pr.spin_logo2_scale.valueChanged.connect(self._on_cover_config_changed)
        pr.spin_sidebar_width.valueChanged.connect(self._on_cover_config_changed)
        pr.spin_struct_scale.valueChanged.connect(self._on_cover_config_changed)
        pr.combo_struct_align.currentIndexChanged.connect(self._on_cover_config_changed)
        pr.btn_block_add_image.clicked.connect(self._add_image_block)
        pr.btn_block_add_meta.clicked.connect(self._add_metadata_blocks)
        pr.btn_block_image.clicked.connect(self._pick_block_image)
        pr.spin_block_image_h.valueChanged.connect(self._on_custom_block_edited)
        pr.spin_block_space.valueChanged.connect(self._on_custom_block_edited)
        pr.combo_block_style.activated.connect(self._apply_block_style)
        pr.combo_block_icon.activated.connect(self._on_block_icon_chosen)
        pr.list_cover_blocks.model().rowsMoved.connect(self._on_blocks_dragged)
        pr.btn_faithful.clicked.connect(self._start_faithful_preview)
        pr.btn_theme.clicked.connect(self._toggle_preview_theme)

        pr.btn_seed_ref1.clicked.connect(lambda: self._seed_custom_blocks("clasica_borde"))
        pr.btn_seed_ref2.clicked.connect(lambda: self._seed_custom_blocks("ejecutiva_centrada"))
        pr.btn_seed_ref3.clicked.connect(lambda: self._seed_custom_blocks("institucional_barra"))
        pr.list_cover_blocks.currentRowChanged.connect(self._on_custom_block_selected)
        pr.btn_block_add.clicked.connect(self._add_custom_block)
        pr.btn_block_remove.clicked.connect(self._remove_custom_block)
        pr.btn_block_up.clicked.connect(lambda: self._move_custom_block(-1))
        pr.btn_block_down.clicked.connect(lambda: self._move_custom_block(1))

        pr.txt_block_text.textChanged.connect(self._on_custom_block_edited)
        pr.combo_block_zone.currentIndexChanged.connect(self._on_custom_block_edited)
        pr.combo_block_align.currentIndexChanged.connect(self._on_custom_block_edited)
        pr.spin_block_size.valueChanged.connect(self._on_custom_block_edited)
        pr.combo_block_color.currentIndexChanged.connect(self._on_custom_block_edited)
        pr.chk_block_bold.stateChanged.connect(self._on_custom_block_edited)
        pr.chk_block_italic.stateChanged.connect(self._on_custom_block_edited)
        pr.chk_block_upper.stateChanged.connect(self._on_custom_block_edited)

    def _on_page_changed(self, index):
        self.stack.setCurrentIndex(index)
        
        # Handle Graph Canvas Reparenting
        if index == 0: # Location
            self.page_loc.right_layout.addWidget(self.graph_canvas)
            self.graph_canvas.show()
        elif index == 1: # Structure
            self.page_struc.right_layout.addWidget(self.graph_canvas)
            self.graph_canvas.show()
        elif index == 2: # Irregularities — spectrum is on its own dedicated canvas
            self.graph_canvas.setParent(None)
        else:
            # Hide if not needed to save resources or just leave it dettached
            self.graph_canvas.setParent(None) 
            
    @staticmethod
    def _set_combo_text_ci(combo, target):
        """Selecciona un elemento de QComboBox sin distinguir mayúsculas ni espacios."""
        if not target:
            return False
        key = str(target).strip().upper()
        for idx in range(combo.count()):
            if combo.itemText(idx).strip().upper() == key:
                combo.setCurrentIndex(idx)
                return True
        return False

    def _load_initial_data(self):
        # Load Project Info
        try:
            # Sin señales: cada textChanged reescribe los cuatro datos en self.metadata
            for field, value in (
                (self.page_loc.txt_project, self.metadata.project_name),
                (self.page_loc.txt_client, self.metadata.client_name),
                (self.page_loc.txt_engineer, self.metadata.engineer_name),
                (self.page_loc.txt_code, self.metadata.code_project),
            ):
                field.blockSignals(True)
                field.setText(value or "")
                field.blockSignals(False)
        except Exception:
            pass
        
        # Load Report & Cover Config into redesigned ReportPage
        try:
            self._load_report_config_into_ui()
        except Exception as e:
            print(f"[WARN] Error cargando configuración de reporte: {e}")

        # Restore soil profile, occupancy category, and structural systems (block signals first)
        try:
            self.page_loc.combo_perfil.blockSignals(True)
            self._set_combo_text_ci(self.page_loc.combo_perfil, self.metadata.soil_profile)
            self.page_loc.combo_perfil.blockSignals(False)

            self.page_loc.combo_categoria.blockSignals(True)
            self._set_combo_text_ci(self.page_loc.combo_categoria, self.metadata.occupancy_category)
            self.page_loc.combo_categoria.blockSignals(False)

            self.page_struc.combo_sistema_x.blockSignals(True)
            self._set_combo_text_ci(self.page_struc.combo_sistema_x, self.metadata.system_x)
            self.page_struc.combo_sistema_x.blockSignals(False)

            self.page_struc.combo_sistema_y.blockSignals(True)
            self._set_combo_text_ci(self.page_struc.combo_sistema_y, self.metadata.system_y)
            self.page_struc.combo_sistema_y.blockSignals(False)
        except Exception:
            pass

        # Restore irregularity checkboxes (blocking signals to avoid redundant plots)
        try:
            for entries, checks, saved in (
                (IRREG_ALTURA, self.page_irreg.checks_ia, self.metadata.checked_ia),
                (IRREG_PLANTA, self.page_irreg.checks_ip, self.metadata.checked_ip),
            ):
                if not isinstance(saved, dict):
                    continue
                for (name, _val, tipo), item in zip(entries, checks):
                    state = saved.get(name)
                    if not isinstance(state, dict):
                        continue
                    cb1, cb2 = item[2], item[3]
                    cb1.blockSignals(True)
                    if cb2 is not None:
                        cb2.blockSignals(True)
                    if tipo == "por_dir":
                        cb1.setChecked(bool(state.get("x", False)))
                        if cb2 is not None:
                            cb2.setChecked(bool(state.get("y", False)))
                    else:
                        cb1.setChecked(bool(state.get("ambas", False)))
                    cb1.blockSignals(False)
                    if cb2 is not None:
                        cb2.blockSignals(False)
        except Exception:
            pass
        
        # Load DB and restore saved location (department -> province -> district)
        if self.db:
            try:
                deps = [str(d) for d in (self.db.obtener_departamentos() or [])]
                self.page_loc.combo_dep.blockSignals(True)
                self.page_loc.combo_dep.addItems(deps)
                self._set_combo_text_ci(self.page_loc.combo_dep, self.metadata.department)
                self.page_loc.combo_dep.blockSignals(False)
                
                cur_dep = self.page_loc.combo_dep.currentText()
                if cur_dep:
                    provs = [str(p) for p in (self.db.obtener_provincias(cur_dep) or [])]
                    self.page_loc.combo_prov.blockSignals(True)
                    self.page_loc.combo_prov.clear()
                    self.page_loc.combo_prov.addItems(provs)
                    self._set_combo_text_ci(self.page_loc.combo_prov, self.metadata.province)
                    self.page_loc.combo_prov.blockSignals(False)

                    cur_prov = self.page_loc.combo_prov.currentText()
                    if cur_prov:
                        dists = [str(d) for d in (self.db.obtener_distritos(cur_dep, cur_prov) or [])]
                        self.page_loc.combo_dist.blockSignals(True)
                        self.page_loc.combo_dist.clear()
                        self.page_loc.combo_dist.addItems(dists)
                        self._set_combo_text_ci(self.page_loc.combo_dist, self.metadata.district)
                        self.page_loc.combo_dist.blockSignals(False)

                        self._on_dist_changed(self.page_loc.combo_dist.currentText())
            except Exception:
                pass
        else:
            # Fallback if DB missing
            self.page_loc.txt_zona.setText(str(self.metadata.z_factor or 0.45))
            self.chip_z.setText(f"Z: {self.page_loc.txt_zona.text()}")
            self._update_site_params()

    def _db_warning(self) -> str:
        """Aviso si no hay zonificación: Z sale de la última sesión o del valor por defecto."""
        if self.db is not None:
            return ""
        return (
            f"No se pudo leer la zonificación sísmica (data/BD_Zonificacion.xlsx). Se usa "
            f"Z = {self.page_loc.txt_zona.text()}, que no se comprobó con el distrito."
        )

    def _warn_db_unavailable(self):
        QMessageBox.warning(
            self, "Zonificación no disponible",
            f"{self._db_warning()}\n\nCorrija el problema y reinicie la aplicación antes de usar "
            f"los resultados.\n\nDetalle: {self._db_error}"
        )

    def closeEvent(self, event):
        """Guarda automáticamente la sesión/configuración y limpia borradores temporales."""
        try:
            self._sync_metadata_from_ui()
            ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
            self._cleanup_draft_dir()
        except Exception:
            pass
        super().closeEvent(event)


    # ==================================================================
    #   LOGIC: UBICACIÓN
    # ==================================================================
    def _on_dep_changed(self, dep):
        self.page_loc.combo_prov.blockSignals(True)
        self.page_loc.combo_prov.clear()
        if dep and self.db:
            self.page_loc.combo_prov.addItems(self.db.obtener_provincias(dep))
        self.page_loc.combo_prov.blockSignals(False)
        self._on_prov_changed(self.page_loc.combo_prov.currentText())

    def _on_prov_changed(self, prov):
        self.page_loc.combo_dist.blockSignals(True)
        self.page_loc.combo_dist.clear()
        dep = self.page_loc.combo_dep.currentText()
        if dep and prov and self.db:
            self.page_loc.combo_dist.addItems(self.db.obtener_distritos(dep, prov))
        self.page_loc.combo_dist.blockSignals(False)
        self._on_dist_changed(self.page_loc.combo_dist.currentText())

    def _on_dist_changed(self, dist):
        dep = self.page_loc.combo_dep.currentText()
        prov = self.page_loc.combo_prov.currentText()
        if dep and prov and dist and self.db:
            z = self.db.obtener_info_zona(dep, prov, dist)
            self.page_loc.txt_zona.setText(str(z))
            self.chip_z.setText(f"Z: {z}")
            self._update_site_params()

        self._on_project_info_changed()

    def _on_project_info_changed(self, *_):
        """Refleja nombre, cliente, ingeniero, código y ubicación en la portada en vivo."""
        loc = self.page_loc
        self.metadata.update_info(
            loc.txt_project.text(), loc.txt_client.text(), loc.txt_engineer.text(), loc.txt_code.text()
        )
        if loc.combo_dist.currentText():
            self.metadata.update_location(
                loc.combo_dep.currentText(), loc.combo_prov.currentText(), loc.combo_dist.currentText()
            )
        self._mark_draft_dirty()
        self._update_cover_preview()

    def _sync_drift_material(self, *_):
        """Elige el límite de deriva más exigente entre los sistemas declarados en X e Y."""
        materiales = [
            limite_deriva_de_sistema(c.currentText())
            for c in (self.page_struc.combo_sistema_x, self.page_struc.combo_sistema_y)
        ]
        self.page_etabs.combo_material.setCurrentText(min(materiales, key=DRIFT_LIMITS.get))

    def _on_manual_site_param_changed(self):
        """Reacciona a cambios manuales en S, Tp o Tl cuando el modo EMS (S4 en Z4) está activo."""
        if not self._is_ems_mode:
            return
        s_txt = self.page_loc.txt_s.text().strip()
        try:
            s_val = float(s_txt)
            if s_val > 0:
                self.chip_s.setText(f"S: {s_val}")
            else:
                self.chip_s.setText("S: EMS")
        except ValueError:
            self.chip_s.setText("S: EMS")
        self._actualizar_resumen()

    def _update_site_params(self):
        try:
            # 1. Recuperar Z
            z_text = self.page_loc.txt_zona.text()
            if not z_text or not z_text.strip():
                z = 0.45
            else:
                try:
                    z = float(z_text)
                except ValueError:
                    z = 0.45
            
            # 2. Recuperar Perfil y Categoria
            perfil = self.page_loc.combo_perfil.currentText()  # S0..S4
            cat_desc = self.page_loc.combo_categoria.currentText()
            
            # 3. Calcular Parametros Normativos
            dict_s_zona = TABLA_S.get(z, TABLA_S[0.45])
            s = dict_s_zona.get(perfil, 1.0)
            tp, tl = TABLA_PERIODOS.get(perfil, (0.6, 2.0))
            u = TABLA_U.get(cat_desc, 1.0)

            # 4. Actualizar GUI bloqueando señales para evitar recursión
            for w in (self.page_loc.txt_s, self.page_loc.txt_tp,
                      self.page_loc.txt_tl, self.page_loc.txt_u):
                w.blockSignals(True)

            if s is None:
                # Suelo S4 en Zona 4 -> Requiere Estudio de Sitio (EMS)
                self._is_ems_mode = True
                self.page_loc.lbl_s4_warning.show()
                self.page_loc.txt_s.setReadOnly(False)
                self.page_loc.txt_tp.setReadOnly(False)
                self.page_loc.txt_tl.setReadOnly(False)
                self.page_loc.txt_s.setPlaceholderText("EMS")

                if self.metadata.s_manual is not None:
                    self.page_loc.txt_s.setText(str(self.metadata.s_manual))
                    self.chip_s.setText(f"S: {self.metadata.s_manual}")
                else:
                    self.page_loc.txt_s.setText("")
                    self.chip_s.setText("S: EMS")

                self.page_loc.txt_tp.setText(
                    str(self.metadata.tp_manual if self.metadata.tp_manual is not None else tp)
                )
                self.page_loc.txt_tl.setText(
                    str(self.metadata.tl_manual if self.metadata.tl_manual is not None else tl)
                )
            else:
                self._is_ems_mode = False
                self.page_loc.lbl_s4_warning.hide()
                self.page_loc.txt_s.setReadOnly(True)
                self.page_loc.txt_tp.setReadOnly(True)
                self.page_loc.txt_tl.setReadOnly(True)
                self.page_loc.txt_s.setText(str(s))
                self.page_loc.txt_tp.setText(str(tp))
                self.page_loc.txt_tl.setText(str(tl))
                self.chip_s.setText(f"S: {s}")

            self.page_loc.txt_u.setText(str(u))

            for w in (self.page_loc.txt_s, self.page_loc.txt_tp,
                      self.page_loc.txt_tl, self.page_loc.txt_u):
                w.blockSignals(False)

            self._actualizar_resumen()
            
        except Exception as e:
            print(f"Error updating params: {e}")

    def _get_site_params_checked(self):
        """
        Lee y valida (z, u, s, tp, tl) desde la interfaz.
        Retorna (params_tuple, None) o (None, error_msg).
        """
        def _parse_pos(txt, label):
            if txt is None or not str(txt).strip():
                return None, f"Falta el parámetro {label} (en S4/Z4 ingrese valores de Estudio de Sitio EMS)."
            try:
                val = float(str(txt).strip())
            except ValueError:
                return None, f"Valor inválido para {label}: '{txt}'."
            if val <= 0:
                return None, f"El parámetro {label} debe ser mayor que 0."
            return val, None

        z, err = _parse_pos(self.page_loc.txt_zona.text(), "Z")
        if err:
            return None, err
        s, err = _parse_pos(self.page_loc.txt_s.text(), "S")
        if err:
            return None, err
        tp, err = _parse_pos(self.page_loc.txt_tp.text(), "Tp")
        if err:
            return None, err
        tl, err = _parse_pos(self.page_loc.txt_tl.text(), "Tl")
        if err:
            return None, err
        u, err = _parse_pos(self.page_loc.txt_u.text(), "U")
        if err:
            return None, err
        return (z, u, s, tp, tl), None

    def _update_graph(self, *_):
        """Recalcula y dibuja el espectro. Devuelve True si los parámetros son válidos."""
        self._graph_timer.stop()
        try:
            # 1. Gather & validate inputs
            site_vals, err = self._get_site_params_checked()
            if err:
                for canvas in [self.graph_canvas, self.irreg_graph_canvas]:
                    canvas.axes.clear()
                    canvas.axes.text(
                        0.5, 0.5, f"⚠ {err}",
                        color='#d29922', fontsize=10, ha='center', va='center',
                        transform=canvas.axes.transAxes, wrap=True
                    )
                    canvas.draw()
                return False
            z, u, s, tp, tl = site_vals
            
            # 2. Get R factors
            sys_x = self.page_struc.combo_sistema_x.currentText()
            sys_y = self.page_struc.combo_sistema_y.currentText()
            r0_x = TABLA_R0.get(sys_x, 8.0)
            r0_y = TABLA_R0.get(sys_y, 8.0)
            
            ia_x, ia_y, ip_x, ip_y = self._calcular_factores_irreg()
            rx = r0_x * ia_x * ip_x
            ry = r0_y * ia_y * ip_y
            
            # 3. Calculate Spectrum
            params = ParametrosSitio(z, u, s, tp, tl, rx, ry)
            calc = CalculadoraE030(params)
            
            df_x = calc.generar_espectro("X")
            df_y = calc.generar_espectro("Y")
            
            # 4. Plot on all spectrum canvases
            max_sa = max(df_x['Aceleracion'].max(), df_y['Aceleracion'].max())
            subtitle = f"Z={z} | U={u} | S={s} | Tp={tp}s | Tl={tl}s"
            
            for canvas in [self.graph_canvas, self.irreg_graph_canvas]:
                canvas.axes.clear()
                canvas.axes.grid(True, color='#30363d', linestyle='--', alpha=0.5)
                
                # Plot Curves
                # X-Direction
                canvas.axes.plot(df_x["Periodo"], df_x["Aceleracion"], 
                                color='#58a6ff', linewidth=2.5, 
                                label=f"Espectro X-X (R={rx:.2f})")
                
                # Y-Direction: siempre visible; si coincide con X se ve punteada encima
                canvas.axes.plot(df_y["Periodo"], df_y["Aceleracion"],
                                color='#f78166', linewidth=2.0, linestyle=(0, (4, 4)),
                                label=f"Espectro Y-Y (R={ry:.2f})")

                # 5. Styling & Details
                canvas.axes.set_title(
                    "ESPECTRO DE RESPUESTA SÍSMICA E.030", 
                    color='#e6edf3', fontsize=12, weight='bold', pad=24
                ) 
                canvas.axes.text(0.5, 1.02, subtitle, 
                                transform=canvas.axes.transAxes,
                                color='#8b949e', fontsize=9, 
                                ha='center', va='bottom')
                
                # Labels
                canvas.axes.set_xlabel("Periodo T (s)", color='#8b949e')
                canvas.axes.set_ylabel("Pseudo-Aceleración Sa (g)", color='#8b949e')
                
                # Limits
                canvas.axes.set_xlim(0, 10)
                canvas.axes.set_ylim(0, max_sa * 1.2)
                
                # Vertical Lines for Tp and Tl
                canvas.axes.axvline(x=tp, color='#f78166', linestyle=':', alpha=0.8, label='Tp')
                canvas.axes.axvline(x=tl, color='#238636', linestyle=':', alpha=0.8, label='Tl')
                
                # Text Annotations for Tp/Tl (clear of curve)
                canvas.axes.text(tp + 0.08, max_sa * 0.96, f"Tp={tp}s", color='#f78166',
                                 rotation=90, ha='left', va='top', fontsize=8.5)
                canvas.axes.text(tl + 0.08, max_sa * 0.96, f"Tl={tl}s", color='#3fb950',
                                 rotation=90, ha='left', va='top', fontsize=8.5)
                
                # Legend
                canvas.axes.legend(facecolor='#161b22', edgecolor='#30363d', labelcolor='#c9d1d9')
                
                # 6. Layout & Draw
                canvas.fig.tight_layout(pad=1.6)
                canvas.draw()
                canvas.flush_events()
            
            # 7. Guardar imagen del espectro para el reporte Word (tema claro)
            self._export_spectrum_for_report(
                df_x, df_y, z, u, s, tp, tl, rx, ry, max_sa
            )
            return True
            
        except Exception as e:
            print(f"Error plotting: {e}")
            traceback.print_exc()
            self.graph_canvas.draw()
            return False

    # ==================================================================
    #   LOGIC: SPECTRUM TXT EXPORT
    # ==================================================================
    def _ask_spectrum_options(self):
        """Pide si multiplicar por g y la unidad. Devuelve (bool, unidad) o None si se cancela."""
        unidad = self.connector.get_acceleration_unit() if self.connector is not None else None
        m = self.metadata
        dlg = SpectrumExportDialog(
            m.spectrum_times_g, unidad or m.spectrum_unit, self,
            unidad_anterior=m.spectrum_unit if m.spectrum_times_g else "",
        )
        return dlg.values() if dlg.exec() == dlg.DialogCode.Accepted else None

    def _export_spectrum_txt(self):
        """Export spectrum data as ETABS-compatible TXT file."""
        try:
            # 1. Gather & validate inputs
            site_vals, err = self._get_site_params_checked()
            if err:
                QMessageBox.warning(self, "Parámetros Incompletos", err)
                return
            z, u, s, tp, tl = site_vals
            
            # 2. Get R factors
            sys_x = self.page_struc.combo_sistema_x.currentText()
            sys_y = self.page_struc.combo_sistema_y.currentText()
            r0_x = TABLA_R0.get(sys_x, 8.0)
            r0_y = TABLA_R0.get(sys_y, 8.0)
            
            ia_x, ia_y, ip_x, ip_y = self._calcular_factores_irreg()
            rx = r0_x * ia_x * ip_x
            ry = r0_y * ia_y * ip_y
            
            # 3. Calculate Spectrum
            params = ParametrosSitio(z, u, s, tp, tl, rx, ry)
            calc = CalculadoraE030(params)
            
            df_x = calc.generar_espectro("X")
            df_y = calc.generar_espectro("Y")
            
            opciones = self._ask_spectrum_options()
            if opciones is None:
                return
            multiplicar_g, unidad = opciones
            self.metadata.spectrum_times_g, self.metadata.spectrum_unit = multiplicar_g, unidad
            k_g = G_POR_UNIDAD[unidad] if multiplicar_g else 1.0
            u_sa = unidad if multiplicar_g else "g"

            # 4. Ask where to save
            file_path, _ = QFileDialog.getSaveFileName(
                self, "Exportar Espectro para ETABS",
                f"Espectro_E030_Z{z}_R{rx:.1f}.txt",
                "Archivos de texto (*.txt);;Todos los archivos (*)"
            )
            
            if not file_path:
                return
            
            # 5. Write ETABS-compatible format
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(f"ESPECTRO DE DISEÑO {NORMA_LABEL}\n")
                f.write(f"Z={z}  U={u}  S={s}  Tp={tp}  Tl={tl}\n")
                f.write(f"Rx={rx:.2f}  Ry={ry:.2f}\n")
                f.write(f"Sa en {u_sa}\n{scale_factor_help(multiplicar_g, unidad)}\n")
                f.write(f"{'='*60}\n\n")
                
                # Direction X
                f.write(f"ESPECTRO DIRECCIÓN X-X  (R={rx:.2f})\n")
                f.write(f"{'Periodo(s)':<15}{f'Sa({u_sa})':<15}\n")
                f.write(f"{'-'*30}\n")
                for _, row in df_x.iterrows():
                    f.write(f"{row['Periodo']:<15.4f}{row['Aceleracion'] * k_g:<15.6f}\n")
                
                f.write(f"\n")
                
                # Direction Y
                f.write(f"ESPECTRO DIRECCIÓN Y-Y  (R={ry:.2f})\n")
                f.write(f"{'Periodo(s)':<15}{f'Sa({u_sa})':<15}\n")
                f.write(f"{'-'*30}\n")
                for _, row in df_y.iterrows():
                    f.write(f"{row['Periodo']:<15.4f}{row['Aceleracion'] * k_g:<15.6f}\n")
            
            # 6. Archivos listos para ETABS (Define > Functions > Response Spectrum >
            #    From File: Period vs Value, 0 líneas de encabezado), uno por dirección.
            #    El nombre indica la unidad para no confundir archivos con y sin g.
            sufijo = f"_{unidad.replace('/', '-').replace('²', '2')}" if multiplicar_g else "_g"
            base, _ext = os.path.splitext(file_path)
            carpeta, nombre = os.path.split(base)
            f_x = guardar_para_etabs(df_x, f"{nombre}_X_ETABS{sufijo}", carpeta, k_g)
            f_y = guardar_para_etabs(df_y, f"{nombre}_Y_ETABS{sufijo}", carpeta, k_g)

            QMessageBox.information(
                self, "Exportación Exitosa",
                f"Espectro exportado a:\n{file_path}\n\n"
                f"Archivos para ETABS (Period vs Value, sin encabezado):\n{f_x}\n{f_y}\n\n"
                + scale_factor_help(multiplicar_g, unidad)
            )
            
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Error al exportar espectro:\n{e}")

    # ==================================================================
    #   LOGIC: IRREGULARIDADES
    # ==================================================================
    def _populate_irregularities_matrix(self):
        p = self.page_irreg
        for i, (name, val, tipo) in enumerate(IRREG_ALTURA, 1):
            p.add_row('ia', i, name, val, tipo, p.checks_ia)
        
        for i, (name, val, tipo) in enumerate(IRREG_PLANTA, 1):
            p.add_row('ip', i, name, val, tipo, p.checks_ip)
            
        # Connect toggles — auto-recalculate spectrum on change
        for collection in [p.checks_ia, p.checks_ip]:
            for item in collection:
                # item = (val, tipo, cb1, cb2)
                cb1 = item[2]
                cb1.stateChanged.connect(self._actualizar_resumen)
                cb1.stateChanged.connect(self._update_graph)
                if item[3]:
                    item[3].stateChanged.connect(self._actualizar_resumen)
                    item[3].stateChanged.connect(self._update_graph)

    def _factores_marcados(self):
        """Ia e Ip de cada dirección según las casillas, antes de aplicar el Art. 24.3."""
        ia_x, ia_y, ip_x, ip_y = 1.0, 1.0, 1.0, 1.0
        
        # Recorrer checks
        # Helper implementation assumed based on ui_pages structure
        p = self.page_irreg
        
        for val, tipo, cb1, cb2 in p.checks_ia:
            if tipo == "por_dir":
                if cb1.isChecked(): ia_x = min(ia_x, val)
                if cb2.isChecked(): ia_y = min(ia_y, val)
            else:
                if cb1.isChecked(): 
                    ia_x = min(ia_x, val)
                    ia_y = min(ia_y, val)
        
        for val, tipo, cb1, cb2 in p.checks_ip:
            if tipo == "por_dir":
                if cb1.isChecked(): ip_x = min(ip_x, val)
                if cb2.isChecked(): ip_y = min(ip_y, val)
            else:
                if cb1.isChecked(): 
                    ip_x = min(ip_x, val)
                    ip_y = min(ip_y, val)

        return ia_x, ia_y, ip_x, ip_y

    def _calcular_factores_irreg(self):
        """Factores que rigen: el menor de las dos direcciones para cada uno (Art. 24.3)."""
        ia, ip = combinar_factores_irregularidad(*self._factores_marcados())
        return ia, ia, ip, ip

    def _actualizar_resumen(self):
        # 1. R0
        sys_x = self.page_struc.combo_sistema_x.currentText()
        sys_y = self.page_struc.combo_sistema_y.currentText()
        r0_x = TABLA_R0.get(sys_x, 8.0)
        r0_y = TABLA_R0.get(sys_y, 8.0)
        
        self.page_struc.txt_r0_x.setText(str(r0_x))
        self.page_struc.txt_r0_y.setText(str(r0_y))
        
        # 2. Irregs
        ia_x, ia_y, ip_x, ip_y = self._calcular_factores_irreg()
        
        # 3. R Final
        rx = r0_x * ia_x * ip_x
        ry = r0_y * ia_y * ip_y

        # 3b. Sa/g máximo de meseta (Z * U * 2.5 * S / R)
        sa_x = sa_y = None
        try:
            z_val = float(self.page_loc.txt_zona.text().strip())
            u_val = float(self.page_loc.txt_u.text().strip())
            s_val = float(self.page_loc.txt_s.text().strip())
            if z_val > 0 and u_val > 0 and s_val > 0:
                if rx > 0:
                    sa_x = (z_val * u_val * 2.5 * s_val) / rx
                if ry > 0:
                    sa_y = (z_val * u_val * 2.5 * s_val) / ry
        except (ValueError, TypeError):
            sa_x = sa_y = None
        
        # 4. Update StructurePage summary table
        self.page_struc.update_summary_table(
            r0_x, r0_y, ia_x, ia_y, ip_x, ip_y, rx, ry, sa_x=sa_x, sa_y=sa_y
        )
        
        # 5. Update IrregularitiesPage result banner
        self.page_irreg.update_results(
            ia_x, ia_y, ip_x, ip_y, rx, ry, marcados=self._factores_marcados()
        )
        
        # 6. Update Footer
        self.sum_rx.setText(f"Rx: {rx:.2f}")
        self.sum_ry.setText(f"Ry: {ry:.2f}")
        
        # Color coding footer
        for lbl, val in [(self.sum_rx, rx), (self.sum_ry, ry)]:
            color = "#3fb950" if val >= 6 else "#d29922" if val >= 3 else "#f85149"
            lbl.setStyleSheet(f"color: {color}; font-weight: bold; font-size: 14px; padding: 0 10px;")

        # Todo cambio de parámetros invalida el borrador y obliga a regenerar el espectro
        self._mark_draft_dirty()
        self._graph_timer.start()

    # ==================================================================
    #   LOGIC: ETABS
    # ==================================================================
    def _init_etabs_result_tabs(self):
        self.tabs_res = {}
        p = self.page_etabs

        # ── Category 1: Irregularidades en Altura (Ia) ──
        st_ia = p.create_category("Irreg. Altura (Ia)", "🏗")
        self.tabs_res["Rigidez X"] = p.create_result_tab(st_ia, "Rigidez X", "Piso blando: es irregular si Ki/K(i+1) < 0.70 o Ki/Prom3 < 0.80 (extrema: 0.60 y 0.70)")
        self.tabs_res["Rigidez Y"] = p.create_result_tab(st_ia, "Rigidez Y", "Piso blando: es irregular si Ki/K(i+1) < 0.70 o Ki/Prom3 < 0.80 (extrema: 0.60 y 0.70)")
        self.tabs_res["Piso Débil X"] = p.create_result_tab(st_ia, "Piso Débil X", "Cortante de entrepiso (Informativo)")
        self.tabs_res["Piso Débil Y"] = p.create_result_tab(st_ia, "Piso Débil Y", "Cortante de entrepiso (Informativo)")
        self.tabs_res["Masa"] = p.create_result_tab(st_ia, "Masa", "Irregularidad de Masa (Ia) – Azotea y sótanos excluidos")
        self.tabs_res["Geom. Vertical"] = p.create_result_tab(st_ia, "Geom. Vertical", "Irregularidad Geométrica Vertical (Tabla N°11)")

        # ── Category 2: Irregularidades en Planta (Ip) ──
        st_ip = p.create_category("Irreg. Planta (Ip)", "📐")
        self.tabs_res["Torsión X"] = p.create_result_tab(st_ip, "Torsión X", "Irregularidad Torsional (aplica si Δ > 50% límite)")
        self.tabs_res["Torsión Y"] = p.create_result_tab(st_ip, "Torsión Y", "Irregularidad Torsional (aplica si Δ > 50% límite)")
        self.tabs_res["Esq. Entrantes"] = p.create_result_tab(st_ip, "Esq. Entrantes", "Esquinas Entrantes (Tabla N°12)")
        self.tabs_res["Disc. Diafragma"] = p.create_result_tab(st_ip, "Disc. Diafragma", "Discontinuidad del Diafragma (Tabla N°12)")

        # Conectar selección de fila de plantas UNA sola vez
        self.tabs_res["Esq. Entrantes"]["table"].cellClicked.connect(
            self._on_plan_table_row_clicked
        )
        self.tabs_res["Disc. Diafragma"]["table"].cellClicked.connect(
            self._on_plan_table_row_clicked
        )

        # ── Category 3: Derivas ──
        st_dr = p.create_category("Derivas", "📊")
        self.tabs_res["Derivas X"] = p.create_result_tab(st_dr, "Derivas X", "Control de Derivas E.030")
        self.tabs_res["Derivas Y"] = p.create_result_tab(st_dr, "Derivas Y", "Control de Derivas E.030")

        # ── Category 4: Sistema Estructural ──
        st_sys = p.create_category("Sistema Estructural", "🏛")
        self.tabs_res["Sistema X"] = p.create_result_tab(st_sys, "Sistema X", "Clasificación por cortante en muros vs columnas (E.030 Tabla N°8)")
        self.tabs_res["Sistema Y"] = p.create_result_tab(st_sys, "Sistema Y", "Clasificación por cortante en muros vs columnas (E.030 Tabla N°8)")

        # ── Category 5: Análisis Modal ──
        st_mo = p.create_category("Análisis Modal", "🎵")
        self.tabs_res["Modal"] = p.create_result_tab(st_mo, "Modal", "Porcentajes de Participación de Masa Modal (PPMM)")
        
    def _set_connection_state(self, state):
        self.badge_app_status.set_state(state)
        self.page_etabs.badge_status.set_state(state)

    def _drop_connection(self):
        """Olvida la conexión COM para no seguir usando un modelo que ya no responde."""
        if self.connector is not None:
            self.connector.release()
        self.connector = None
        self.sap_model = None
        self._set_connection_state("disconnected")

    def connect_etabs(self):
        self._drop_connection()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        error = None
        try:
            connector = ETABSConnector()
            self.sap_model = connector.connect()
            self.connector = connector
        except Exception as e:
            error = e
        finally:
            QApplication.restoreOverrideCursor()
        if error is not None:
            self._drop_connection()
            self._log(f"Conexión con ETABS fallida: {error}")
            QMessageBox.critical(self, "Error Conexión", str(error))
            return
        self._set_connection_state("connected")
        model_key = self.connector.get_model_key()
        if model_key != self._results_model_key:
            self._reset_results()
        self._results_model_key = model_key
        self._log(f"Conectado a ETABS: {self.connector.get_model_key()}")
        self._cargar_casos_carga()

    def _cargar_casos_carga(self):
        if not self.connector: return
        try:
            loads = self.connector.get_load_cases()
            combos = self.connector.get_load_combinations()
            all_items = sorted(loads + combos)
            
            p = self.page_etabs
            for cb in (p.combo_peso, p.combo_sx, p.combo_sy,
                       p.combo_deriva_x, p.combo_deriva_y):
                cb.clear()
                cb.addItems(all_items)

            # Auto-selección inteligente de casos/combinaciones comunes
            def _pick(items, patterns, exclude=("-1", "~torsion", "~llrf")):
                # El nombre más corto es el caso base: 'SXDIN' antes que '0.9 CM + SXDIN DIS'
                for pat in patterns:
                    found = [it for it in items if pat in it.strip().lower()
                             and not any(ex in it.strip().lower() for ex in exclude)]
                    if found:
                        return min(found, key=lambda it: len(it.strip()))
                return None

            peso_pick = _pick(all_items, ("peso", "p d+0.25", "d+0.25", "p d+", "cm + cv", "cm+cv"))
            if peso_pick:
                p.combo_peso.setCurrentText(peso_pick)

            sx_pick = _pick(all_items, ("sxdin", "sdx", "sismo x", "sx"), exclude=("-1", "~torsion", "~llrf", "deriva"))
            if sx_pick:
                p.combo_sx.setCurrentText(sx_pick)

            sy_pick = _pick(all_items, ("sydin", "sdy", "sismo y", "sy"), exclude=("-1", "~torsion", "~llrf", "deriva"))
            if sy_pick:
                p.combo_sy.setCurrentText(sy_pick)

            dx_pick = _pick(all_items, ("deriva xx", "deriva x")) or sx_pick
            if dx_pick:
                p.combo_deriva_x.setCurrentText(dx_pick)

            dy_pick = _pick(all_items, ("deriva yy", "deriva y")) or sy_pick
            if dy_pick:
                p.combo_deriva_y.setCurrentText(dy_pick)
        except Exception:
            pass

    def _reset_results(self):
        """Borra resultados anteriores para que nunca se mezclen con otra corrida o modelo."""
        self._last_irreg_results = {}
        self._last_drift_results = {}
        self._last_system_results = {}
        self._last_modal_results = None
        self._last_elements_results = None
        self._last_geometry_extractor = None
        self._last_cases_used = {}
        self._audit_warnings = []
        self._verified_with = None
        for tab in self.tabs_res.values():
            tab["table"].clear()
            tab["table"].setRowCount(0)
            tab["table"].setColumnCount(0)
            tab["lbl_state"].setText("Sin datos")
            tab["lbl_state"].setStyleSheet("")
        self._mark_draft_dirty()

    def _verification_config(self):
        """Parámetros de la app que condicionan los resultados ya verificados."""
        ia, _, ip, _ = self._calcular_factores_irreg()
        return (
            self.page_etabs.combo_material.currentText(),
            self.page_struc.combo_sistema_x.currentText(),
            self.page_struc.combo_sistema_y.currentText(),
            ia, ip,
        )

    def _add_audit_warning(self, text):
        if text and text not in self._audit_warnings:
            self._audit_warnings.append(text)
            self._log(f"  ⚠ {text}")

    def verify_from_etabs(self):
        
        if not self.connector or not self.sap_model: 
            QMessageBox.warning(self, "Alerta", "Conecte a ETABS primero.")
            return
        if not self.connector.is_alive():
            self._reset_results()
            self._drop_connection()
            QMessageBox.critical(
                self, "ETABS no responde",
                "Se perdió la conexión con ETABS (se cerró o está bloqueado).\n"
                "Abra el modelo y pulse Conectar ETABS. Se borraron los resultados anteriores."
            )
            return
        
        p = self.page_etabs
        
        # Get combos (cualquier caso o combinación; también nombres escritos a mano)
        c_peso = p.combo_peso.currentText().strip()
        c_sx = p.combo_sx.currentText().strip()
        c_sy = p.combo_sy.currentText().strip()
        elegidos = {
            "Masa/Peso": c_peso, "Sismo X": c_sx, "Sismo Y": c_sy,
            "Deriva X": p.combo_deriva_x.currentText().strip(),
            "Deriva Y": p.combo_deriva_y.currentText().strip(),
        }

        # Validación previa: nombres existentes y análisis corrido
        existentes = {
            str(n).strip().lower()
            for n in self.connector.get_load_cases() + self.connector.get_load_combinations()
        }
        problemas = [f"{campo}: sin seleccionar" for campo, n in elegidos.items() if not n]
        problemas += [
            f"{campo}: '{n}' no existe en el modelo"
            for campo, n in elegidos.items() if n and existentes and n.lower() not in existentes
        ]
        if problemas:
            QMessageBox.warning(
                self, "Revise los casos de carga",
                "Corrija estas selecciones antes de verificar:\n\n• " + "\n• ".join(problemas)
            )
            return
        sin_correr = self.connector.get_cases_without_results(list(elegidos.values()))
        if sin_correr:
            QMessageBox.warning(
                self, "Faltan resultados de análisis",
                "Estos casos no tienen resultados en ETABS:\n\n• " + "\n• ".join(sin_correr)
                + "\n\nEjecute el análisis (Analyze > Run Analysis) y vuelva a verificar."
            )
            return

        self._reset_results()
        self._log(f"Iniciando verificación con: Peso={c_peso}, Sx={c_sx}, Sy={c_sy}")
        for lbl, name in (("Peso", c_peso), ("Sismo X", c_sx), ("Sismo Y", c_sy)):
            self._log(f"  {lbl}: '{name}' → {self.connector.get_case_kind(name)}")

        # Tablas en tonf-m (la plantilla etiqueta pesos en t); se restauran al final
        try:
            prev_units = self.connector.set_units_ton_m()
        except RuntimeError as e:
            self._log(f"Verificación cancelada: {e}")
            QMessageBox.critical(self, "Unidades de ETABS", str(e))
            return
        seleccion = self.connector.snapshot_display_selection()
        restauradas = True
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._verify_tables(p, c_peso, c_sx, c_sy)
        finally:
            QApplication.restoreOverrideCursor()
            restauradas = self.connector.restore_units(prev_units)
            self.connector.restore_display_selection(seleccion)

        if not self.connector.is_alive():
            self._reset_results()
            self._drop_connection()
            QMessageBox.critical(
                self, "Verificación interrumpida",
                "ETABS dejó de responder durante la lectura. Se descartaron los resultados parciales."
            )
            return
        if not restauradas:
            self._add_audit_warning(
                "No se pudieron restaurar las unidades del modelo: ETABS quedó en tonf-m. Cámbielas en ETABS."
            )
        self._verified_with = self._verification_config()
        self._log("Verificación completada.")
        if self._audit_warnings:
            QMessageBox.warning(
                self, "Verificación con observaciones",
                "La lectura terminó, pero revise lo siguiente:\n\n• " + "\n\n• ".join(self._audit_warnings)
            )

    def _drift_factor(self, case_name):
        """Factor que multiplica la deriva de ETABS según la opción elegida (E.030 Art. 50)."""
        self._drift_notes[case_name.get("dir")] = ""
        ia, _, ip, _ = self._calcular_factores_irreg()
        combo = (self.page_struc.combo_sistema_x if case_name.get("dir") == "X"
                 else self.page_struc.combo_sistema_y)
        r = TABLA_R0.get(combo.currentText(), 8.0) * ia * ip
        opt = self.page_etabs.combo_factor_deriva.currentIndex()
        if opt == 1:
            return 1.0
        if opt == 2:
            return factor_deriva_normativo(r, irregular=False)
        if opt == 3:
            return factor_deriva_normativo(r, irregular=True)
        objetivo = factor_deriva_normativo(r, irregular=min(ia, ip) < 1.0)
        if self.connector.get_case_kind(case_name["name"]) != "Combination":
            return objetivo
        factor, aviso = factor_deriva_combinacion(
            self.connector.get_combo_components(case_name["name"]), objetivo
        )
        self._drift_notes[case_name["dir"]] = aviso
        if aviso:
            self._add_audit_warning(f"Deriva {case_name['dir']} ('{case_name['name']}'): {aviso}")
        return factor

    def _audit_model(self, c_peso, c_sx, c_sy):
        """Reglas E.030 que cruzan el modelo con lo declarado en la app."""
        site, err = self._get_site_params_checked()
        if err:
            self._add_audit_warning(f"No se auditó el espectro ni el cortante mínimo: {err}")
            return
        z, u, s, _tp, _tl = site
        ia, _, ip, _ = self._calcular_factores_irreg()
        r = {
            "X": TABLA_R0.get(self.page_struc.combo_sistema_x.currentText(), 8.0) * ia * ip,
            "Y": TABLA_R0.get(self.page_struc.combo_sistema_y.currentText(), 8.0) * ia * ip,
        }
        casos = {"X": c_sx, "Y": c_sy}
        audit = EtabsAudit(self.sap_model)
        for msg in audit.audit_spectral_cases(casos, {d: 2.5 * z * u * s / r[d] for d in r}):
            self._add_audit_warning(msg)

        geom = getattr(self, "_last_geometry_extractor", None)
        elevs = geom.extract_stories() if geom is not None else {}
        for d in ("X", "Y"):
            periodo = (self._last_modal_results or {}).get(f"period_{d.lower()}")
            res = audit.check_base_shear(
                d, casos[d], c_peso, periodo, site, r[d], min(ia, ip) < 1.0, elevs
            )
            if res is None:
                self._log(f"  Cortante mínimo {d}: sin datos suficientes.")
                continue
            self._log(
                f"  Cortante basal {d}: V din = {res['v_dinamico']:.2f} tonf, "
                f"V mín = {res['v_minimo']:.2f} tonf, V est = {res['v_estatico']:.2f} tonf"
            )
            if not res["cumple"]:
                escalada = self.connector.find_scaled_combo(casos[d], res["factor_escala"])
                if escalada:
                    self._log(
                        f"  Cortante mínimo {d}: cubierto en diseño por '{escalada[0]}' "
                        f"(×{escalada[1]:.3f}; se requiere ×{res['factor_escala']:.3f})."
                    )
                    continue
                self._add_audit_warning(
                    f"Cortante basal en {d}: {res['v_dinamico']:.1f} tonf es menor que el mínimo "
                    f"{res['v_minimo']:.1f} tonf (Art. 44). Escale las fuerzas de diseño por "
                    f"{res['factor_escala']:.3f}; los desplazamientos no se escalan."
                )

    def _verify_tables(self, p, c_peso, c_sx, c_sy):
        # Limpiar caché de casos seleccionados para respetar cambios de modelo
        TableExtractor.reset_cache()

        material = self.page_etabs.combo_material.currentText()
        drift_limit = DRIFT_LIMITS.get(material, 0.007)
        c_dx = p.combo_deriva_x.currentText().strip()
        c_dy = p.combo_deriva_y.currentText().strip()
        self._last_cases_used = {
            "peso": c_peso,
            "sismo_x": c_sx,
            "sismo_y": c_sy,
            "deriva_x": c_dx,
            "deriva_y": c_dy,
        }
        self._mark_draft_dirty()

        # 1. Derivas PRIMERO (necesarias para el criterio > 50% en Torsión)
        try:
            drift_calc = DriftAnalysis(self.sap_model, drift_limit)
            res_dx = res_dy = None
            if c_dx:
                f_x = self._drift_factor({"name": c_dx, "dir": "X"})
                self._log(f"  Deriva X: '{c_dx}' x {f_x:.3f}")
                res_dx = drift_calc.run("X", c_dx, factor=f_x, note=self._drift_notes.get("X", ""))
                if res_dx: self._populate_table(self.tabs_res["Derivas X"], res_dx)

            if c_dy:
                f_y = self._drift_factor({"name": c_dy, "dir": "Y"})
                self._log(f"  Deriva Y: '{c_dy}' x {f_y:.3f}")
                res_dy = drift_calc.run("Y", c_dy, factor=f_y, note=self._drift_notes.get("Y", ""))
                if res_dy: self._populate_table(self.tabs_res["Derivas Y"], res_dy)

            # Persist for report and torsion check
            self._last_drift_results = {}
            if res_dx: self._last_drift_results['X'] = res_dx
            if res_dy: self._last_drift_results['Y'] = res_dy
        except Exception as e:
            self._log(f"Error Derivas: {e}")

        # 2. Irregularidades (Rigidez, Piso Débil, Masa, Torsión con filtro de deriva, Planta)
        try:
            analizer = IrregularityAnalysis(self.sap_model)
            combos = {'peso': c_peso, 'sismo_x': c_sx, 'sismo_y': c_sy}
            results = analizer.run_all(
                combos,
                drift_results=self._last_drift_results,
                drift_limit=drift_limit,
            )
            self._last_irreg_results = results  # persist for report
            self._last_geometry_extractor = analizer.geometry  # persist for floor plan rendering
            
            # Populate tables
            if "rigidez_X" in results:
                used_x = results["rigidez_X"].get("used_case")
                if used_x and used_x != c_sx:
                    self._log(f"  Rigidez X: usando caso estático '{used_x}' (Story Stiffness).")
                self._populate_table(self.tabs_res["Rigidez X"], results["rigidez_X"])
            if "rigidez_Y" in results:
                used_y = results["rigidez_Y"].get("used_case")
                if used_y and used_y != c_sy:
                    self._log(f"  Rigidez Y: usando caso estático '{used_y}' (Story Stiffness).")
                self._populate_table(self.tabs_res["Rigidez Y"], results["rigidez_Y"])
            if "debil_X" in results: self._populate_table(self.tabs_res["Piso Débil X"], results["debil_X"])
            if "debil_Y" in results: self._populate_table(self.tabs_res["Piso Débil Y"], results["debil_Y"])
            if "masa" in results: self._populate_table(self.tabs_res["Masa"], results["masa"])
            if "torsion_X" in results: self._populate_table(self.tabs_res["Torsión X"], results["torsion_X"])
            if "torsion_Y" in results: self._populate_table(self.tabs_res["Torsión Y"], results["torsion_Y"])
            if "esquinas_entrantes" in results:
                self._populate_table(self.tabs_res["Esq. Entrantes"], results["esquinas_entrantes"])
            if "discontinuidad_diafragma" in results:
                self._populate_table(self.tabs_res["Disc. Diafragma"], results["discontinuidad_diafragma"])
            if "geometria_vertical" in results:
                self._populate_table(self.tabs_res["Geom. Vertical"], results["geometria_vertical"])
        except Exception as e:
            self._log(f"Error Irregularidades: {e}")
            traceback.print_exc()

        # 3. Clasificación del Sistema Estructural (Muros vs Columnas)
        try:
            sys_clf = SystemClassification(self.sap_model)
            geom = getattr(self, "_last_geometry_extractor", None)
            elevs = geom.extract_stories() if geom is not None else {}
            self._last_system_results = {}
            if c_sx:
                res_sx = sys_clf.classify("X", c_sx, stories_elev=elevs)
                if res_sx:
                    self._last_system_results['X'] = res_sx
                    self._populate_table(self.tabs_res["Sistema X"], res_sx)
                    self._log(f"  Sistema X: {res_sx['classification']} (R0={res_sx['r0']}, Muros={res_sx['pct_muros_base']:.1f}% en '{res_sx['base_story']}')")
            if c_sy:
                res_sy = sys_clf.classify("Y", c_sy, stories_elev=elevs)
                if res_sy:
                    self._last_system_results['Y'] = res_sy
                    self._populate_table(self.tabs_res["Sistema Y"], res_sy)
                    self._log(f"  Sistema Y: {res_sy['classification']} (R0={res_sy['r0']}, Muros={res_sy['pct_muros_base']:.1f}% en '{res_sy['base_story']}')")
            for d, res in self._last_system_results.items():
                if res.get("note"):
                    self._add_audit_warning(f"Sistema {d}: {res['note']}")
        except Exception as e:
            self._log(f"Error Clasificación de Sistema: {e}")
            traceback.print_exc()

        # 4. Metrado y Propiedades de Elementos Estructurales
        try:
            el_extractor = StructuralElementsExtractor(
                self.sap_model,
                geometry_extractor=getattr(self, "_last_geometry_extractor", None),
            )
            el_res = el_extractor.extract_all()
            self._last_elements_results = el_res
            cats_txt = ", ".join(f"{k}: {v}" for k, v in el_res.summary_counts.items()) or "sin elementos"
            self._log(
                f"  Elementos extraídos ({cats_txt}) | "
                f"Materiales: {len(el_res.materials)} | "
                f"Sin asignar: {len(el_res.unassigned_elements)}"
            )
            for note in el_res.audit_notes:
                self._log(f"    [AUDITORÍA] {note}")
        except Exception as e:
            self._log(f"Error extrayendo elementos estructurales: {e}")
            traceback.print_exc()

        # Refresh active tab graph after verification finishes
        active_key = self.page_etabs.get_active_result_key()
        if active_key:
            self._update_context_graph(active_key)

        # 5. Análisis Modal
        try:
            modal = ModalAnalysis(self.sap_model)
            modal_res = modal.run()
            if modal_res and modal_res.get('df') is not None:
                self._last_modal_results = modal_res
                # Populate modal table
                df_modal = modal_res['df']
                tab = self.tabs_res["Modal"]
                table = tab["table"]
                lbl_state = tab["lbl_state"]
                
                # Format percentage columns
                display_df = df_modal.copy()
                pct_cols = ['UX', 'UY', 'RZ', 'SumUX', 'SumUY', 'SumRZ']
                for col in pct_cols:
                    if col in display_df.columns:
                        display_df[col] = (display_df[col] * 100).round(2)
                if 'Period' in display_df.columns:
                    display_df['Period'] = display_df['Period'].round(4)
                if 'Mode' in display_df.columns:
                    display_df['Mode'] = display_df['Mode'].astype(int)
                
                # Rename columns for display
                rename_map = {
                    'Mode': 'Modo', 'Period': 'Periodo\nseg.',
                    'UX': 'UX\n%', 'UY': 'UY\n%', 'RZ': 'RZ\n%',
                    'SumUX': 'SumUX\n%', 'SumUY': 'SumUY\n%', 'SumRZ': 'SumRZ\n%'
                }
                display_df = display_df.rename(columns=rename_map)
                
                table.clear()
                table.setRowCount(len(display_df))
                table.setColumnCount(len(display_df.columns))
                table.setHorizontalHeaderLabels(list(display_df.columns))
                
                for r in range(len(display_df)):
                    for c, col_name in enumerate(display_df.columns):
                        val = display_df.iloc[r, c]
                        text = f"{val:.2f}" if isinstance(val, float) else str(int(val)) if isinstance(val, (int, float)) else str(val)
                        item = QTableWidgetItem(text)
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        table.setItem(r, c, item)
                
                # Summary
                max_ux = modal_res['max_ux'] * 100
                max_uy = modal_res['max_uy'] * 100
                period_x = modal_res['period_x']
                period_y = modal_res['period_y']
                lbl_state.setText(
                    f"Tx = {period_x:.4f} s (UX = {max_ux:.2f}%)  |  "
                    f"Ty = {period_y:.4f} s (UY = {max_uy:.2f}%)"
                )
                lbl_state.setStyleSheet(
                    "background-color: #d1fae5; color: #047857; "
                    "font-weight: bold; padding: 4px;"
                )
                
                self._log(f"Modal: Tx={period_x:.4f}s, Ty={period_y:.4f}s")
                
                # Update context graph if modal tab is visible
                active_key = self.page_etabs.get_active_result_key()
                if active_key:
                    self._update_context_graph(active_key)
            else:
                self._log("Modal: Sin datos disponibles.")
        except Exception as e:
            self._log(f"Error Análisis Modal: {e}")
            traceback.print_exc()

        # 6. Reglas normativas sobre el modelo
        try:
            self._audit_model(c_peso, c_sx, c_sy)
        except Exception as e:
            self._log(f"Error en auditoría normativa: {e}")
            traceback.print_exc()

    def _populate_table(self, tab_dict, result_data):
        
        table = tab_dict["table"]
        lbl_state = tab_dict["lbl_state"]
        
        df = result_data.get("df")
        has_irreg = result_data.get("has_irregularity", False)
        
        if df is None or df.empty:
            lbl_state.setText("Sin datos")
            return
            
        # Update Banner
        if result_data.get("is_classification"):
            cls_name = result_data.get("classification", "-")
            r0 = result_data.get("r0", "-")
            pm = result_data.get("pct_muros_base", 0.0)
            pc = result_data.get("pct_cols_base", 0.0)
            lbl_state.setText(
                f"🏛 {cls_name} (R₀={r0})  |  Muros: {pm:.1f}%  •  Columnas: {pc:.1f}%"
            )
            lbl_state.setStyleSheet(
                "background-color: #dbeafe; color: #1e40af; font-weight: bold; padding: 4px;"
            )
        elif "max_drift_etabs" in result_data:
            mx, lim, f = result_data["max_drift"], result_data["limit"], result_data["factor"]
            ok = not has_irreg
            lbl_state.setText(
                f"{'✅ CUMPLE' if ok else '⚠ NO CUMPLE'} — Máx. {mx:.5f} {'≤' if ok else '>'} {lim:.4f}"
                f"  (ETABS {result_data['max_drift_etabs']:.5f} × {f:.3f})"
            )
            lbl_state.setToolTip(result_data.get("factor_note", ""))
            lbl_state.setStyleSheet(
                f"background-color: {'#d1fae5; color: #047857' if ok else '#fee2e2; color: #b91c1c'}; "
                "font-weight: bold; padding: 4px;"
            )
        elif result_data.get("is_informative"):
            lbl_state.setText("ℹ INFORMATIVO — Cortante actuante de entrepiso (requiere capacidad resistente)")
            lbl_state.setStyleSheet(
                "background-color: #e0f2fe; color: #0369a1; font-weight: bold; padding: 4px;"
            )
        elif result_data.get("no_data"):
            lbl_state.setText("ℹ SIN DATOS — el modelo no tiene losas para evaluar")
            lbl_state.setStyleSheet("background-color: #fef3c7; color: #b45309; font-weight: bold; padding: 4px;")
        elif result_data.get("review_stories") and not has_irreg:
            lbl_state.setText("⚠ REVISAR — sección neta del diafragma menor que 50%")
            lbl_state.setStyleSheet("background-color: #fef3c7; color: #b45309; font-weight: bold; padding: 4px;")
        elif has_irreg:
            lbl_state.setText("⚠ IRREGULAR / NO CUMPLE")
            lbl_state.setStyleSheet("background-color: #fee2e2; color: #b91c1c; font-weight: bold; padding: 4px;")
        else:
            lbl_state.setText("✅ REGULAR / CUMPLE")
            lbl_state.setStyleSheet("background-color: #d1fae5; color: #047857; font-weight: bold; padding: 4px;")
            
        # Fill Table
        table.clear()
        table.setRowCount(len(df))
        table.setColumnCount(len(df.columns))
        table.setHorizontalHeaderLabels(list(df.columns))
        
        for r in range(len(df)):
            for c, col_name in enumerate(df.columns):
                raw = df.iloc[r, c]
                val = f"{raw:.6g}" if isinstance(raw, float) else str(raw)
                item = QTableWidgetItem(val)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                
                if "NO CUMPLE" in val:
                    item.setBackground(QColor("#fee2e2"))
                    item.setForeground(QBrush(QColor("#b91c1c")))
                    item.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                elif val == "CUMPLE":
                    item.setBackground(QColor("#d1fae5"))
                    item.setForeground(QBrush(QColor("#047857")))
                    item.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                elif val in ("EXCLUIDO",) or val.startswith("NO APLICA"):
                    item.setBackground(QColor("#1c2128"))
                    item.setForeground(QBrush(QColor("#8b949e")))
                
                table.setItem(r, c, item)

        table.resizeColumnsToContents()
        for c in range(table.columnCount()):
            if table.columnWidth(c) < 88:
                table.setColumnWidth(c, 88)
            else:
                table.setColumnWidth(c, table.columnWidth(c) + 14)
        
        # Refresh contextual graph for the currently visible tab
        active_key = self.page_etabs.get_active_result_key()
        if active_key:
            self._update_context_graph(active_key)

    def _on_plan_table_row_clicked(self, row, col):
        """When user clicks a row in plan irregularity table, update graph for that story."""
        tab_key = self.page_etabs.get_active_result_key()
        if not tab_key or tab_key not in self.tabs_res:
            return

        table = self.tabs_res[tab_key]["table"]

        # Read story name from column 0 of the clicked row
        item = table.item(row, 0)
        if item is None:
            return
        story_name = item.text().strip()
        if not story_name:
            return

        self._plan_selected_story = story_name
        self._show_plan_image(tab_key, selected_story=story_name)

    # ==================================================================
    #   LOGIC: CONTEXTUAL GRAPH (ETABS PAGE)
    # ==================================================================

    # Tab config: string key -> col_name, label, color, graph_type
    _CTX_TAB_MAP = {
        "Rigidez X":       {"col_name": "Ki/K(i+1)",  "label": "Ki / K(i+1)",      "color": "#58a6ff", "type": "rigidez"},
        "Rigidez Y":       {"col_name": "Ki/K(i+1)",  "label": "Ki / K(i+1)",      "color": "#58a6ff", "type": "rigidez"},
        "Piso Débil X":    {"col_name": "V_X",        "label": "Cortante (tonf)",  "color": "#60a5fa", "type": "debil"},
        "Piso Débil Y":    {"col_name": "V_Y",        "label": "Cortante (tonf)",  "color": "#60a5fa", "type": "debil"},
        "Masa":            {"col_name": "Peso",       "label": "Peso (ton)",       "color": "#d2a8ff", "type": "masa"},
        "Geom. Vertical":  {"col_name": "Ratio X",    "label": "Ratio dim.",       "color": "#a78bfa", "type": "vertical_geom"},
        "Torsión X":       {"col_name": "Ratio",      "label": "Ratio Max/Avg",    "color": "#7ee787", "type": "torsion"},
        "Torsión Y":       {"col_name": "Ratio",      "label": "Ratio Max/Avg",    "color": "#7ee787", "type": "torsion"},
        "Esq. Entrantes":  {"col_name": "dx/Lx",      "label": "Ratio",            "color": "#fbbf24", "type": "planta"},
        "Disc. Diafragma": {"col_name": "Ratio",      "label": "Ratio",            "color": "#fbbf24", "type": "planta"},
        "Derivas X":       {"col_name": "Drift",      "label": "Drift",            "color": "#58a6ff", "type": "derivas"},
        "Derivas Y":       {"col_name": "Drift",      "label": "Drift",            "color": "#58a6ff", "type": "derivas"},
        "Sistema X":       {"col_name": "% Muros",    "label": "Participación (%)", "color": "#58a6ff", "type": "sistema"},
        "Sistema Y":       {"col_name": "% Muros",    "label": "Participación (%)", "color": "#58a6ff", "type": "sistema"},
        "Modal":           {"col_name": "UX",         "label": "PPMM",             "color": "#58a6ff", "type": "modal"},
    }

    @staticmethod
    def _find_col_index(table, col_name):
        """Find column index by header text (case-insensitive partial match)."""
        target = col_name.lower()
        for c in range(table.columnCount()):
            header = table.horizontalHeaderItem(c)
            if header and target in header.text().lower():
                return c
        return -1

    def _update_context_graph(self, tab_key):
        """Update the contextual graph with data and normative limit lines.
        
        Args:
            tab_key: string key identifying the active result tab.
        """
        # Skip if graph container is hidden (e.g. Modal tab active)
        if not self.page_etabs.ctx_graph_container.isVisible():
            return

        try:
            self._update_context_graph_impl(tab_key)
        except Exception:
            # Catch LinAlgError / Singular matrix from matplotlib when canvas
            # has zero or degenerate size (hide/show transitions, etc.)
            pass

    def _draw_empty_ctx_placeholder(self, text="Conecte ETABS y pulse VERIFICAR TODO"):
        """Dibuja un estado vacío limpio (sin ejes ni ticks) en el lienzo contextual."""
        if len(self.etabs_graph_canvas.fig.axes) != 1:
            self.etabs_graph_canvas.fig.clear()
            self.etabs_graph_canvas.axes = self.etabs_graph_canvas.fig.add_subplot(111)
        ax = self.etabs_graph_canvas.axes
        ax.clear()
        bg = '#0b101e'
        ax.set_facecolor(bg)
        self.etabs_graph_canvas.fig.set_facecolor(bg)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.grid(False)
        ax.text(0.5, 0.5, text, color='#6e7681', fontsize=12,
                ha='center', va='center', transform=ax.transAxes,
                fontweight='bold')
        self.etabs_graph_canvas.draw()

    def _update_context_graph_impl(self, tab_key):
        """Internal implementation of context graph update."""

        # Reset figure to single subplot if it was split (e.g. by modal view)
        if len(self.etabs_graph_canvas.fig.axes) != 1:
            self.etabs_graph_canvas.fig.clear()
            self.etabs_graph_canvas.axes = self.etabs_graph_canvas.fig.add_subplot(111)
        
        ax = self.etabs_graph_canvas.axes
        ax.clear()
        ax.set_aspect('auto')  # Reset aspect ratio (plan tabs set 'equal')

        # ── Dark theme base (restore spines hidden by empty placeholder) ──
        bg = '#0b101e'
        ax.set_facecolor(bg)
        self.etabs_graph_canvas.fig.set_facecolor(bg)
        ax.tick_params(colors='#8b949e', labelsize=9)
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        ax.spines['left'].set_visible(True)
        ax.spines['bottom'].set_visible(True)
        ax.spines['left'].set_color('#1c2333')
        ax.spines['bottom'].set_color('#1c2333')
        ax.grid(True, color='#1c2333', linestyle=':', linewidth=0.5, alpha=0.6)

        # ── Resolve tab ──────────────────────────────────────────────
        if not tab_key or tab_key not in self.tabs_res:
            self._draw_empty_ctx_placeholder()
            return

        # ── Plan irregularity tabs: show rendered floor plan image ──
        cfg = self._CTX_TAB_MAP.get(tab_key, {})
        if cfg.get("type") == "planta":
            self._show_plan_image(tab_key)
            return

        # ── Modal participation: graph hidden, table uses full space ──
        if cfg.get("type") == "modal":
            return

        # ── Vertical geometric irregularity: bar chart ──
        if cfg.get("type") == "vertical_geom":
            self._show_vertical_geom_chart(tab_key)
            return

        # ── Structural system classification: stacked horizontal bar chart ──
        if cfg.get("type") == "sistema":
            self._show_system_chart(tab_key)
            return

        table = self.tabs_res[tab_key]["table"]

        if table.rowCount() == 0 or table.columnCount() < 2:
            self._draw_empty_ctx_placeholder("Sin datos — pulse VERIFICAR TODO")
            return

        cfg = self._CTX_TAB_MAP.get(tab_key, {"col_name": "", "label": "Valor", "color": "#58a6ff", "type": "none"})
        x_label = cfg["label"]
        line_color = cfg["color"]
        graph_type = cfg["type"]

        # Find column by header name
        value_col = self._find_col_index(table, cfg["col_name"])
        if value_col < 0:
            # Fallback: use column 1
            value_col = 1

        # ── Helper: preserve real ETABS elevation order (Top->Bottom -> Bottom->Top) ──
        def order_bottom_to_top(rows_list):
            rev = list(reversed(rows_list))
            base_rows = [r for r in rev if str(r[0]).strip().upper() == "BASE"]
            other_rows = [r for r in rev if str(r[0]).strip().upper() != "BASE"]
            return base_rows + other_rows

        # ==============================================================
        # MASA — fully custom extraction & plot
        # ==============================================================
        if graph_type == "masa":
            col_r1 = self._find_col_index(table, "Mi/M(i+1)")
            col_r2 = self._find_col_index(table, "Mi/M(i-1)")
            col_verif = self._find_col_index(table, "Verificación")
            if col_verif < 0:
                col_verif = self._find_col_index(table, "Verificacion")

            stories = []
            ratios = []
            verifs = []
            for row in range(table.rowCount()):
                item_story = table.item(row, 0)
                if item_story is None:
                    continue
                story_text = item_story.text().strip()

                # Read both ratio columns and keep the max
                r1 = r2 = None
                if col_r1 >= 0:
                    it = table.item(row, col_r1)
                    if it and it.text().strip() not in ("-", ""):
                        try: r1 = float(it.text().strip())
                        except ValueError: pass
                if col_r2 >= 0:
                    it = table.item(row, col_r2)
                    if it and it.text().strip() not in ("-", ""):
                        try: r2 = float(it.text().strip())
                        except ValueError: pass

                if r1 is None and r2 is None:
                    continue
                ratio_max = max(v for v in (r1, r2) if v is not None)

                # Verification text
                verif_text = "CUMPLE"
                if col_verif >= 0:
                    it = table.item(row, col_verif)
                    if it:
                        verif_text = it.text().strip()

                stories.append(story_text)
                ratios.append(ratio_max)
                verifs.append(verif_text)

            if not stories:
                ax.text(0.5, 0.5, "Sin datos numéricos", color='#30363d',
                        fontsize=14, ha='center', va='center',
                        transform=ax.transAxes, fontweight='bold')
                self.etabs_graph_canvas.draw()
                return

            # Order bottom-to-top preserving ETABS order
            paired = order_bottom_to_top(list(zip(stories, ratios, verifs)))
            stories_sorted = [p[0] for p in paired]
            values_sorted  = [p[1] for p in paired]
            verifs_sorted  = [p[2] for p in paired]
            y_pos = list(range(len(stories_sorted)))

            # ── Masa-specific spine styling ──
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.spines['left'].set_color('#1c2333')
            ax.spines['bottom'].set_color('#1c2333')

            # Lavender / neon-blue connecting line
            ax.plot(values_sorted, y_pos, color='#b4a7ff', linewidth=1.2,
                    linestyle='-', alpha=0.6, zorder=2)

            # Translucent fill under the curve (same style as other tabs)
            ax.fill_betweenx(y_pos, 0, values_sorted, alpha=0.06, color='#b4a7ff')

            # Color-coded scatter points (neon vibrant)
            added_green = False
            added_red = False
            for i, (xv, yv, vf) in enumerate(zip(values_sorted, y_pos, verifs_sorted)):
                if "NO CUMPLE" in vf:
                    c = '#ff6b6b'   # neon red
                    lbl = 'Irregular (NO CUMPLE)' if not added_red else None
                    added_red = True
                else:
                    c = '#39d98a'   # neon green
                    lbl = 'Cumple' if not added_green else None
                    added_green = True
                ax.plot(xv, yv, marker='o', markersize=9, color=c,
                        markeredgecolor='#ffffff', markeredgewidth=1.5,
                        zorder=4, label=lbl, linestyle='None')

            # Limit line at 1.5
            ax.axvline(x=1.5, color='#f85149', linewidth=2.0, linestyle='-',
                       alpha=0.95, zorder=2, label='Límite 1.50')
            ax.text(1.5, 0.96, ' 1.50', transform=ax.get_xaxis_transform(), color='#f85149',
                    fontsize=8, fontweight='bold', va='top')

            # Shaded irregularity zone (x > 1.5)
            x_max = ax.get_xlim()[1]
            if x_max < 1.6:
                x_max = max(max(values_sorted) * 1.15, 1.8)
            ax.axvspan(1.5, x_max, color='#f85149', alpha=0.10, zorder=1)
            ax.text((1.5 + x_max) / 2, y_pos[0] - 0.3, 'Zona Irregular',
                    color='#f85149', fontsize=8, fontstyle='italic',
                    ha='center', va='top', alpha=0.7)
            ax.set_xlim(right=x_max)

            # Axes & typography
            ax.set_yticks(y_pos)
            ax.set_yticklabels(stories_sorted, color='#e6edf3', fontsize=9)
            ax.set_xlabel('Ratio de Masa (max Mi/Madj)', color='#c9d1d9', fontsize=10)
            ax.set_ylabel('Piso', color='#c9d1d9', fontsize=10)
            ax.tick_params(axis='x', colors='#c9d1d9', labelsize=9)

            ax.set_title(tab_key, color='#e6edf3', fontsize=12,
                         fontweight='bold', pad=12)

            ax.legend(loc='lower right', fontsize=8,
                      facecolor='#0d1117', edgecolor='#1c2333',
                      labelcolor='#e6edf3', framealpha=0.92)

            self.etabs_graph_canvas.fig.tight_layout(pad=1.5)
            self.etabs_graph_canvas.draw()
            return

        # ==============================================================
        # ALL OTHER TABS — generic extraction & plot
        # ==============================================================
        stories = []
        values = []
        for row in range(table.rowCount()):
            item_story = table.item(row, 0)
            item_val = table.item(row, value_col)
            if item_story is None or item_val is None:
                continue
            story_text = item_story.text().strip()
            val_text = item_val.text().strip()
            if val_text == "-":
                continue
            try:
                val = float(val_text)
            except (ValueError, TypeError):
                continue
            stories.append(story_text)
            values.append(val)

        if not stories:
            ax.text(0.5, 0.5, "Sin datos numéricos", color='#30363d',
                    fontsize=14, ha='center', va='center',
                    transform=ax.transAxes, fontweight='bold')
            self.etabs_graph_canvas.draw()
            return

        paired = order_bottom_to_top(list(zip(stories, values)))
        stories_sorted = [p[0] for p in paired]
        values_sorted = [p[1] for p in paired]
        y_pos = list(range(len(stories_sorted)))

        # ── Plot data ─────────────────────────────────────────────────
        if graph_type == "debil":
            ax.barh(y_pos, values_sorted, color=line_color, alpha=0.85,
                    height=0.6, edgecolor='#1e3a8a', linewidth=0.5,
                    label='Cortante de entrepiso (tonf)')
        else:
            ax.plot(values_sorted, y_pos, color=line_color, linewidth=2.2,
                    marker='o', markersize=7, markerfacecolor=line_color,
                    markeredgecolor='#ffffff', markeredgewidth=1.2,
                    zorder=3, label='Respuesta Estructural')
            if graph_type != "rigidez":
                ax.fill_betweenx(y_pos, 0, values_sorted, alpha=0.07, color=line_color)

        # ── Draw normative limit lines ────────────────────────────────
        x_trans = ax.get_xaxis_transform()
        if graph_type == "rigidez":
            shade_stiffness_zones(ax, values_sorted, '#f85149', '#3fb950')
            ax.axvline(x=0.70, color='#f85149', linewidth=1.8, linestyle='--',
                       alpha=0.9, zorder=2, label='Mínimo: irregular si < 0.70')
            ax.axvline(x=0.60, color='#f0883e', linewidth=1.8, linestyle='--',
                       alpha=0.9, zorder=2, label='Extrema si < 0.60')
            ax.text(0.70, 0.96, ' 0.70', transform=x_trans, color='#f85149',
                    fontsize=8, fontweight='bold', va='top')
            ax.text(0.60, 0.96, ' 0.60', transform=x_trans, color='#f0883e',
                    fontsize=8, fontweight='bold', va='top')

        elif graph_type == "torsion":
            ax.axvline(x=1.3, color='#f85149', linewidth=1.8, linestyle='--',
                       alpha=0.9, zorder=2, label='Irregularidad (1.30)')
            ax.axvline(x=1.5, color='#f0883e', linewidth=1.8, linestyle='--',
                       alpha=0.9, zorder=2, label='Extrema (1.50)')
            ax.text(1.3, 0.96, ' 1.30', transform=x_trans, color='#f85149',
                    fontsize=8, fontweight='bold', va='top')
            ax.text(1.5, 0.96, ' 1.50', transform=x_trans, color='#f0883e',
                    fontsize=8, fontweight='bold', va='top')

        elif graph_type == "derivas":
            material = self.page_etabs.combo_material.currentText()
            drift_limit = DRIFT_LIMITS.get(material, 0.007)
            ax.axvline(x=drift_limit, color='#f85149', linewidth=1.8,
                       linestyle='--', alpha=0.9, zorder=2,
                       label=f'Límite {material} ({drift_limit})')
            ax.text(drift_limit, 0.96,
                    f' {drift_limit}', transform=x_trans, color='#f85149',
                    fontsize=8, fontweight='bold', va='top')

        # ── Axes & labels ─────────────────────────────────────────────
        ax.set_yticks(y_pos)
        ax.set_yticklabels(stories_sorted)
        ax.set_xlabel(x_label, color='#8b949e', fontsize=10)
        ax.set_ylabel('Piso', color='#8b949e', fontsize=10)

        ax.set_title(tab_key, color='#e6edf3', fontsize=11,
                     fontweight='bold', pad=14)

        # ── Legend ────────────────────────────────────────────────────
        legend = ax.legend(
            loc='lower left' if graph_type == "rigidez" else 'lower right', fontsize=8,
            facecolor='#161b22', edgecolor='#30363d',
            labelcolor='#c9d1d9', framealpha=0.9
        )

        # ── Draw ──────────────────────────────────────────────────────
        self.etabs_graph_canvas.fig.tight_layout(pad=1.5)
        self.etabs_graph_canvas.draw()

    def _show_plan_image(self, tab_key, selected_story=None):
        """Render a floor plan image in the graph canvas for plan irregularity tabs."""
        ax = self.etabs_graph_canvas.axes
        ax.clear()
        bg = '#0b101e'
        ax.set_facecolor(bg)
        self.etabs_graph_canvas.fig.set_facecolor(bg)

        try:
            per_story = (self._last_irreg_results or {}).get('_plan_per_story', {})
            geom_ext = getattr(self, '_last_geometry_extractor', None)

            if not per_story or geom_ext is None:
                ax.text(0.5, 0.5, 'Ejecute VERIFICAR TODO\npara ver las plantas',
                        color='#8b949e', fontsize=12, ha='center', va='center',
                        transform=ax.transAxes, fontweight='bold')
                self.etabs_graph_canvas.draw()
                return

            # Use selected story if provided, otherwise pick the first available
            story_name = None
            result = None

            if selected_story and selected_story in per_story:
                story_name = selected_story
                result = per_story[selected_story]
            else:
                # Fallback: first story with a perimeter polygon
                for sname, res in per_story.items():
                    if res.get('perimeter') is not None:
                        story_name = sname
                        result = res
                        break

            if story_name is None:
                ax.text(0.5, 0.5, 'No se pudo construir\nla planta',
                        color='#8b949e', fontsize=12, ha='center', va='center',
                        transform=ax.transAxes, fontweight='bold')
                self.etabs_graph_canvas.draw()
                return

            floor_geom = geom_ext.get_floor_geometry(story_name)
            if floor_geom is None:
                self.etabs_graph_canvas.draw()
                return

            # Render directly onto the canvas axes
            is_diaphragm = 'Diafragma' in tab_key

            if is_diaphragm:
                self._render_diaphragm_inline(ax, floor_geom, result, story_name)
            else:
                self._render_plan_inline(ax, floor_geom, result, story_name)

        except Exception as e:
            ax.text(0.5, 0.5, f'Error: {e}', color='#f85149', fontsize=10,
                    ha='center', va='center', transform=ax.transAxes)

        self.etabs_graph_canvas.fig.tight_layout(pad=1.0)
        self.etabs_graph_canvas.draw()

    def _show_modal_graphs(self, ax_unused):
        """Render dual subplots for modal participation on the ETABS context canvas."""
        import numpy as np

        data = self._last_modal_results
        if not data or data.get('df') is None:
            ax_unused.text(0.5, 0.5, "Sin datos modales", color='#30363d',
                           fontsize=14, ha='center', va='center',
                           transform=ax_unused.transAxes, fontweight='bold')
            self.etabs_graph_canvas.draw()
            return

        df = data['df']
        bg = '#0b101e'
        
        # Clear entire figure and create two subplots
        self.etabs_graph_canvas.fig.clear()
        self.etabs_graph_canvas.fig.set_facecolor(bg)
        ax1, ax2 = self.etabs_graph_canvas.fig.subplots(1, 2)

        modes = df['Mode'].astype(int).values
        x = np.arange(len(modes))
        bar_width = 0.25

        # ── Subplot 1: Participación modal por modo (barras) ──
        ax1.set_facecolor(bg)
        for spine in ax1.spines.values():
            spine.set_color('#1c2333')
        ax1.tick_params(colors='#8b949e', labelsize=8)
        ax1.grid(True, axis='y', color='#1c2333', linestyle=':', linewidth=0.5, alpha=0.6)

        ux_vals = (df['UX'].values * 100) if 'UX' in df.columns else np.zeros(len(modes))
        uy_vals = (df['UY'].values * 100) if 'UY' in df.columns else np.zeros(len(modes))
        rz_vals = (df['RZ'].values * 100) if 'RZ' in df.columns else np.zeros(len(modes))

        bars_ux = ax1.bar(x - bar_width, ux_vals, bar_width, color='#58a6ff',
                          label='UX', alpha=0.9, edgecolor='#ffffff', linewidth=0.3)
        bars_uy = ax1.bar(x, uy_vals, bar_width, color='#f78166',
                          label='UY', alpha=0.9, edgecolor='#ffffff', linewidth=0.3)
        bars_rz = ax1.bar(x + bar_width, rz_vals, bar_width, color='#7ee787',
                          label='RZ', alpha=0.9, edgecolor='#ffffff', linewidth=0.3)

        ax1.set_xticks(x)
        ax1.set_xticklabels([str(m) for m in modes], fontsize=7)
        ax1.set_xlabel('Modo', color='#c9d1d9', fontsize=9)
        ax1.set_ylabel('Participación (%)', color='#c9d1d9', fontsize=9)
        ax1.set_title('Participación Modal por Modo', color='#e6edf3',
                       fontsize=10, fontweight='bold', pad=8)
        ax1.legend(fontsize=7, facecolor=bg, edgecolor='#1c2333',
                   labelcolor='#e6edf3', loc='upper right')

        # ── Subplot 2: Masa acumulada (líneas) ──
        ax2.set_facecolor(bg)
        for spine in ax2.spines.values():
            spine.set_color('#1c2333')
        ax2.tick_params(colors='#8b949e', labelsize=8)
        ax2.grid(True, color='#1c2333', linestyle=':', linewidth=0.5, alpha=0.6)

        sum_ux = (df['SumUX'].values * 100) if 'SumUX' in df.columns else np.zeros(len(modes))
        sum_uy = (df['SumUY'].values * 100) if 'SumUY' in df.columns else np.zeros(len(modes))

        ax2.plot(x, sum_ux, color='#58a6ff', linewidth=2.5, marker='o',
                 markersize=5, markerfacecolor='#58a6ff', markeredgecolor='#ffffff',
                 markeredgewidth=1, label='SumUX', zorder=3)
        ax2.plot(x, sum_uy, color='#f78166', linewidth=2.5, marker='s',
                 markersize=5, markerfacecolor='#f78166', markeredgecolor='#ffffff',
                 markeredgewidth=1, label='SumUY', zorder=3)

        # 90% threshold line
        ax2.axhline(y=90, color='#f85149', linewidth=1.5, linestyle='--',
                     alpha=0.8, label='90% (mínimo E.030)', zorder=2)
        ax2.text(x[-1] + 0.3, 90, '90%', color='#f85149', fontsize=8,
                 fontweight='bold', va='center')

        # Fill area under 90%
        ax2.fill_between(x, sum_ux, 90, where=(sum_ux < 90),
                          alpha=0.08, color='#f85149', interpolate=True)

        ax2.set_xticks(x)
        ax2.set_xticklabels([str(m) for m in modes], fontsize=7)
        ax2.set_xlabel('Modo', color='#c9d1d9', fontsize=9)
        ax2.set_ylabel('Masa Acumulada (%)', color='#c9d1d9', fontsize=9)
        ax2.set_title('Masa Acumulada', color='#e6edf3',
                       fontsize=10, fontweight='bold', pad=8)
        ax2.set_ylim(0, 105)
        ax2.legend(fontsize=7, facecolor=bg, edgecolor='#1c2333',
                   labelcolor='#e6edf3', loc='lower right')

        self.etabs_graph_canvas.fig.tight_layout(pad=1.5)
        
        # Reassign axes reference (fig.clear() removed the old one)
        self.etabs_graph_canvas.axes = ax1
        self.etabs_graph_canvas.draw()

    def _show_vertical_geom_chart(self, tab_key):
        """Render a horizontal bar chart for vertical geometric irregularity."""
        import numpy as np

        ax = self.etabs_graph_canvas.axes
        ax.clear()
        bg = '#0b101e'
        ax.set_facecolor(bg)
        self.etabs_graph_canvas.fig.set_facecolor(bg)
        for spine in ax.spines.values():
            spine.set_color('#1c2333')

        geom_vert = (self._last_irreg_results or {}).get('geometria_vertical', {})
        dims = geom_vert.get('dimensions', {})

        if not dims:
            ax.text(0.5, 0.5, 'Ejecute VERIFICAR TODO',
                    color='#8b949e', fontsize=12, ha='center', va='center',
                    transform=ax.transAxes, fontweight='bold')
            self.etabs_graph_canvas.draw()
            return

        # Order stories bottom-to-top for visual
        story_names = list(reversed(list(dims.keys())))
        lx_vals = [dims[s][0] for s in story_names]
        ly_vals = [dims[s][1] for s in story_names]

        y_pos = np.arange(len(story_names))
        bar_h = 0.35

        # Colors per story
        colors_lx = []
        colors_ly = []
        n = len(story_names)
        for i, sname in enumerate(story_names):
            # Compare with adjacent (story below = i-1 in this reversed list)
            lx_i, ly_i = dims[sname]
            is_irreg = False
            if i > 0:  # has a story below
                prev = story_names[i - 1]
                lx_p, ly_p = dims[prev]
                if lx_p > 0 and lx_i / lx_p > 1.30:
                    is_irreg = True
                if ly_p > 0 and ly_i / ly_p > 1.30:
                    is_irreg = True
            if is_irreg:
                colors_lx.append('#f85149')
                colors_ly.append('#f8514988')
            else:
                colors_lx.append('#58a6ff')
                colors_ly.append('#7ee787')

        ax.barh(y_pos + bar_h / 2, lx_vals, bar_h, color=colors_lx,
                edgecolor='#30363d', linewidth=0.5, label='Lx')
        ax.barh(y_pos - bar_h / 2, ly_vals, bar_h, color=colors_ly,
                edgecolor='#30363d', linewidth=0.5, label='Ly')

        # Value labels
        for i, (lx, ly) in enumerate(zip(lx_vals, ly_vals)):
            ax.text(lx + 0.1, i + bar_h / 2, f'{lx:.1f}m', va='center',
                    fontsize=8, color='#e6edf3')
            ax.text(ly + 0.1, i - bar_h / 2, f'{ly:.1f}m', va='center',
                    fontsize=8, color='#e6edf3')

        ax.set_yticks(y_pos)
        ax.set_yticklabels(story_names, color='#e6edf3', fontsize=9)
        ax.tick_params(axis='x', colors='#8b949e', labelsize=8)
        ax.set_xlabel('Dim. en planta (m)', color='#8b949e', fontsize=10)
        ax.set_ylabel('Piso', color='#8b949e', fontsize=10)

        has_irreg = geom_vert.get('has_irregularity', False)
        status = 'IRREGULAR (Ia=0.90)' if has_irreg else 'REGULAR'
        status_color = '#f85149' if has_irreg else '#3fb950'
        ax.set_title(f'Geom. Vertical  --  {status}',
                     color=status_color, fontsize=11, fontweight='bold', pad=10)

        ax.legend(loc='lower right', fontsize=8, facecolor='#161b22',
                  edgecolor='#30363d', labelcolor='#c9d1d9', framealpha=0.9)

        ax.grid(True, axis='x', color='#1c2333', linestyle=':', linewidth=0.5, alpha=0.6)

        self.etabs_graph_canvas.fig.tight_layout(pad=1.5)
        self.etabs_graph_canvas.draw()

    def _show_system_chart(self, tab_key):
        """Render stacked horizontal bars (% Muros vs % Columnas) for system classification."""
        import numpy as np

        ax = self.etabs_graph_canvas.axes
        ax.clear()
        bg = '#0b101e'
        ax.set_facecolor(bg)
        self.etabs_graph_canvas.fig.set_facecolor(bg)
        for spine in ax.spines.values():
            spine.set_color('#1c2333')

        table = self.tabs_res[tab_key]["table"]
        if table.rowCount() == 0:
            ax.text(0.5, 0.5, 'Ejecute VERIFICAR TODO',
                    color='#8b949e', fontsize=12, ha='center', va='center',
                    transform=ax.transAxes, fontweight='bold')
            self.etabs_graph_canvas.draw()
            return

        col_m = self._find_col_index(table, "% Muros")
        col_c = self._find_col_index(table, "% Columnas")
        if col_m < 0 or col_c < 0:
            self.etabs_graph_canvas.draw()
            return

        rows = []
        for r in range(table.rowCount()):
            it_s = table.item(r, 0)
            it_m = table.item(r, col_m)
            it_c = table.item(r, col_c)
            if not it_s or not it_m or not it_c:
                continue
            try:
                pm = float(it_m.text().replace('%', '').strip())
                pc = float(it_c.text().replace('%', '').strip())
                rows.append((it_s.text().strip(), pm, pc))
            except ValueError:
                continue

        if not rows:
            ax.text(0.5, 0.5, 'Sin datos numéricos',
                    color='#30363d', fontsize=14, ha='center', va='center',
                    transform=ax.transAxes, fontweight='bold')
            self.etabs_graph_canvas.draw()
            return

        rows = list(reversed(rows))
        stories = [x[0] for x in rows]
        pm_vals = np.array([x[1] for x in rows])
        pc_vals = np.array([x[2] for x in rows])
        y_pos = np.arange(len(stories))

        ax.barh(y_pos, pm_vals, color='#58a6ff', alpha=0.9, height=0.6, label='% Muros')
        ax.barh(y_pos, pc_vals, left=pm_vals, color='#f0883e', alpha=0.85, height=0.6, label='% Columnas')

        ax.axvline(x=20, color='#d29922', linewidth=1.6, linestyle='--', label='Dual (20%)')
        ax.axvline(x=70, color='#f85149', linewidth=1.6, linestyle='--', label='Muros (70%)')

        ax.set_yticks(y_pos)
        ax.set_yticklabels(stories, color='#e6edf3', fontsize=9)
        ax.tick_params(axis='x', colors='#8b949e', labelsize=8)
        ax.set_xlim(0, max(105.0, float((pm_vals + pc_vals).max()) * 1.05))
        ax.set_xlabel('Participación en cortante (%)', color='#8b949e', fontsize=10)
        ax.set_ylabel('Piso', color='#8b949e', fontsize=10)
        ax.set_title(f'Clasificación del Sistema — {tab_key}',
                     color='#e6edf3', fontsize=11, fontweight='bold', pad=22)
        ax.legend(loc='lower center', bbox_to_anchor=(0.5, 1.00), ncol=4,
                  fontsize=8, facecolor='#161b22',
                  edgecolor='#30363d', labelcolor='#c9d1d9', framealpha=0.9)
        ax.grid(True, axis='x', color='#1c2333', linestyle=':', linewidth=0.5, alpha=0.6)

        self.etabs_graph_canvas.fig.tight_layout(pad=1.5)
        self.etabs_graph_canvas.draw()

    def _render_plan_inline(self, ax, floor_geom, result, story_name):
        """Draw floor plan with reentrant corner annotations directly on dark-themed axes."""
        from matplotlib.collections import LineCollection
        from matplotlib.patches import Polygon as MplPolygon

        joints = floor_geom['joints']
        frames = floor_geom['frames']
        areas = floor_geom.get('areas', {})

        # Draw slabs
        for aname, adata in areas.items():
            pts = adata.get('coords', [])
            if len(pts) >= 3:
                poly = MplPolygon(pts, closed=True, facecolor='#1e3a5f',
                                  edgecolor='#3b82f6', linewidth=0.8, alpha=0.4, zorder=1)
                ax.add_patch(poly)

        # Draw frames (beams as lines)
        coords = {row['Joint']: (row['X'], row['Y']) for _, row in joints.iterrows()}
        beam_lines = []
        for _, row in frames.iterrows():
            ji, jj = str(row['JointI']), str(row['JointJ'])
            if ji in coords and jj in coords:
                beam_lines.append([coords[ji], coords[jj]])
        if beam_lines:
            lc = LineCollection(beam_lines, colors='#58a6ff', linewidths=1.5, zorder=3)
            ax.add_collection(lc)

        # Draw perimeter
        perimeter = result.get('perimeter')
        if perimeter is not None:
            ext = list(perimeter.exterior.coords)
            poly_p = MplPolygon(ext, closed=True, fill=False,
                                edgecolor='#e6edf3', linewidth=2.0, zorder=4)
            ax.add_patch(poly_p)

        # Mark concave vertices
        re_result = result.get('reentrant', {})
        has_re = re_result.get('has_irregularity', False)
        for v in re_result.get('concave_vertices', []):
            px, py = v['point']
            color = '#f85149' if has_re else '#3fb950'
            ax.plot(px, py, 'o', color=color, markersize=10,
                    markeredgecolor='white', markeredgewidth=0.8, zorder=10)

        # Info text
        lx = re_result.get('Lx_total', 0)
        ly = re_result.get('Ly_total', 0)
        rx = re_result.get('ratio_x', 0)
        ry = re_result.get('ratio_y', 0)
        info = f"Lx={lx:.1f}  Ly={ly:.1f}  dx/Lx={rx*100:.1f}%  dy/Ly={ry*100:.1f}%"
        status = '⚠ IRREGULAR' if has_re else '✅ REGULAR'
        text_color = '#f85149' if has_re else '#3fb950'

        ax.set_title(f'Esquinas Entrantes — {story_name}',
                     color='#e6edf3', fontsize=11, fontweight='bold', pad=10)
        ax.text(0.02, 0.02, f'{info}\n{status}', transform=ax.transAxes,
                fontsize=8, color=text_color, va='bottom',
                fontfamily='monospace',
                bbox=dict(boxstyle='round,pad=0.3', facecolor='#0d1117',
                          edgecolor=text_color, alpha=0.9), zorder=20)

        ax.set_xlabel('X (m)', color='#8b949e', fontsize=9)
        ax.set_ylabel('Y (m)', color='#8b949e', fontsize=9)
        ax.set_aspect('equal')
        if not joints.empty:
            mx = (joints['X'].max() - joints['X'].min()) * 0.1 + 1
            my = (joints['Y'].max() - joints['Y'].min()) * 0.1 + 1
            ax.set_xlim(joints['X'].min() - mx, joints['X'].max() + mx)
            ax.set_ylim(joints['Y'].min() - my, joints['Y'].max() + my)

    def _render_diaphragm_inline(self, ax, floor_geom, result, story_name):
        """Draw diaphragm discontinuity check directly on dark-themed axes."""
        from matplotlib.patches import Polygon as MplPolygon, Patch
        from shapely.geometry import Polygon as ShapelyPolygon, MultiPolygon

        joints = floor_geom['joints']
        areas = floor_geom.get('areas', {})

        def _draw_geom(geom, **kwargs):
            """Draw a Shapely Polygon/MultiPolygon onto ax."""
            if geom is None or geom.is_empty:
                return
            polys = []
            if isinstance(geom, ShapelyPolygon):
                polys = [geom]
            elif isinstance(geom, MultiPolygon):
                polys = list(geom.geoms)
            else:
                try:
                    polys = [g for g in geom.geoms
                             if isinstance(g, ShapelyPolygon) and g.area > 0]
                except Exception:
                    return
            for p in polys:
                if p.is_empty or p.area <= 0:
                    continue
                ext = list(p.exterior.coords)
                patch = MplPolygon(ext, closed=True, **kwargs)
                ax.add_patch(patch)

        # Draw perimeter outline (structural perimeter from frames)
        perimeter = result.get('perimeter')
        if perimeter is not None:
            _draw_geom(perimeter, facecolor='none',
                       edgecolor='#e6edf3', linewidth=2.0, zorder=4)

        # Draw unified slabs
        slab_union = result.get('slab_union')
        if slab_union is not None:
            _draw_geom(slab_union, facecolor='#1e3a5f',
                       edgecolor='#3b82f6', linewidth=0.8, alpha=0.7, zorder=2)
        else:
            # Fallback: draw individual slabs
            for aname, adata in areas.items():
                pts = adata.get('coords', [])
                if len(pts) >= 3:
                    poly = MplPolygon(pts, closed=True, facecolor='#1e3a5f',
                                      edgecolor='#3b82f6', linewidth=0.8,
                                      alpha=0.7, zorder=2)
                    ax.add_patch(poly)

        # Draw openings with hatch
        opening_polygons = result.get('opening_polygons', [])
        for op in opening_polygons:
            _draw_geom(op, facecolor='#3b1a1a', edgecolor='#f85149',
                       linewidth=1.0, hatch='///', alpha=0.5, zorder=3)

        # Info text
        di = result.get('diaphragm', {})
        gross = di.get('gross_area', 0)
        slab = di.get('slab_area', 0)
        opening = di.get('opening_area', 0)
        ratio = di.get('ratio', 0)
        has_di = di.get('has_irregularity', False)

        info = (f'Bruta={gross:.1f}m²  Losas={slab:.1f}m²\n'
                f'Aberturas={opening:.1f}m² ({ratio*100:.1f}%)')
        status = '⚠ IRREGULAR' if has_di else '✅ REGULAR'
        text_color = '#f85149' if has_di else '#3fb950'

        ax.set_title(f'Disc. Diafragma — {story_name}',
                     color='#e6edf3', fontsize=11, fontweight='bold', pad=10)
        ax.text(0.02, 0.02, f'{info}\n{status}', transform=ax.transAxes,
                fontsize=8, color=text_color, va='bottom',
                fontfamily='monospace',
                bbox=dict(boxstyle='round,pad=0.3', facecolor='#0d1117',
                          edgecolor=text_color, alpha=0.9), zorder=20)

        # Legend
        legend_elements = [
            Patch(facecolor='#1e3a5f', edgecolor='#3b82f6', label='Losa'),
            Patch(facecolor='#3b1a1a', edgecolor='#f85149', hatch='///', alpha=0.5, label='Abertura'),
        ]
        ax.legend(handles=legend_elements, loc='upper right', fontsize=8,
                  facecolor='#0d1117', edgecolor='#1c2333',
                  labelcolor='#e6edf3', framealpha=0.9)

        ax.set_xlabel('X (m)', color='#8b949e', fontsize=9)
        ax.set_ylabel('Y (m)', color='#8b949e', fontsize=9)
        ax.set_aspect('equal')
        if not joints.empty:
            mx = (joints['X'].max() - joints['X'].min()) * 0.1 + 1
            my = (joints['Y'].max() - joints['Y'].min()) * 0.1 + 1
            ax.set_xlim(joints['X'].min() - mx, joints['X'].max() + mx)
            ax.set_ylim(joints['Y'].min() - my, joints['Y'].max() + my)

    # ==================================================================
    #   LOGIC: REPORT CONFIG, COVER EDITOR, DRAFT PREVIEW & EXPORT
    # ==================================================================
    def _load_report_config_into_ui(self):
        pr = self.page_report
        cfg = self.report_config
        cov = cfg.cover

        widgets_to_block = (
            pr.combo_template, pr.txt_cover_title, pr.txt_cover_subtitle,
            pr.txt_institution_header, pr.txt_company_name, pr.txt_cover_location,
            pr.txt_cover_date, pr.txt_cover_author, pr.txt_cover_reviewer,
            pr.chk_secondary_logo, pr.chk_sidebar_bar,
            pr.chk_primary_logo, pr.chk_divider_line,
            pr.combo_logo1_align, pr.combo_logo2_align,
            pr.spin_logo1_scale, pr.spin_logo2_scale,
            pr.spin_sidebar_width, pr.spin_struct_scale, pr.combo_struct_align,
            pr.combo_export_format, pr.chk_ask_folder,
        )
        for w in widgets_to_block:
            w.blockSignals(True)

        idx_t = pr.combo_template.findData(cov.template_id)
        if idx_t >= 0:
            pr.combo_template.setCurrentIndex(idx_t)
        pr.txt_cover_title.setText(cov.title)
        pr.txt_cover_subtitle.setText(cov.subtitle)
        pr.txt_institution_header.setText(cov.institution_header)
        pr.txt_company_name.setText(cov.company_name)
        pr.txt_cover_location.setText(cov.location_text)
        pr.txt_cover_date.setText(cov.date_text)
        pr.txt_cover_author.setText(cov.author_name)
        pr.txt_cover_reviewer.setText(cov.reviewer_name)
        pr.chk_primary_logo.setChecked(bool(cov.show_primary_logo))
        pr.chk_secondary_logo.setChecked(bool(cov.show_secondary_logo))
        pr.chk_divider_line.setChecked(bool(cov.show_divider_line))
        pr.chk_sidebar_bar.setChecked(bool(cov.show_sidebar_bar))

        i_a1 = pr.combo_logo1_align.findData(cov.primary_logo_align)
        if i_a1 >= 0:
            pr.combo_logo1_align.setCurrentIndex(i_a1)
        i_a2 = pr.combo_logo2_align.findData(cov.secondary_logo_align)
        if i_a2 >= 0:
            pr.combo_logo2_align.setCurrentIndex(i_a2)
        pr.spin_logo1_scale.setValue(float(cov.primary_logo_scale))
        pr.spin_logo2_scale.setValue(float(cov.secondary_logo_scale))
        pr.spin_sidebar_width.setValue(int(cov.sidebar_width_pt))
        pr.spin_struct_scale.setValue(float(cov.structure_scale))
        pr.combo_struct_align.setCurrentIndex(max(0, pr.combo_struct_align.findData(cov.structure_align)))

        pr.txt_output_dir.setText(cfg.default_output_dir)
        idx_f = pr.combo_export_format.findData(cfg.default_format)
        if idx_f >= 0:
            pr.combo_export_format.setCurrentIndex(idx_f)
        pr.chk_ask_folder.setChecked(bool(cfg.ask_folder_on_export))

        for w in widgets_to_block:
            w.blockSignals(False)

        pr.custom_cover_panel.setVisible(cov.template_id == "personalizada")
        self._refresh_custom_blocks_list(select_row=0 if cov.custom_blocks else None)
        self._update_cover_asset_labels()
        self._refresh_color_buttons()
        self._update_cover_preview()
        self._show_draft_html()

    def _update_cover_asset_labels(self):
        pr = self.page_report
        cov = self.report_config.cover
        p1 = resolve_image_path(cov.primary_logo_path)
        if p1:
            pr.lbl_logo_filename.setText(f"✅ {os.path.basename(p1)}")
            pr.lbl_logo_filename.setStyleSheet("color: #3fb950; font-size: 10px;")
        elif cov.primary_logo_path:
            pr.lbl_logo_filename.setText("⚠ No encontrado")
            pr.lbl_logo_filename.setStyleSheet("color: #f85149; font-size: 10px;")
        else:
            pr.lbl_logo_filename.setText("Sin logo")
            pr.lbl_logo_filename.setStyleSheet("color: #8b949e; font-size: 10px; font-style: italic;")

        p2 = resolve_image_path(cov.secondary_logo_path)
        if p2:
            pr.lbl_logo2_filename.setText(f"✅ {os.path.basename(p2)}")
            pr.lbl_logo2_filename.setStyleSheet("color: #3fb950; font-size: 10px;")
        elif cov.secondary_logo_path:
            pr.lbl_logo2_filename.setText("⚠ No encontrado")
            pr.lbl_logo2_filename.setStyleSheet("color: #f85149; font-size: 10px;")
        else:
            pr.lbl_logo2_filename.setText("Sin logo")
            pr.lbl_logo2_filename.setStyleSheet("color: #8b949e; font-size: 10px; font-style: italic;")

        ps = resolve_image_path(cov.structure_image_path)
        if ps:
            pr.lbl_struct_img_status.setText(f"✅ {os.path.basename(ps)}")
            pr.lbl_struct_img_status.setStyleSheet("color: #3fb950; font-size: 10px;")
        else:
            pr.lbl_struct_img_status.setText("⚠ Vista esquemática placeholder (capture ETABS o cargue imagen)")
            pr.lbl_struct_img_status.setStyleSheet("color: #d29922; font-size: 10px;")

    def _refresh_color_buttons(self):
        cov = self.report_config.cover
        self.page_report.btn_accent_color.setStyleSheet(
            f"QPushButton#btn_secondary {{ background-color: {cov.accent_color}; color: #ffffff; "
            f"border: 1px solid #e6edf3; border-radius: 6px; padding: 4px 10px; font-weight: bold; font-size: 10px; }}"
        )
        self.page_report.btn_sidebar_color.setStyleSheet(
            f"QPushButton#btn_secondary {{ background-color: {cov.sidebar_color}; color: #ffffff; "
            f"border: 1px solid #e6edf3; border-radius: 6px; padding: 4px 10px; font-weight: bold; font-size: 10px; }}"
        )

    def _on_cover_config_changed(self):
        pr = self.page_report
        cov = self.report_config.cover
        tid = pr.combo_template.currentData() or "clasica_borde"
        cov.template_id = tid
        cov.title = pr.txt_cover_title.text()
        cov.subtitle = pr.txt_cover_subtitle.text()
        cov.institution_header = pr.txt_institution_header.text()
        cov.company_name = pr.txt_company_name.text()
        cov.location_text = pr.txt_cover_location.text()
        cov.date_text = pr.txt_cover_date.text()
        cov.author_name = pr.txt_cover_author.text()
        cov.reviewer_name = pr.txt_cover_reviewer.text()
        cov.show_primary_logo = pr.chk_primary_logo.isChecked()
        cov.show_secondary_logo = pr.chk_secondary_logo.isChecked()
        cov.show_divider_line = pr.chk_divider_line.isChecked()
        cov.show_sidebar_bar = pr.chk_sidebar_bar.isChecked()
        cov.primary_logo_align = pr.combo_logo1_align.currentData() or "left"
        cov.secondary_logo_align = pr.combo_logo2_align.currentData() or "right"
        cov.primary_logo_scale = float(pr.spin_logo1_scale.value())
        cov.secondary_logo_scale = float(pr.spin_logo2_scale.value())
        cov.sidebar_width_pt = int(pr.spin_sidebar_width.value())
        cov.structure_scale = float(pr.spin_struct_scale.value())
        cov.structure_align = pr.combo_struct_align.currentData() or "center"
        self.company_profile.company_name = cov.company_name

        # En plantilla institucional activar visualmente doble logo y barra
        if tid == "institucional_barra":
            pr.chk_secondary_logo.blockSignals(True)
            pr.chk_sidebar_bar.blockSignals(True)
            pr.chk_secondary_logo.setChecked(True)
            pr.chk_sidebar_bar.setChecked(True)
            pr.chk_secondary_logo.blockSignals(False)
            pr.chk_sidebar_bar.blockSignals(False)
            cov.show_secondary_logo = True
            cov.show_sidebar_bar = True

        pr.custom_cover_panel.setVisible(tid == "personalizada")
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._mark_draft_dirty()
        self._update_cover_preview()

    # ── Gestión dinámica de bloques de portada personalizada ──────────
    @staticmethod
    def _format_block_label(blk: CoverTextBlock) -> str:
        z_lbl = "ARRIBA" if blk.zone == "top" else "ABAJO"
        a_map = {"left": "IZQ", "center": "CENTRO", "right": "DER"}
        a_lbl = a_map.get(blk.align, "CENTRO")
        if blk.kind == "image":
            nombre = os.path.basename(blk.image_path) or "(sin archivo)"
            return f"[{z_lbl} • {a_lbl} • {blk.image_height_cm:.1f} cm] 🖼 {nombre}"
        flags = ("B" if blk.bold else "") + ("I" if blk.italic else "") + ("U" if blk.uppercase else "")
        flag_str = f" {flags}" if flags else ""
        preview = (blk.text or "(vacío)").replace("\n", " ").strip()
        if len(preview) > 28:
            preview = preview[:27] + "…"
        icon = "◆ " if blk.icon else ""
        return f"[{z_lbl} • {a_lbl} • {blk.font_size}pt{flag_str}] {icon}{preview}"

    def _refresh_custom_blocks_list(self, select_row=None):
        pr = self.page_report
        blocks = self.report_config.cover.custom_blocks
        lw = pr.list_cover_blocks
        lw.blockSignals(True)
        lw.clear()
        for i, blk in enumerate(blocks):
            lw.addItem(self._format_block_label(blk))
            lw.item(i).setData(Qt.ItemDataRole.UserRole, i)
        lw.blockSignals(False)

        if blocks:
            if select_row is None:
                row = 0
            else:
                row = max(0, min(len(blocks) - 1, int(select_row)))
            lw.setCurrentRow(row)
        else:
            self._on_custom_block_selected(-1)

    def _on_custom_block_selected(self, row: int):
        pr = self.page_report
        blocks = self.report_config.cover.custom_blocks
        has_sel = 0 <= row < len(blocks)

        editor_widgets = (
            pr.txt_block_text, pr.combo_block_zone, pr.combo_block_align,
            pr.spin_block_size, pr.combo_block_color,
            pr.chk_block_bold, pr.chk_block_italic, pr.chk_block_upper,
            pr.spin_block_space, pr.spin_block_image_h, pr.btn_block_image,
            pr.combo_block_style, pr.combo_block_icon,
        )
        is_image = has_sel and blocks[row].kind == "image"
        pr.block_image_row.setVisible(is_image)
        for w in (pr.txt_block_text, pr.block_style_row, pr.spin_block_size, pr.combo_block_color,
                  pr.chk_block_bold, pr.chk_block_italic, pr.chk_block_upper):
            w.setVisible(not is_image)
        for w in editor_widgets:
            w.blockSignals(True)
            w.setEnabled(has_sel)

        pr.btn_block_remove.setEnabled(has_sel)
        pr.btn_block_up.setEnabled(has_sel and row > 0)
        pr.btn_block_down.setEnabled(has_sel and row < len(blocks) - 1)

        if has_sel:
            blk = blocks[row]
            pr.txt_block_text.setText(blk.text)
            iz = pr.combo_block_zone.findData(blk.zone)
            if iz >= 0:
                pr.combo_block_zone.setCurrentIndex(iz)
            ia = pr.combo_block_align.findData(blk.align)
            if ia >= 0:
                pr.combo_block_align.setCurrentIndex(ia)
            pr.spin_block_size.setValue(int(blk.font_size))
            ic = pr.combo_block_color.findData(blk.color)
            if ic >= 0:
                pr.combo_block_color.setCurrentIndex(ic)
            pr.chk_block_bold.setChecked(bool(blk.bold))
            pr.chk_block_italic.setChecked(bool(blk.italic))
            pr.chk_block_upper.setChecked(bool(blk.uppercase))
            pr.spin_block_space.setValue(int(blk.space_after))
            pr.spin_block_image_h.setValue(float(blk.image_height_cm))
            pr.combo_block_style.setCurrentIndex(0)
            self._show_block_icon(blk.icon)
        else:
            pr.txt_block_text.clear()

        for w in editor_widgets:
            w.blockSignals(False)

    def _on_custom_block_edited(self):
        pr = self.page_report
        row = pr.list_cover_blocks.currentRow()
        blocks = self.report_config.cover.custom_blocks
        if not (0 <= row < len(blocks)):
            return
        blk = blocks[row]
        blk.text = pr.txt_block_text.text()
        blk.zone = pr.combo_block_zone.currentData() or "top"
        blk.align = pr.combo_block_align.currentData() or "center"
        blk.font_size = int(pr.spin_block_size.value())
        blk.color = pr.combo_block_color.currentData() or "dark"
        blk.bold = pr.chk_block_bold.isChecked()
        blk.italic = pr.chk_block_italic.isChecked()
        blk.uppercase = pr.chk_block_upper.isChecked()
        blk.space_after = int(pr.spin_block_space.value())
        blk.image_height_cm = float(pr.spin_block_image_h.value())
        blk.normalized()

        item = pr.list_cover_blocks.item(row)
        if item is not None:
            item.setText(self._format_block_label(blk))
        self._commit_cover_change()

    def _commit_cover_change(self):
        """Guarda la configuración, invalida el borrador y refresca la portada en vivo."""
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._mark_draft_dirty()
        self._update_cover_preview()

    def _selected_block(self):
        row = self.page_report.list_cover_blocks.currentRow()
        blocks = self.report_config.cover.custom_blocks
        return (row, blocks[row]) if 0 <= row < len(blocks) else (row, None)

    def _show_block_icon(self, icon):
        """Refleja el ícono en el selector; los archivos propios se muestran por su nombre."""
        combo = self.page_report.combo_block_icon
        while combo.count() > len(ICON_LABELS) + 2:
            combo.removeItem(combo.count() - 1)
        if icon and icon not in ICON_LABELS:
            combo.addItem(os.path.basename(icon), icon)
        combo.setCurrentIndex(max(0, combo.findData(icon or "")))

    def _on_block_icon_chosen(self, _index):
        row, blk = self._selected_block()
        if blk is None:
            return
        choice = self.page_report.combo_block_icon.currentData()
        if choice == "__file__":
            file_path, _ = QFileDialog.getOpenFileName(
                self, "Seleccionar ícono", "", "Íconos (*.svg *.png);;Todos (*)"
            )
            choice = self._import_asset(file_path) if file_path else blk.icon
        blk.icon = choice or ""
        self._refresh_custom_blocks_list(select_row=row)
        self._commit_cover_change()

    def _apply_block_style(self, _index):
        row, blk = self._selected_block()
        style = BLOCK_STYLES.get(self.page_report.combo_block_style.currentData())
        if blk is None or style is None:
            return
        for name, value in style.items():
            if name != "label":
                setattr(blk, name, value)
        blk.normalized()
        self._refresh_custom_blocks_list(select_row=row)
        self._commit_cover_change()

    def _on_blocks_dragged(self, *_):
        """Aplica al modelo el orden que dejó el usuario al arrastrar en la lista."""
        lw = self.page_report.list_cover_blocks
        blocks = self.report_config.cover.custom_blocks
        order = [lw.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lw.count())]
        if sorted(order) != list(range(len(blocks))):
            return
        blocks[:] = [blocks[i] for i in order]
        for i in range(lw.count()):
            lw.item(i).setData(Qt.ItemDataRole.UserRole, i)
        self._on_custom_block_selected(lw.currentRow())
        self._commit_cover_change()

    def _pick_block_image(self):
        row, blk = self._selected_block()
        if blk is None:
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar sello, membrete o imagen", "",
            "Imágenes (*.png *.jpg *.jpeg *.bmp *.webp);;Todos (*)"
        )
        if file_path:
            blk.image_path = self._import_asset(file_path)
            self._refresh_custom_blocks_list(select_row=row)
            self._commit_cover_change()

    def _add_image_block(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar sello, membrete o imagen", "",
            "Imágenes (*.png *.jpg *.jpeg *.bmp *.webp);;Todos (*)"
        )
        if not file_path:
            return
        blocks = self.report_config.cover.custom_blocks
        blocks.append(CoverTextBlock(kind="image", image_path=self._import_asset(file_path), zone="bottom"))
        self._refresh_custom_blocks_list(select_row=len(blocks) - 1)
        self._commit_cover_change()

    def _add_metadata_blocks(self):
        blocks = self.report_config.cover.custom_blocks
        first = len(blocks)
        blocks.extend(metadata_blocks())
        self._refresh_custom_blocks_list(select_row=first)
        self._commit_cover_change()

    def _import_asset(self, file_path):
        """
        Copia logos, sellos e íconos junto a la configuración, para que la portada no
        dependa de que el archivo original siga en Descargas u otra carpeta.
        """
        src = os.path.normpath(file_path)
        folder = os.path.join(os.path.dirname(os.path.abspath(REPORT_CONFIG_PATH)), "data", "branding")
        dst = os.path.join(folder, os.path.basename(src))
        try:
            if os.path.normcase(os.path.dirname(os.path.abspath(src))) == os.path.normcase(folder):
                return src
            base, ext = os.path.splitext(dst)
            n = 2
            while os.path.exists(dst) and not filecmp.cmp(src, dst, shallow=False):
                dst = f"{base}_{n}{ext}"
                n += 1
            if not os.path.exists(dst):
                with atomic_target(dst) as tmp:
                    shutil.copyfile(src, tmp)
            return dst
        except OSError as e:
            self._log(f"No se pudo copiar '{src}' a {folder}: {e}. Se usa la ruta original.")
            return src

    def _toggle_preview_theme(self):
        cfg = self.report_config
        cfg.preview_theme = "dark" if cfg.preview_theme == "light" else "light"
        ReportConfigManager.save(cfg, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._show_draft_html()

    def _show_draft_html(self):
        """Muestra el borrador (o el aviso inicial) con el tema elegido."""
        pr = self.page_report
        theme = self.report_config.preview_theme
        if not self._draft_html:
            self._draft_html = pr.INITIAL_PREVIEW_HTML
        pr.btn_theme.setText("🌙" if theme == "light" else "☀")
        pr.doc_preview_browser.setStyleSheet(apply_preview_theme(
            "QTextBrowser { background-color: #0d1117; border: none; }", theme
        ))
        pr.doc_preview_browser.setHtml(apply_preview_theme(self._draft_html, theme))

    # ── Vista fiel: páginas reales convertidas por Word ───────────────
    def _start_faithful_preview(self):
        if self._pdf_worker is not None:
            return
        if self._draft_dirty or not self._draft_docx_path:
            if not self.generate_report_draft():
                return
        pr = self.page_report
        pr.btn_faithful.setEnabled(False)
        pr.lbl_faithful.setText("Convirtiendo con Microsoft Word…")
        pdf = os.path.join(self._draft_dir, "draft_report.pdf")
        worker = PdfPreviewWorker(self._draft_docx_path, pdf, parent=self)
        worker.done.connect(self._on_faithful_ready)
        worker.failed.connect(self._on_faithful_failed)
        worker.finished.connect(self._on_faithful_finished)
        self._pdf_worker = worker
        worker.start()

    def _on_faithful_ready(self, pdf_path, pages):
        pr = self.page_report
        pr.set_faithful_pages(pages)
        if self._draft_dirty:
            pr.lbl_faithful.setText("El reporte cambió durante la conversión: actualice la vista.")
            return
        self._draft_pdf_path = pdf_path
        pr.lbl_faithful.setText(f"{len(pages)} páginas. El PDF exportado será idéntico a esta vista.")

    def _on_faithful_failed(self, msg):
        self.page_report.lbl_faithful.setText(f"⚠ {msg}")
        self._log(f"Vista fiel: {msg}")

    def _on_faithful_finished(self):
        self.page_report.btn_faithful.setEnabled(True)
        self._pdf_worker = None

    def _wait_pdf_worker(self):
        if self._pdf_worker is not None:
            self._pdf_worker.wait(60000)
            self._pdf_worker = None

    def _add_custom_block(self):
        blocks = self.report_config.cover.custom_blocks
        new_blk = CoverTextBlock(
            text="Nueva línea editable",
            zone="bottom",
            align="center",
            font_size=11,
            color="dark",
            space_after=4,
        )
        blocks.append(new_blk)
        self._refresh_custom_blocks_list(select_row=len(blocks) - 1)
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._mark_draft_dirty()
        self._update_cover_preview()

    def _remove_custom_block(self):
        pr = self.page_report
        row = pr.list_cover_blocks.currentRow()
        blocks = self.report_config.cover.custom_blocks
        if not (0 <= row < len(blocks)):
            return
        blocks.pop(row)
        next_row = min(row, len(blocks) - 1) if blocks else None
        self._refresh_custom_blocks_list(select_row=next_row)
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._mark_draft_dirty()
        self._update_cover_preview()

    def _move_custom_block(self, delta: int):
        pr = self.page_report
        row = pr.list_cover_blocks.currentRow()
        blocks = self.report_config.cover.custom_blocks
        target = row + delta
        if not (0 <= row < len(blocks) and 0 <= target < len(blocks)):
            return
        blocks[row], blocks[target] = blocks[target], blocks[row]
        self._refresh_custom_blocks_list(select_row=target)
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._mark_draft_dirty()
        self._update_cover_preview()

    def _seed_custom_blocks(self, template_id: str):
        cov = self.report_config.cover
        cov.custom_blocks = preset_blocks_from_template(template_id)
        cov.show_primary_logo = True
        cov.show_secondary_logo = (template_id == "institucional_barra")
        cov.show_divider_line = (template_id == "clasica_borde")
        cov.show_sidebar_bar = (template_id == "institucional_barra")
        self._load_report_config_into_ui()
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._mark_draft_dirty()
        self._update_cover_preview()
        self._log(f"Bloques de portada inicializados desde plantilla base '{template_id}'.")

    def _on_export_prefs_changed(self):
        pr = self.page_report
        self.report_config.default_format = pr.combo_export_format.currentData() or "docx"
        self.report_config.ask_folder_on_export = pr.chk_ask_folder.isChecked()
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)

    def _mark_draft_dirty(self):
        self._draft_dirty = True
        self._draft_pdf_path = None
        if hasattr(self, "page_report"):
            self.page_report.set_draft_status("pending", "Borrador pendiente")

    def _update_cover_preview(self):
        try:
            cover = self.report_config.cover
            # Se dibuja al doble de resolución y se muestra a la mitad para que sea nítida
            pil_img = render_cover_preview_image(cover, self.metadata, width_px=1040, height_px=1470)
            data = pil_img.convert("RGBA").tobytes("raw", "RGBA")
            qimg = QImage(data, pil_img.width, pil_img.height, QImage.Format.Format_RGBA8888).copy()
            pixmap = QPixmap.fromImage(qimg)
            pixmap.setDevicePixelRatio(2.0)
            self.page_report.lbl_cover_preview.setPixmap(pixmap)
            if cover.template_id == "personalizada":
                layout = compute_cover_layout(
                    cover, lambda txt: resolve_block_text(txt, cover, self.metadata),
                    resolve_image_path(cover.structure_image_path) or _placeholder_path(),
                )
                self.page_report.set_cover_fit(layout.warnings)
        except Exception as e:
            self._log(f"Error renderizando vista previa de portada: {e}")

    def _pick_accent_color(self):
        color = QColorDialog.getColor(QColor(self.report_config.cover.accent_color), self, "Color de Acento")
        if color.isValid():
            self.report_config.cover.accent_color = color.name()
            self._refresh_color_buttons()
            ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
            self._mark_draft_dirty()
            self._update_cover_preview()

    def _pick_sidebar_color(self):
        color = QColorDialog.getColor(QColor(self.report_config.cover.sidebar_color), self, "Color de Barra Lateral")
        if color.isValid():
            self.report_config.cover.sidebar_color = color.name()
            self._refresh_color_buttons()
            ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
            self._mark_draft_dirty()
            self._update_cover_preview()

    def _select_logo(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar Logo Principal", "",
            "Imágenes (*.png *.jpg *.jpeg *.bmp *.webp);;Todos (*)"
        )
        if file_path:
            self.report_config.cover.primary_logo_path = self._import_asset(file_path)
            self.company_profile.logo_path = self.report_config.cover.primary_logo_path
            ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
            self._update_cover_asset_labels()
            self._mark_draft_dirty()
            self._update_cover_preview()
            self._log(f"Logo principal seleccionado: {os.path.basename(file_path)}")

    def _clear_logo(self):
        self.report_config.cover.primary_logo_path = ""
        self.company_profile.logo_path = ""
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._update_cover_asset_labels()
        self._mark_draft_dirty()
        self._update_cover_preview()

    def _select_secondary_logo(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar Logo Secundario", "",
            "Imágenes (*.png *.jpg *.jpeg *.bmp *.webp);;Todos (*)"
        )
        if file_path:
            self.report_config.cover.secondary_logo_path = self._import_asset(file_path)
            ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
            self._update_cover_asset_labels()
            self._mark_draft_dirty()
            self._update_cover_preview()
            self._log(f"Logo secundario seleccionado: {os.path.basename(file_path)}")

    def _clear_secondary_logo(self):
        self.report_config.cover.secondary_logo_path = ""
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._update_cover_asset_labels()
        self._mark_draft_dirty()
        self._update_cover_preview()

    def _capture_etabs_cover(self):
        out = os.path.join(IMAGES_DIR, "cover_etabs_3d.png")
        own_hwnd = None
        try:
            own_hwnd = int(self.winId())
        except Exception:
            own_hwnd = None
        model_name = ""
        if self.connector is not None and self.connector.is_alive():
            model_name = os.path.splitext(os.path.basename(self.connector.get_model_key()))[0]
        ok, msg = capture_etabs_viewport(out, exclude_hwnd=own_hwnd, model_name=model_name)
        if ok:
            self.report_config.cover.structure_image_path = out
            ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
            self._update_cover_asset_labels()
            self._mark_draft_dirty()
            self._update_cover_preview()
            self._log(f"Captura 3D de ETABS guardada: {out}")
        else:
            QMessageBox.warning(self, "Captura ETABS", msg)
            self._log(f"Captura ETABS fallida: {msg}")

    def _select_structure_image(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar Captura de Estructura 3D Extruida", "",
            "Imágenes (*.png *.jpg *.jpeg *.bmp *.webp);;Todos (*)"
        )
        if file_path:
            self.report_config.cover.structure_image_path = os.path.normpath(file_path)
            ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
            self._update_cover_asset_labels()
            self._mark_draft_dirty()
            self._update_cover_preview()
            self._log(f"Imagen 3D de portada cargada: {os.path.basename(file_path)}")

    def _render_auto_3d_cover(self):
        geom = getattr(self, "_last_geometry_extractor", None)
        if geom is None and self.sap_model is not None:
            from analysis.geometry_extractor import GeometryExtractor
            geom = GeometryExtractor(self.sap_model)
            self._last_geometry_extractor = geom  # convierte a metros según las unidades activas
        if geom is None:
            QMessageBox.information(
                self, "Sin geometría",
                "Conecte a ETABS o ejecute VERIFICAR TODO para generar la vista 3D automática."
            )
            return
        out = os.path.join(IMAGES_DIR, "cover_model_3d.png")
        res = render_3d_structure_from_geometry(geom, out)
        if res:
            self.report_config.cover.structure_image_path = res
            ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
            self._update_cover_asset_labels()
            self._mark_draft_dirty()
            self._update_cover_preview()
            self._log(f"Vista 3D automática generada: {res}")
        else:
            QMessageBox.warning(self, "Auto 3D", "No se pudo extraer geometría 3D del modelo.")

    def _clear_structure_image(self):
        self.report_config.cover.structure_image_path = ""
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._update_cover_asset_labels()
        self._mark_draft_dirty()
        self._update_cover_preview()

    def _browse_default_output_dir(self):
        current = self.report_config.default_output_dir or os.getcwd()
        chosen = QFileDialog.getExistingDirectory(
            self, "Seleccionar Carpeta por Defecto para Reportes", current
        )
        if not chosen:
            return
        ok, norm_or_err = ReportConfigManager.validate_output_dir(chosen)
        if not ok:
            QMessageBox.warning(self, "Carpeta inválida", norm_or_err)
            return
        self.report_config.default_output_dir = norm_or_err
        self.page_report.txt_output_dir.setText(norm_or_err)
        ReportConfigManager.save(self.report_config, REPORT_CONFIG_PATH, COMPANY_PROFILE_PATH)
        self._log(f"Carpeta de salida actualizada: {norm_or_err}")

    def _cleanup_draft_dir(self):
        self._wait_pdf_worker()
        if self._draft_dir and os.path.isdir(self._draft_dir):
            try:
                shutil.rmtree(self._draft_dir, ignore_errors=True)
            except Exception:
                pass
        self._draft_dir = None
        self._draft_docx_path = None

    def _save_company_profile(self):
        self.company_profile.company_name = self.page_report.txt_company_name.text()
        self.company_profile.save_to_file(COMPANY_PROFILE_PATH)

    def _get_sections_selection(self) -> ReportSectionsSelection:
        pr = self.page_report
        return ReportSectionsSelection(
            spectrum=pr.chk_spectrum.isChecked(),
            modal=pr.chk_modal.isChecked(),
            drifts=pr.chk_drifts.isChecked(),
            irregularities=pr.chk_irreg.isChecked(),
            system=pr.chk_system.isChecked(),
            elements=pr.chk_elements.isChecked(),
        )

    def _project_warnings(self) -> list:
        """Incongruencias entre lo declarado, lo detectado en ETABS y la E.030."""
        m = self.metadata
        avisos = [self._db_warning(), *self._audit_warnings]
        for sistema in dict.fromkeys((m.system_x, m.system_y)):
            avisos.append(verificar_sistema_permitido(m.occupancy_category, m.z_factor, sistema))

        ia_det, ip_det, nombres = factores_detectados(self._last_irreg_results)
        if ia_det < m.ia_x or ip_det < m.ip_x:
            avisos.append(
                f"ETABS detecta irregularidad ({', '.join(nombres)}) con Ia = {min(ia_det, m.ia_x):.2f} e "
                f"Ip = {min(ip_det, m.ip_x):.2f}, pero el R declarado usa Ia = {m.ia_x:.2f} e Ip = {m.ip_x:.2f}. "
                "Márquela en Irregularidades y repita el análisis."
            )
        extremas = any("extrem" in n.lower() for n in nombres) or any(
            any(st.values()) for datos in (m.checked_ia, m.checked_ip)
            for nombre, st in datos.items() if "extrem" in nombre.lower()
        )
        elevs = {}
        geom = getattr(self, "_last_geometry_extractor", None)
        if geom is not None:
            elevs = geom.extract_stories() or {}
        avisos.append(verificar_restriccion_irregularidad(
            m.occupancy_category, m.z_factor,
            min(ia_det, ip_det, m.ia_x, m.ip_x) < 1.0, extremas,
            n_pisos=len(elevs) or None, altura_m=max(elevs.values()) if elevs else None,
        ))
        if self._verified_with is not None and self._verified_with != self._verification_config():
            avisos.append(
                "El sistema, las irregularidades o el material cambiaron después de verificar en ETABS. "
                "Vuelva a ejecutar VERIFICAR TODO para que derivas y límites sean coherentes."
            )
        return [a for a in dict.fromkeys(avisos) if a]

    def generate_report_draft(self) -> bool:
        """Paso 1 del flujo: genera borrador en carpeta temporal, vista previa HTML y trazabilidad."""
        self._log("Generando borrador del reporte...")
        self._sync_metadata_from_ui()
        sections = self._get_sections_selection()

        if not any((sections.spectrum, sections.modal, sections.drifts, sections.irregularities, sections.system, sections.elements)):
            QMessageBox.warning(self, "Sin secciones", "Seleccione al menos una sección para incluir.")
            return False

        # El espectro del reporte se regenera siempre con los parámetros actuales
        spec_path = get_image_path("Espectro_E030.png")
        if sections.spectrum and not self._update_graph():
            _, err = self._get_site_params_checked()
            QMessageBox.warning(
                self, "Parámetros incompletos",
                f"No se puede generar el espectro:\n{err or 'revise los parámetros sísmicos'}\n\n"
                "Complete los datos en Ubicación o desmarque 'Espectro E.030'."
            )
            return False

        try:
            self._cleanup_draft_dir()
            self._draft_dir = tempfile.mkdtemp(prefix="etabs_report_draft_")

            material = self.page_etabs.combo_material.currentText()
            drift_limit = DRIFT_LIMITS.get(material, 0.007)
            self.metadata.drift_limit = drift_limit

            # Resolver imagen 3D extruida (usuario/ETABS -> auto-3D -> placeholder)
            geom_ext = getattr(self, "_last_geometry_extractor", None)
            cov_copy = copy.deepcopy(self.report_config.cover).normalized()
            resolved_struct = resolve_image_path(cov_copy.structure_image_path)
            if resolved_struct:
                struct_kind = "etabs" if "cover_etabs_3d" in os.path.basename(resolved_struct) else "user"
            elif geom_ext is not None:
                auto_path = os.path.join(self._draft_dir, "cover_auto_3d.png")
                res_3d = render_3d_structure_from_geometry(geom_ext, auto_path)
                if res_3d:
                    resolved_struct = res_3d
                    struct_kind = "auto3d"
                else:
                    resolved_struct = render_structure_placeholder(
                        os.path.join(self._draft_dir, "cover_placeholder.png"),
                        self.metadata.project_name,
                    )
                    struct_kind = "placeholder"
            else:
                resolved_struct = render_structure_placeholder(
                    os.path.join(self._draft_dir, "cover_placeholder.png"),
                    self.metadata.project_name,
                )
                struct_kind = "placeholder"
            cov_copy.structure_image_path = resolved_struct

            # Exportar gráficos de las secciones activas
            graph_images = export_context_graphs(
                self._last_irreg_results if sections.irregularities else {},
                self._last_drift_results if sections.drifts else {},
                material, drift_limit,
                geometry_extractor=geom_ext if sections.irregularities else None,
                system_results=self._last_system_results if sections.system else None,
            )
            modal_img = None
            if sections.modal and self._last_modal_results:
                modal_img = export_modal_graphs(self._last_modal_results)

            conclusiones = generar_textos_conclusiones(
                self._last_drift_results if sections.drifts else {},
                self._last_irreg_results if sections.irregularities else {},
                drift_limit,
                modal_results=self._last_modal_results if sections.modal else None,
                system_results=self._last_system_results if sections.system else None,
                sections=sections,
            )

            # Extraer elementos estructurales en caliente si aún no se extrajeron y ETABS está conectado
            aviso_elementos = ""
            if sections.elements and self._last_elements_results is None and self.sap_model is not None:
                prev_u = None
                try:
                    prev_u = self.connector.set_units_ton_m() if self.connector else None
                    if geom_ext is None:
                        from analysis.geometry_extractor import GeometryExtractor
                        geom_ext = GeometryExtractor(self.sap_model)
                        self._last_geometry_extractor = geom_ext
                    self._last_elements_results = StructuralElementsExtractor(
                        self.sap_model, geometry_extractor=geom_ext
                    ).extract_all()
                except Exception as e:
                    self._log(f"Aviso extrayendo elementos para borrador: {e}")
                    aviso_elementos = f"No se incluyeron los elementos estructurales: {e}"
                finally:
                    if self.connector:
                        self.connector.restore_units(prev_u)

            # Renderizar cortes gráficos 2D (sin aceros) por categoría si aplica
            section_cut_images = {}
            if sections.elements and self._last_elements_results is not None:
                try:
                    cuts_dir = os.path.join(self._draft_dir, "section_cuts")
                    section_cut_images = SectionCutRenderer().render_all_cuts(
                        self._last_elements_results, cuts_dir
                    )
                except Exception as e:
                    self._log(f"Aviso renderizando cortes de secciones: {e}")

            # Construir .docx borrador real para validar integridad completa
            cfg_for_draft = ExportConfig(
                default_output_dir=self.report_config.default_output_dir,
                default_format=self.report_config.default_format,
                ask_folder_on_export=self.report_config.ask_folder_on_export,
                cover=cov_copy,
            )
            builder = ReportBuilder(self.metadata, cover_config=cov_copy, export_config=cfg_for_draft)
            builder.add_introduction_section()
            if sections.elements and self._last_elements_results is not None:
                builder.add_structural_elements_section(
                    self._last_elements_results,
                    section_cut_images=section_cut_images,
                )
            if sections.spectrum and os.path.exists(spec_path):
                builder.add_spectrum_section(spec_path)
            if sections.modal and self._last_modal_results:
                builder.add_modal_section(self._last_modal_results, graph_image=modal_img)
            if sections.drifts and self._last_drift_results:
                builder.add_drifts_section(self._last_drift_results, graph_images=graph_images)
            if sections.irregularities and self._last_irreg_results:
                builder.add_irregularity_section(
                    self._last_irreg_results, graph_images=graph_images, cases_used=self._last_cases_used
                )
            if sections.system and self._last_system_results:
                builder.add_system_classification_section(
                    self._last_system_results, graph_images=graph_images, cases_used=self._last_cases_used
                )
            builder.add_conclusions_section(conclusiones)

            builder.warnings.extend(self._project_warnings())
            if aviso_elementos:
                builder.warnings.append(aviso_elementos)

            draft_docx = os.path.join(self._draft_dir, "draft_report.docx")
            builder.save_docx(draft_docx)

            # Portada PNG para previsualizador HTML
            cover_png = os.path.join(self._draft_dir, "cover_preview.png")
            pil_cov = render_cover_preview_image(
                cov_copy, self.metadata, width_px=520, height_px=735,
                fallback_placeholder_path=resolved_struct,
            )
            pil_cov.save(cover_png, format="PNG")

            payload = ReportPayload(
                metadata=self.metadata,
                export_config=cfg_for_draft,
                sections=sections,
                spectrum_path=spec_path if sections.spectrum else "",
                elements_results=self._last_elements_results if sections.elements else None,
                section_cut_images=section_cut_images if sections.elements else {},
                modal_results=self._last_modal_results,
                drift_results=self._last_drift_results,
                irreg_results=self._last_irreg_results,
                system_results=self._last_system_results,
                drift_limit=drift_limit,
                material=material,
                cases_used=dict(self._last_cases_used),
                geometry_extractor=geom_ext,
                structure_image_resolved=resolved_struct,
                structure_image_kind=struct_kind,
                warnings=list(builder.warnings),
            )
            trace_rows = build_traceability_matrix(payload, graph_images)
            html_doc = render_document_preview_html(
                payload, graph_images, conclusiones,
                cover_png_path=cover_png, modal_img_path=modal_img,
                warnings=builder.warnings,
            )

            self._draft_docx_path = draft_docx
            self._draft_payload = payload
            self._draft_graph_images = graph_images
            self._draft_warnings = list(builder.warnings)
            self._draft_dirty = False

            self._draft_html = html_doc
            self._show_draft_html()
            self.page_report.set_faithful_pages([])
            self.page_report.lbl_faithful.setText("Pulse Actualizar para ver las páginas de este borrador.")
            self.page_report.populate_traceability(trace_rows)
            self._update_cover_preview()
            self.page_report.preview_tabs.setCurrentIndex(1)  # Vista Previa del Reporte

            if builder.warnings:
                self.page_report.set_draft_status("warn", f"⚠ Borrador con {len(builder.warnings)} aviso(s)")
            else:
                self.page_report.set_draft_status("ready", "✅ Borrador listo para exportar")

            self._log(f"Borrador temporal listo: {draft_docx} ({len(trace_rows)} ítems verificados)")
            return True
        except Exception as e:
            self._log(f"Error generando borrador: {e}")
            traceback.print_exc()
            QMessageBox.critical(self, "Error en borrador", f"No se pudo generar el borrador:\n{e}")
            return False

    @staticmethod
    def _export_targets(target_dir, base, fmt):
        exts = {"docx": (".docx",), "pdf": (".pdf",), "both": (".docx", ".pdf")}.get(fmt, (".docx",))
        return [os.path.join(target_dir, base + ext) for ext in exts]

    def _confirm_export_target(self, target_dir, base, fmt):
        """Muestra carpeta y archivos destino. Devuelve 'ok', 'change' o 'cancel'."""
        targets = self._export_targets(target_dir, base, fmt)
        existing = [os.path.basename(t) for t in targets if os.path.exists(t)]
        text = f"Carpeta:\n{target_dir}\n\nArchivo(s):\n• " + "\n• ".join(map(os.path.basename, targets))
        if existing:
            text += "\n\n⚠ Se reemplazará: " + ", ".join(existing)
        box = QMessageBox(self)
        box.setWindowTitle("Confirmar exportación")
        box.setIcon(QMessageBox.Icon.Warning if existing else QMessageBox.Icon.Question)
        box.setText(text)
        btn_ok = box.addButton("Reemplazar" if existing else "Exportar", QMessageBox.ButtonRole.AcceptRole)
        btn_change = box.addButton("Cambiar destino…", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        return "ok" if clicked is btn_ok else "change" if clicked is btn_change else "cancel"

    def _ask_export_target(self, target_dir, base, fmt):
        """Diálogo Guardar como. Devuelve (carpeta, nombre) o None si se cancela."""
        ext_filter = {
            "docx": "Word (*.docx)",
            "pdf": "PDF (*.pdf)",
            "both": "Reporte Word + PDF (*.docx)",
        }.get(fmt, "Word (*.docx)")
        suggested = self._export_targets(target_dir, base, fmt)[0]
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Guardar Reporte", suggested, ext_filter,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not chosen:
            return None
        name = os.path.basename(chosen)
        stem, ext = os.path.splitext(name)
        if ext.lower() not in (".docx", ".pdf"):
            stem = name
        return os.path.dirname(chosen), ReportConfigManager.sanitize_filename(stem)

    def export_report_final(self):
        """Paso 2 del flujo: exporta el borrador validado en el formato y carpeta elegidos."""
        if self._draft_dirty or not self._draft_docx_path or not os.path.isfile(self._draft_docx_path):
            if not self.generate_report_draft():
                return

        fmt = self.page_report.combo_export_format.currentData() or self.report_config.default_format or "docx"
        code = self.metadata.code_project or "PROY-000"
        project = self.metadata.project_name or "Proyecto"
        base = ReportConfigManager.sanitize_filename(f"{code}_MC_{project}")
        target_dir = self.report_config.default_output_dir

        ask = self.page_report.chk_ask_folder.isChecked()
        while True:
            if ask:
                chosen = self._ask_export_target(target_dir, base, fmt)
                if chosen is None:
                    return
                target_dir, base = chosen
            answer = self._confirm_export_target(target_dir, base, fmt)
            if answer == "ok":
                break
            if answer == "cancel":
                return
            ask = True

        self._wait_pdf_worker()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = ReportBuilder.export_from_draft_docx(
                self._draft_docx_path, target_dir, base, fmt=fmt, draft_pdf_path=self._draft_pdf_path
            )
        finally:
            QApplication.restoreOverrideCursor()

        saved = []
        if res.get("docx"):
            saved.append(f"Word: {res['docx']}")
        if res.get("pdf"):
            saved.append(f"PDF: {res['pdf']}")
        summary = "\n".join(saved)
        if res["errors"]:
            msg = "\n\n".join(res["errors"])
            self._log(f"Error exportando reporte: {msg}")
            if saved:
                msg = f"Se guardó solo una parte:\n{summary}\n\nNo se pudo completar el resto:\n{msg}"
            QMessageBox.critical(self, "Error de exportación", msg)
            return
        if self._draft_warnings:
            summary += "\n\nAdvertencias:\n- " + "\n- ".join(self._draft_warnings)

        self._log(f"Reporte exportado ({fmt}): {summary}")
        QMessageBox.information(self, "Exportación Exitosa", summary)

    def generate_report(self):
        """Compatibilidad: ejecuta borrador + exportación."""
        if self.generate_report_draft():
            self.export_report_final()

    def _sync_metadata_from_ui(self):
        """Sincroniza self.metadata con los valores actuales de la interfaz."""
        try:
            # Info del Proyecto
            self.metadata.project_name = self.page_loc.txt_project.text() or self.metadata.project_name
            self.metadata.client_name = self.page_loc.txt_client.text() or self.metadata.client_name
            self.metadata.engineer_name = self.page_loc.txt_engineer.text() or self.metadata.engineer_name
            self.metadata.code_project = self.page_loc.txt_code.text() or self.metadata.code_project
            
            # Ubicación
            dep = self.page_loc.combo_dep.currentText()
            prov = self.page_loc.combo_prov.currentText()
            dist = self.page_loc.combo_dist.currentText()
            if dep: self.metadata.department = dep
            if prov: self.metadata.province = prov
            if dist: self.metadata.district = dist
            
            # Parámetros Sísmicos (parseo seguro para modo EMS)
            z_txt = self.page_loc.txt_zona.text().strip()
            s_txt = self.page_loc.txt_s.text().strip()
            tp_txt = self.page_loc.txt_tp.text().strip()
            tl_txt = self.page_loc.txt_tl.text().strip()
            u_txt = self.page_loc.txt_u.text().strip()
            
            if z_txt:
                try: self.metadata.z_factor = float(z_txt)
                except ValueError: pass
            if s_txt:
                try: self.metadata.s_factor = float(s_txt)
                except ValueError: pass
            if tp_txt:
                try: self.metadata.tp = float(tp_txt)
                except ValueError: pass
            if tl_txt:
                try: self.metadata.tl = float(tl_txt)
                except ValueError: pass
            if u_txt:
                try: self.metadata.u_factor = float(u_txt)
                except ValueError: pass

            if self._is_ems_mode:
                try: self.metadata.s_manual = float(s_txt) if s_txt else None
                except ValueError: self.metadata.s_manual = None
                try: self.metadata.tp_manual = float(tp_txt) if tp_txt else None
                except ValueError: self.metadata.tp_manual = None
                try: self.metadata.tl_manual = float(tl_txt) if tl_txt else None
                except ValueError: self.metadata.tl_manual = None
            else:
                self.metadata.s_manual = None
                self.metadata.tp_manual = None
                self.metadata.tl_manual = None
            
            # Etiqueta de zona normalizada (Z1..Z4)
            self.metadata.seismic_zone = zona_label_from_z(self.metadata.z_factor)
            self.metadata.occupancy_category = self.page_loc.combo_categoria.currentText()
            self.metadata.soil_profile = self.page_loc.combo_perfil.currentText()
            
            # Sistema Estructural y R
            sys_x = self.page_struc.combo_sistema_x.currentText()
            sys_y = self.page_struc.combo_sistema_y.currentText()
            self.metadata.system_x = sys_x
            self.metadata.system_y = sys_y
            
            self.metadata.r0_x = TABLA_R0.get(sys_x, 8.0)
            self.metadata.r0_y = TABLA_R0.get(sys_y, 8.0)
            
            ia_x, ia_y, ip_x, ip_y = self._calcular_factores_irreg()
            self.metadata.ia_x = ia_x
            self.metadata.ia_y = ia_y
            self.metadata.ip_x = ip_x
            self.metadata.ip_y = ip_y
            self.metadata.rx = self.metadata.r0_x * ia_x * ip_x
            self.metadata.ry = self.metadata.r0_y * ia_y * ip_y

            # Guardar estado de checkboxes de irregularidades
            checked_ia = {}
            for (name, _val, tipo), item in zip(IRREG_ALTURA, self.page_irreg.checks_ia):
                if tipo == "por_dir":
                    checked_ia[name] = {"x": item[2].isChecked(), "y": item[3].isChecked()}
                else:
                    checked_ia[name] = {"ambas": item[2].isChecked()}

            checked_ip = {}
            for (name, _val, tipo), item in zip(IRREG_PLANTA, self.page_irreg.checks_ip):
                if tipo == "por_dir":
                    checked_ip[name] = {"x": item[2].isChecked(), "y": item[3].isChecked()}
                else:
                    checked_ip[name] = {"ambas": item[2].isChecked()}

            self.metadata.checked_ia = checked_ia
            self.metadata.checked_ip = checked_ip
            material = self.page_etabs.combo_material.currentText()
            self.metadata.drift_limit = DRIFT_LIMITS.get(material, 0.007)
            
            # Guardar sesión actualizada en ruta anclada al proyecto
            self.metadata.save_to_file(LAST_SESSION_PATH)
            print("[SYNC] Metadata sincronizada desde UI")
            
        except Exception as e:
            print(f"[SYNC] Error sincronizando metadata: {e}")
            import traceback
            traceback.print_exc()

    def _export_spectrum_for_report(self, df_x, df_y, z, u, s, tp, tl, rx, ry, max_sa):
        """
        Genera una imagen del espectro con tema CLARO específicamente
        para insertar en el documento Word.
        """
        try:
            from matplotlib.figure import Figure as _Figure
            from matplotlib.backends.backend_agg import FigureCanvasAgg as _AggCanvas
            
            spec_save_path = get_image_path("Espectro_E030.png")
            os.makedirs(os.path.dirname(spec_save_path), exist_ok=True)
            
            fig = _Figure(figsize=(10, 6))
            _AggCanvas(fig)  # Attach non-interactive canvas without changing global backend
            ax = fig.add_subplot(111)
            fig.patch.set_facecolor('white')
            ax.set_facecolor('white')
            
            # Curvas
            ax.plot(df_x["Periodo"], df_x["Aceleracion"],
                    color='#0066CC', linewidth=2.5,
                    label=f"Espectro X-X (R={rx:.2f})")
            
            ax.plot(df_y["Periodo"], df_y["Aceleracion"],
                    color='#CC3300', linewidth=2.0, linestyle=(0, (4, 4)),
                    label=f"Espectro Y-Y (R={ry:.2f})")
            
            # Líneas Tp / Tl
            ax.axvline(x=tp, color='#CC3300', linestyle=':', alpha=0.8, label=f'Tp={tp}s')
            ax.axvline(x=tl, color='#006633', linestyle=':', alpha=0.8, label=f'Tl={tl}s')
            
            # Anotaciones (libres de la curva)
            ax.text(tp + 0.08, max_sa * 0.96, f"Tp={tp}s", color='#CC3300',
                    rotation=90, ha='left', va='top', fontsize=9)
            ax.text(tl + 0.08, max_sa * 0.96, f"Tl={tl}s", color='#006633',
                    rotation=90, ha='left', va='top', fontsize=9)
            
            # Título
            ax.set_title("ESPECTRO DE RESPUESTA SÍSMICA E.030",
                         color='#003366', fontsize=14, weight='bold', pad=24)
            subtitle = f"Z={z} | U={u} | S={s} | Tp={tp}s | Tl={tl}s"
            ax.text(0.5, 1.02, subtitle,
                    transform=ax.transAxes,
                    color='#555555', fontsize=9.5, ha='center', va='bottom')
            
            # Ejes
            ax.set_xlabel("Periodo T (s)", color='#333333', fontsize=11)
            ax.set_ylabel("Pseudo-Aceleración Sa (g)", color='#333333', fontsize=11)
            ax.tick_params(colors='#333333')
            ax.set_xlim(0, 10)
            ax.set_ylim(0, max_sa * 1.2)
            ax.grid(True, color='#CCCCCC', linestyle='--', alpha=0.7)
            
            # Leyenda
            ax.legend(facecolor='white', edgecolor='#CCCCCC',
                      labelcolor='#333333', fontsize=9)
            
            fig.tight_layout(pad=1.6)
            fig.savefig(spec_save_path, dpi=200, bbox_inches='tight',
                        facecolor='white', edgecolor='none')
            fig.clf()  # Clean up without using plt (avoids backend conflict)
            print(f"[SPEC] Espectro (tema claro) guardado: {spec_save_path}")
            
        except Exception as e:
            print(f"[SPEC] Error exportando espectro: {e}")
            import traceback
            traceback.print_exc()

    def _log(self, text):
        ts = datetime.now().strftime("%H:%M:%S")
        self.page_report.txt_log.append(f"[{ts}] {text}")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())