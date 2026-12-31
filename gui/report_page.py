"""
# gui/report_page.py
Vista rediseñada "Generar Reporte" en Dark Mode:
  - Panel izquierdo: Editor de Portada (3 referencias + personalizada, edificio 3D extruido
    centrado obligatorio), selector de secciones, y carpeta/formato de exportación persistente.
  - Panel derecho: Barra de acciones (Generar Borrador y Previsualizar / Exportar / Log del Sistema)
    + pestañas de Portada en Vivo, Vista Previa del Reporte (HTML) y Matriz de Trazabilidad.
  - El panel `>_ System Output` se aparta a un diálogo secundario (`self.log_dialog`).
"""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout,
    QLabel, QLineEdit, QComboBox, QPushButton, QScrollArea, QFrame,
    QTableWidget, QTableWidgetItem, QCheckBox, QSplitter, QTabWidget,
    QTextEdit, QTextBrowser, QDialog, QHeaderView, QAbstractItemView,
    QSizePolicy, QListWidget, QSpinBox, QDoubleSpinBox,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QColor, QBrush, QPixmap

from config.report_config import BLOCK_STYLES, TEMPLATE_LABELS, FORMAT_LABELS
from report.cover_icons import ICON_LABELS
from gui.widgets import StyledCard


def _compact_combo(combo, min_chars=10):
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    combo.setMinimumContentsLength(min_chars)
    return combo


def _make_btn(text, obj_name="btn_secondary", min_h=34, tooltip=""):
    btn = QPushButton(text)
    btn.setObjectName(obj_name)
    btn.setMinimumHeight(min_h)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


class SystemLogDialog(QDialog):
    """Diálogo secundario que aloja el log del sistema fuera de la vista principal."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Log del Sistema — ETABS Report Tool")
        self.resize(780, 440)
        self.setStyleSheet("QDialog { background-color: #0d1117; }")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        hdr = QLabel(">_ System Output")
        hdr.setStyleSheet(
            "color: #8b949e; font-family: 'Consolas'; font-weight: bold; font-size: 12px;"
        )
        lay.addWidget(hdr)

        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setStyleSheet(
            "QTextEdit { background-color: #010409; color: #3fb950; "
            "font-family: 'Consolas', monospace; font-size: 12px; "
            "border: 1px solid #30363d; border-radius: 6px; padding: 8px; }"
        )
        lay.addWidget(self.txt_log, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_clear = _make_btn("Limpiar", "btn_secondary", 30)
        self.btn_clear.clicked.connect(self.txt_log.clear)
        self.btn_close = _make_btn("Cerrar", "btn_primary", 30)
        self.btn_close.clicked.connect(self.close)
        btn_row.addWidget(self.btn_clear)
        btn_row.addWidget(self.btn_close)
        lay.addLayout(btn_row)


class ReportPage(QWidget):
    """Vista rediseñada de configuración de portada, borrador, vista previa y exportación."""

    INITIAL_PREVIEW_HTML = (
        '<html><body bgcolor="#0d1117" text="#8b949e" style="font-family:Segoe UI; padding:40px;">'
        '<table width="100%" cellspacing="0" cellpadding="24" bgcolor="#161b22" '
        'style="border:1px solid #30363d;"><tr><td align="center" bgcolor="#161b22">'
        '<h3 style="color:#58a6ff; margin-bottom:8px;">Sin borrador generado</h3>'
        '<p style="color:#8b949e; font-size:12px;">Pulse <b style="color:#e6edf3;">GENERAR BORRADOR</b> '
        'para compilar la portada, gráficos, tablas y conclusiones en una carpeta temporal '
        'y revisar el documento antes de exportar.</p>'
        '</td></tr></table></body></html>'
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Diálogo secundario para el log (fuera del layout principal)
        self.log_dialog = SystemLogDialog(self)
        self.txt_log = self.log_dialog.txt_log

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(2)

        # ══════════════════════════════════════════════════════════════
        #  PANEL IZQUIERDO: Editor de Portada + Secciones + Exportación
        # ══════════════════════════════════════════════════════════════
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_scroll.setMinimumWidth(395)
        left_scroll.setMaximumWidth(500)

        left_body = QWidget()
        left_body.setObjectName("report_left_body")
        left_body.setStyleSheet("QWidget#report_left_body { background-color: #0d1117; }")
        l_lay = QVBoxLayout(left_body)
        l_lay.setContentsMargins(12, 10, 12, 12)
        l_lay.setSpacing(10)

        # ── Card 1: Editor de Portada ─────────────────────────────────
        card_cover = StyledCard("Editor de Portada", "🎨")
        cov_form = QFormLayout()
        cov_form.setSpacing(6)
        cov_form.setContentsMargins(0, 2, 0, 2)

        self.combo_template = _compact_combo(QComboBox(), 14)
        for tid, lbl in TEMPLATE_LABELS.items():
            self.combo_template.addItem(lbl, tid)
        cov_form.addRow("Plantilla:", self.combo_template)

        self.txt_cover_title = QLineEdit("MEMORIA DE CÁLCULO ESTRUCTURAL")
        self.txt_cover_subtitle = QLineEdit()
        self.txt_cover_subtitle.setPlaceholderText("Usa nombre del proyecto si está vacío")
        self.txt_institution_header = QLineEdit()
        self.txt_institution_header.setPlaceholderText("Encabezado superior (Ref. 1 y Ref. 3)")
        self.txt_company_name = QLineEdit()
        self.txt_company_name.setPlaceholderText("Ej: Ingeniería Estructural S.A.C.")
        self.txt_cover_location = QLineEdit()
        self.txt_cover_location.setPlaceholderText("Usa ubicación del proyecto si está vacío")
        self.txt_cover_date = QLineEdit()
        self.txt_cover_date.setPlaceholderText("Ej: 29 de diciembre de 2026")
        self.txt_cover_author = QLineEdit()
        self.txt_cover_author.setPlaceholderText("Usa ingeniero responsable si está vacío")
        self.txt_cover_reviewer = QLineEdit()
        self.txt_cover_reviewer.setPlaceholderText("Opcional (ej: Ing. Revisor)")

        cov_form.addRow("Título:", self.txt_cover_title)
        cov_form.addRow("Subtítulo:", self.txt_cover_subtitle)
        cov_form.addRow("Encabezado:", self.txt_institution_header)
        cov_form.addRow("Empresa:", self.txt_company_name)
        cov_form.addRow("Ubicación:", self.txt_cover_location)
        cov_form.addRow("Fecha:", self.txt_cover_date)
        cov_form.addRow("Autor:", self.txt_cover_author)
        cov_form.addRow("Revisor:", self.txt_cover_reviewer)
        card_cover.add_form_layout(cov_form)

        # Logos principal y secundario
        logo1_row = QHBoxLayout()
        logo1_row.setSpacing(6)
        self.btn_select_logo = _make_btn("📁 Logo Principal", "btn_secondary", 30)
        self.btn_clear_logo = _make_btn("✕", "btn_secondary", 30, "Quitar logo principal")
        self.btn_clear_logo.setFixedWidth(34)
        self.lbl_logo_filename = QLabel("Sin logo")
        self.lbl_logo_filename.setStyleSheet("color: #8b949e; font-size: 10px; font-style: italic;")
        logo1_row.addWidget(self.btn_select_logo)
        logo1_row.addWidget(self.btn_clear_logo)
        logo1_row.addWidget(self.lbl_logo_filename, 1)
        card_cover.content_layout.addLayout(logo1_row)

        self.chk_secondary_logo = QCheckBox("Mostrar segundo logo (Ref. 3 / Personalizada)")
        card_cover.add_widget(self.chk_secondary_logo)

        logo2_row = QHBoxLayout()
        logo2_row.setSpacing(6)
        self.btn_select_logo2 = _make_btn("📁 Logo Secundario", "btn_secondary", 30)
        self.btn_clear_logo2 = _make_btn("✕", "btn_secondary", 30, "Quitar logo secundario")
        self.btn_clear_logo2.setFixedWidth(34)
        self.lbl_logo2_filename = QLabel("Sin logo")
        self.lbl_logo2_filename.setStyleSheet("color: #8b949e; font-size: 10px; font-style: italic;")
        logo2_row.addWidget(self.btn_select_logo2)
        logo2_row.addWidget(self.btn_clear_logo2)
        logo2_row.addWidget(self.lbl_logo2_filename, 1)
        card_cover.content_layout.addLayout(logo2_row)

        # Colores y barra lateral
        style_row = QHBoxLayout()
        style_row.setSpacing(6)
        self.btn_accent_color = _make_btn("🎨 Color Acento", "btn_secondary", 30)
        self.chk_sidebar_bar = QCheckBox("Barra lateral")
        self.btn_sidebar_color = _make_btn("🎨 Color Barra", "btn_secondary", 30)
        style_row.addWidget(self.btn_accent_color)
        style_row.addWidget(self.chk_sidebar_bar)
        style_row.addWidget(self.btn_sidebar_color)
        card_cover.content_layout.addLayout(style_row)

        # Imagen 3D Extruida (pieza focal obligatoria)
        lbl_3d = QLabel("ESTRUCTURA 3D EXTRUIDA")
        lbl_3d.setStyleSheet("color: #58a6ff; font-weight: bold; font-size: 10px; padding-top: 6px;")
        card_cover.add_widget(lbl_3d)

        self.lbl_struct_img_status = QLabel("Usando vista esquemática placeholder")
        self.lbl_struct_img_status.setStyleSheet("color: #d29922; font-size: 10px;")
        self.lbl_struct_img_status.setWordWrap(True)
        card_cover.add_widget(self.lbl_struct_img_status)

        struct_grid = QGridLayout()
        struct_grid.setSpacing(6)
        self.btn_capture_etabs = _make_btn("📷 Capturar ETABS", "btn_purple", 32, "Captura la ventana abierta de ETABS")
        self.btn_select_struct_img = _make_btn("🖼 Cargar Imagen", "btn_secondary", 32, "Cargar PNG/JPG del modelo 3D")
        self.btn_auto_3d = _make_btn("🧊 Auto 3D", "btn_secondary", 32, "Generar vista 3D desde geometría extraída")
        self.btn_clear_struct_img = _make_btn("✕ Quitar", "btn_secondary", 32, "Volver a placeholder / Auto 3D")
        struct_grid.addWidget(self.btn_capture_etabs, 0, 0)
        struct_grid.addWidget(self.btn_select_struct_img, 0, 1)
        struct_grid.addWidget(self.btn_auto_3d, 1, 0)
        struct_grid.addWidget(self.btn_clear_struct_img, 1, 1)
        card_cover.content_layout.addLayout(struct_grid)

        # ── Panel de Edición Libre (solo visible en "4. Personalizada") ──
        self.custom_cover_panel = QFrame()
        self.custom_cover_panel.setObjectName("custom_cover_panel")
        self.custom_cover_panel.setStyleSheet(
            "QFrame#custom_cover_panel { background-color: #0d1117; "
            "border: 1px solid #30363d; border-radius: 6px; padding: 4px; }"
        )
        cp_lay = QVBoxLayout(self.custom_cover_panel)
        cp_lay.setContentsMargins(8, 8, 8, 8)
        cp_lay.setSpacing(6)

        lbl_cust = QLabel("EDITOR LIBRE (4. PERSONALIZADA)")
        lbl_cust.setStyleSheet("color: #d2a8ff; font-weight: bold; font-size: 10px;")
        cp_lay.addWidget(lbl_cust)

        # Controles de imágenes, línea separadora, barra lateral y escala 3D
        img_grid = QGridLayout()
        img_grid.setSpacing(5)

        self.chk_primary_logo = QCheckBox("Mostrar logo principal")
        self.chk_primary_logo.setChecked(True)
        self.chk_divider_line = QCheckBox("Línea separadora")
        self.chk_divider_line.setChecked(True)
        img_grid.addWidget(self.chk_primary_logo, 0, 0, 1, 2)
        img_grid.addWidget(self.chk_divider_line, 0, 2, 1, 2)

        def _make_align_combo(default_idx=0):
            c = _compact_combo(QComboBox(), 8)
            c.addItem("Izquierda", "left")
            c.addItem("Centro", "center")
            c.addItem("Derecha", "right")
            c.setCurrentIndex(default_idx)
            return c

        def _make_scale_spin(lo=0.5, hi=1.8, step=0.1, val=1.0):
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setSingleStep(step)
            sp.setDecimals(2)
            sp.setValue(val)
            sp.setSuffix("x")
            return sp

        img_grid.addWidget(QLabel("Logo 1:"), 1, 0)
        self.combo_logo1_align = _make_align_combo(0)
        self.spin_logo1_scale = _make_scale_spin(0.5, 1.8, 0.1, 1.0)
        img_grid.addWidget(self.combo_logo1_align, 1, 1, 1, 2)
        img_grid.addWidget(self.spin_logo1_scale, 1, 3)

        img_grid.addWidget(QLabel("Logo 2:"), 2, 0)
        self.combo_logo2_align = _make_align_combo(2)
        self.spin_logo2_scale = _make_scale_spin(0.5, 1.8, 0.1, 1.0)
        img_grid.addWidget(self.combo_logo2_align, 2, 1, 1, 2)
        img_grid.addWidget(self.spin_logo2_scale, 2, 3)

        img_grid.addWidget(QLabel("Barra (pt):"), 3, 0)
        self.spin_sidebar_width = QSpinBox()
        self.spin_sidebar_width.setRange(4, 24)
        self.spin_sidebar_width.setValue(10)
        img_grid.addWidget(self.spin_sidebar_width, 3, 1)

        img_grid.addWidget(QLabel("Escala 3D:"), 3, 2)
        self.spin_struct_scale = _make_scale_spin(0.6, 1.3, 0.05, 1.0)
        img_grid.addWidget(self.spin_struct_scale, 3, 3)

        img_grid.addWidget(QLabel("Imagen 3D:"), 4, 0)
        self.combo_struct_align = _make_align_combo(1)
        img_grid.addWidget(self.combo_struct_align, 4, 1, 1, 2)
        cp_lay.addLayout(img_grid)

        # Botones para cargar base desde las 3 referencias
        seed_row = QHBoxLayout()
        seed_row.setSpacing(4)
        lbl_seed = QLabel("Base:")
        lbl_seed.setStyleSheet("color: #8b949e; font-size: 10px;")
        self.btn_seed_ref1 = _make_btn("Ref. 1", "btn_secondary", 26, "Cargar bloques estilo Ref. 1 (Clásica)")
        self.btn_seed_ref2 = _make_btn("Ref. 2", "btn_secondary", 26, "Cargar bloques estilo Ref. 2 (Ejecutiva)")
        self.btn_seed_ref3 = _make_btn("Ref. 3", "btn_secondary", 26, "Cargar bloques estilo Ref. 3 (Institucional)")
        seed_row.addWidget(lbl_seed)
        seed_row.addWidget(self.btn_seed_ref1, 1)
        seed_row.addWidget(self.btn_seed_ref2, 1)
        seed_row.addWidget(self.btn_seed_ref3, 1)
        cp_lay.addLayout(seed_row)

        # Lista ordenada de bloques de texto
        self.list_cover_blocks = QListWidget()
        self.list_cover_blocks.setFixedHeight(168)
        self.list_cover_blocks.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list_cover_blocks.setToolTip("Arrastre para reordenar, o use ↑ y ↓")
        self.list_cover_blocks.setStyleSheet(
            "QListWidget { background-color: #010409; color: #e6edf3; "
            "border: 1px solid #30363d; border-radius: 4px; font-size: 10px; } "
            "QListWidget::item { padding: 4px 6px; border-bottom: 1px solid #161b22; } "
            "QListWidget::item:selected { background-color: #1f6feb; color: #ffffff; }"
        )
        cp_lay.addWidget(self.list_cover_blocks)

        add_btns = QHBoxLayout()
        add_btns.setSpacing(4)
        self.btn_block_add = _make_btn("+ Línea", "btn_secondary", 28, "Agregar una línea de texto")
        self.btn_block_add_image = _make_btn("+ Imagen", "btn_secondary", 28, "Agregar sello, membrete u otra imagen")
        self.btn_block_add_meta = _make_btn(
            "+ Datos", "btn_secondary", 28, "Agregar norma, proyecto, ubicación, fecha y código con íconos")
        for b in (self.btn_block_add, self.btn_block_add_image, self.btn_block_add_meta):
            add_btns.addWidget(b, 1)
        cp_lay.addLayout(add_btns)

        blk_btns = QHBoxLayout()
        blk_btns.setSpacing(4)
        self.btn_block_remove = _make_btn("🗑 Quitar", "btn_secondary", 28, "Eliminar bloque seleccionado")
        self.btn_block_up = _make_btn("↑", "btn_secondary", 28, "Subir bloque")
        self.btn_block_down = _make_btn("↓", "btn_secondary", 28, "Bajar bloque")
        self.btn_block_up.setFixedWidth(36)
        self.btn_block_down.setFixedWidth(36)
        blk_btns.addWidget(self.btn_block_remove, 1)
        blk_btns.addWidget(self.btn_block_up)
        blk_btns.addWidget(self.btn_block_down)
        cp_lay.addLayout(blk_btns)

        # Propiedades del bloque seleccionado
        self.txt_block_text = QLineEdit()
        self.txt_block_text.setPlaceholderText("Texto o tokens: {project}, {location}, {date}, {company}, {engineer}")
        self.txt_block_text.setToolTip(
            "Tokens disponibles:\n{project}, {code}, {client}, {engineer}, "
            "{location}, {date}, {company}, {reviewer}, {norm}"
        )
        cp_lay.addWidget(self.txt_block_text)

        # Solo para bloques de imagen
        self.block_image_row = QWidget()
        bi_lay = QHBoxLayout(self.block_image_row)
        bi_lay.setContentsMargins(0, 0, 0, 0)
        bi_lay.setSpacing(4)
        self.btn_block_image = _make_btn("📁 Elegir imagen", "btn_secondary", 28)
        self.spin_block_image_h = QDoubleSpinBox()
        self.spin_block_image_h.setRange(0.8, 8.0)
        self.spin_block_image_h.setSingleStep(0.2)
        self.spin_block_image_h.setDecimals(1)
        self.spin_block_image_h.setValue(2.0)
        self.spin_block_image_h.setPrefix("Alto ")
        self.spin_block_image_h.setSuffix(" cm")
        bi_lay.addWidget(self.btn_block_image, 1)
        bi_lay.addWidget(self.spin_block_image_h, 1)
        cp_lay.addWidget(self.block_image_row)

        # Solo para bloques de texto: estilo rápido e ícono
        self.block_style_row = QWidget()
        bs_lay = QHBoxLayout(self.block_style_row)
        bs_lay.setContentsMargins(0, 0, 0, 0)
        bs_lay.setSpacing(4)
        self.combo_block_style = _compact_combo(QComboBox(), 8)
        self.combo_block_style.addItem("Estilo…", "")
        for key, st in BLOCK_STYLES.items():
            self.combo_block_style.addItem(st["label"], key)
        self.combo_block_style.setToolTip("Aplica tamaño, color y formato de un nivel tipográfico")
        self.combo_block_icon = _compact_combo(QComboBox(), 8)
        self.combo_block_icon.addItem("Sin ícono", "")
        for key, lbl in ICON_LABELS.items():
            self.combo_block_icon.addItem(f"Ícono: {lbl}", key)
        self.combo_block_icon.addItem("Archivo SVG/PNG…", "__file__")
        bs_lay.addWidget(self.combo_block_style, 1)
        bs_lay.addWidget(self.combo_block_icon, 1)
        cp_lay.addWidget(self.block_style_row)

        blk_props = QGridLayout()
        blk_props.setSpacing(4)
        self.combo_block_zone = _compact_combo(QComboBox(), 8)
        self.combo_block_zone.addItem("Arriba 3D", "top")
        self.combo_block_zone.addItem("Abajo 3D", "bottom")

        self.combo_block_align = _make_align_combo(1)

        self.spin_block_size = QSpinBox()
        self.spin_block_size.setRange(8, 28)
        self.spin_block_size.setValue(12)
        self.spin_block_size.setSuffix(" pt")

        self.combo_block_color = _compact_combo(QComboBox(), 6)
        self.combo_block_color.addItem("Acento", "accent")
        self.combo_block_color.addItem("Oscuro", "dark")
        self.combo_block_color.addItem("Gris", "muted")

        blk_props.addWidget(self.combo_block_zone, 0, 0, 1, 2)
        blk_props.addWidget(self.combo_block_align, 0, 2, 1, 2)
        blk_props.addWidget(self.spin_block_size, 1, 0, 1, 2)

        self.spin_block_space = QSpinBox()
        self.spin_block_space.setRange(0, 24)
        self.spin_block_space.setPrefix("Espacio ")
        self.spin_block_space.setSuffix(" pt")
        self.spin_block_space.setToolTip("Espacio debajo del bloque")
        blk_props.addWidget(self.spin_block_space, 2, 0, 1, 4)
        blk_props.addWidget(self.combo_block_color, 1, 2, 1, 2)
        cp_lay.addLayout(blk_props)

        blk_flags = QHBoxLayout()
        blk_flags.setSpacing(8)
        self.chk_block_bold = QCheckBox("Negrita")
        self.chk_block_italic = QCheckBox("Cursiva")
        self.chk_block_upper = QCheckBox("MAYÚSC.")
        blk_flags.addWidget(self.chk_block_bold)
        blk_flags.addWidget(self.chk_block_italic)
        blk_flags.addWidget(self.chk_block_upper)
        blk_flags.addStretch(1)
        cp_lay.addLayout(blk_flags)

        self.lbl_cover_fit = QLabel("")
        self.lbl_cover_fit.setWordWrap(True)
        self.lbl_cover_fit.setStyleSheet("color: #8b949e; font-size: 10px;")
        cp_lay.addWidget(self.lbl_cover_fit)

        self.custom_cover_panel.setVisible(False)
        card_cover.add_widget(self.custom_cover_panel)

        l_lay.addWidget(card_cover)

        # ── Card 2: Secciones del Reporte ─────────────────────────────
        card_secs = StyledCard("Secciones a Incluir", "📑")
        sec_grid = QGridLayout()
        sec_grid.setSpacing(6)
        self.chk_spectrum = QCheckBox("Espectro E.030"); self.chk_spectrum.setChecked(True)
        self.chk_modal = QCheckBox("Análisis Modal"); self.chk_modal.setChecked(True)
        self.chk_drifts = QCheckBox("Derivas (Drifts)"); self.chk_drifts.setChecked(True)
        self.chk_irreg = QCheckBox("Irregularidades"); self.chk_irreg.setChecked(True)
        self.chk_system = QCheckBox("Clasificación de Sistema"); self.chk_system.setChecked(True)
        self.chk_elements = QCheckBox("Metrado y Propiedades"); self.chk_elements.setChecked(True)
        sec_grid.addWidget(self.chk_spectrum, 0, 0)
        sec_grid.addWidget(self.chk_modal, 0, 1)
        sec_grid.addWidget(self.chk_drifts, 1, 0)
        sec_grid.addWidget(self.chk_irreg, 1, 1)
        sec_grid.addWidget(self.chk_system, 2, 0)
        sec_grid.addWidget(self.chk_elements, 2, 1)
        card_secs.content_layout.addLayout(sec_grid)
        l_lay.addWidget(card_secs)

        # ── Card 3: Carpeta y Formato de Exportación ──────────────────
        card_exp = StyledCard("Carpeta y Formato de Salida", "💾")
        dir_row = QHBoxLayout()
        dir_row.setSpacing(6)
        self.txt_output_dir = QLineEdit()
        self.txt_output_dir.setReadOnly(True)
        self.txt_output_dir.setToolTip("Carpeta por defecto persistente")
        self.btn_browse_output_dir = _make_btn("📁", "btn_secondary", 30, "Elegir carpeta por defecto")
        self.btn_browse_output_dir.setFixedWidth(38)
        dir_row.addWidget(self.txt_output_dir, 1)
        dir_row.addWidget(self.btn_browse_output_dir)
        card_exp.content_layout.addLayout(dir_row)

        fmt_form = QFormLayout()
        fmt_form.setSpacing(6)
        self.combo_export_format = _compact_combo(QComboBox(), 14)
        for fk, fl in FORMAT_LABELS.items():
            self.combo_export_format.addItem(fl, fk)
        fmt_form.addRow("Formato:", self.combo_export_format)
        card_exp.add_form_layout(fmt_form)

        self.chk_ask_folder = QCheckBox("Preguntar carpeta y nombre al exportar")
        card_exp.add_widget(self.chk_ask_folder)
        l_lay.addWidget(card_exp)

        l_lay.addStretch(1)
        left_scroll.setWidget(left_body)

        # ══════════════════════════════════════════════════════════════
        #  PANEL DERECHO: Barra de Acciones + Previsualizador + Trazabilidad
        # ══════════════════════════════════════════════════════════════
        right_panel = QWidget()
        right_panel.setObjectName("report_right_panel")
        right_panel.setStyleSheet("QWidget#report_right_panel { background-color: #0d1117; }")
        r_lay = QVBoxLayout(right_panel)
        r_lay.setContentsMargins(10, 10, 12, 10)
        r_lay.setSpacing(8)

        # Barra superior de acciones
        top_bar = QFrame()
        top_bar.setObjectName("report_action_bar")
        top_bar.setStyleSheet(
            "QFrame#report_action_bar { background-color: #161b22; "
            "border: 1px solid #30363d; border-radius: 8px; }"
        )
        tb_lay = QHBoxLayout(top_bar)
        tb_lay.setContentsMargins(10, 8, 10, 8)
        tb_lay.setSpacing(8)

        self.btn_preview = _make_btn("👁  GENERAR BORRADOR", "btn_primary", 38)
        self.btn_export = _make_btn("💾  EXPORTAR REPORTE", "btn_success", 38)
        self.btn_generate = self.btn_export  # alias compatibilidad
        self.btn_toggle_log = _make_btn("📋  Log", "btn_secondary", 38, "Ver registro del sistema")

        self.lbl_draft_status = QLabel("Borrador pendiente")
        self.lbl_draft_status.setStyleSheet(
            "color: #8b949e; background-color: #21262d; border: 1px solid #30363d; "
            "border-radius: 12px; padding: 4px 12px; font-size: 10px; font-weight: bold;"
        )

        tb_lay.addWidget(self.btn_preview)
        tb_lay.addWidget(self.btn_export)
        tb_lay.addWidget(self.lbl_draft_status)
        tb_lay.addStretch(1)
        self.btn_theme = _make_btn("☀", "btn_secondary", 38, "Cambiar la vista previa entre tema oscuro y claro")
        self.btn_theme.setFixedWidth(44)
        tb_lay.addWidget(self.btn_theme)
        tb_lay.addWidget(self.btn_toggle_log)
        r_lay.addWidget(top_bar)

        # Pestañas de vista previa
        self.preview_tabs = QTabWidget()
        self.preview_tabs.setObjectName("results_tabs")

        # Tab 0: Portada en Vivo
        cover_scroll = QScrollArea()
        cover_scroll.setWidgetResizable(True)
        cover_scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cover_scroll.setStyleSheet("QScrollArea { background-color: #010409; border: none; }")
        self.lbl_cover_preview = QLabel("Vista previa de portada")
        self.lbl_cover_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_cover_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.lbl_cover_preview.setStyleSheet("padding: 12px; background-color: #010409;")
        cover_scroll.setWidget(self.lbl_cover_preview)
        self.preview_tabs.addTab(cover_scroll, "🖼  Portada en Vivo")

        # Tab 1: Vista Previa del Reporte completo (HTML)
        self.doc_preview_browser = QTextBrowser()
        self.doc_preview_browser.setOpenExternalLinks(False)
        self.doc_preview_browser.setStyleSheet(
            "QTextBrowser { background-color: #0d1117; border: none; }"
        )
        self.preview_tabs.addTab(self.doc_preview_browser, "📄  Vista Previa del Reporte")

        # Tab: Vista fiel (páginas reales convertidas por Word)
        faithful = QWidget()
        f_lay = QVBoxLayout(faithful)
        f_lay.setContentsMargins(8, 8, 8, 8)
        f_lay.setSpacing(6)
        f_bar = QHBoxLayout()
        self.btn_faithful = _make_btn("🖨  Actualizar vista fiel", "btn_primary", 32,
                                      "Convierte el borrador con Microsoft Word y muestra sus páginas")
        self.lbl_faithful = QLabel("Muestra las páginas tal como salen de Word.")
        self.lbl_faithful.setStyleSheet("color: #8b949e; font-size: 11px;")
        self.lbl_faithful.setWordWrap(True)
        f_bar.addWidget(self.btn_faithful)
        f_bar.addWidget(self.lbl_faithful, 1)
        f_lay.addLayout(f_bar)
        self.faithful_scroll = QScrollArea()
        self.faithful_scroll.setWidgetResizable(True)
        self.faithful_scroll.setStyleSheet("QScrollArea { background-color: #010409; border: none; }")
        f_lay.addWidget(self.faithful_scroll, 1)
        self.set_faithful_pages([])
        self.preview_tabs.addTab(faithful, "🖨  Vista Fiel (Word)")

        # Tab: Matriz de Trazabilidad
        self.table_traceability = QTableWidget(0, 6)
        self.table_traceability.setHorizontalHeaderLabels([
            "Sección", "Campo / Métrica", "Origen", "Valor / Resumen", "Estado", "Observación"
        ])
        self.table_traceability.setAlternatingRowColors(True)
        self.table_traceability.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_traceability.verticalHeader().setVisible(False)
        hh = self.table_traceability.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.setStretchLastSection(True)
        self.preview_tabs.addTab(self.table_traceability, "✅  Trazabilidad")

        r_lay.addWidget(self.preview_tabs, 1)

        self.splitter.addWidget(left_scroll)
        self.splitter.addWidget(right_panel)
        self.splitter.setSizes([430, 770])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)

        root.addWidget(self.splitter)

        self.btn_toggle_log.clicked.connect(self._show_log_dialog)

    def _show_log_dialog(self):
        self.log_dialog.show()
        self.log_dialog.raise_()
        self.log_dialog.activateWindow()

    def set_faithful_pages(self, pages):
        """Muestra páginas PNG (bytes) una debajo de otra; lista vacía limpia la vista."""
        body = QWidget()
        body.setStyleSheet("background-color: #010409;")
        lay = QVBoxLayout(body)
        lay.setSpacing(12)
        for png in pages:
            pix = QPixmap()
            pix.loadFromData(png)
            lbl = QLabel()
            lbl.setPixmap(pix)
            lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            lay.addWidget(lbl)
        lay.addStretch(1)
        self.faithful_scroll.setWidget(body)

    def set_cover_fit(self, warnings):
        """Indica si la portada personalizada cabe en una página y qué revisar."""
        if warnings:
            self.lbl_cover_fit.setText("⚠ " + "\n⚠ ".join(warnings))
            self.lbl_cover_fit.setStyleSheet("color: #d29922; font-size: 10px;")
        else:
            self.lbl_cover_fit.setText("✅ La portada cabe en una página")
            self.lbl_cover_fit.setStyleSheet("color: #3fb950; font-size: 10px;")

    def set_draft_status(self, state: str, text: str):
        """state: 'pending' | 'ready' | 'warn'"""
        styles = {
            "pending": ("#8b949e", "#21262d", "#30363d"),
            "ready": ("#3fb950", "#0d1f12", "#238636"),
            "warn": ("#d29922", "#2d2208", "#9e6a03"),
        }
        fg, bg, br = styles.get(state, styles["pending"])
        self.lbl_draft_status.setText(text)
        self.lbl_draft_status.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {br}; "
            f"border-radius: 12px; padding: 4px 12px; font-size: 10px; font-weight: bold;"
        )

    def populate_traceability(self, rows):
        """Llena la tabla de trazabilidad con colores por estado."""
        t = self.table_traceability
        t.setRowCount(len(rows))
        palette = {
            "OK": ("#d1fae5", "#047857"),
            "FALLBACK": ("#fef3c7", "#b45309"),
            "OMITIDO": ("#1c2128", "#8b949e"),
            "SIN DATOS": ("#fee2e2", "#b91c1c"),
            "ADVERTENCIA": ("#ffedd5", "#c2410c"),
        }
        for r_idx, row in enumerate(rows):
            vals = [row.section, row.field, row.source, row.value_summary, row.status, row.note]
            for c_idx, val in enumerate(vals):
                item = QTableWidgetItem(str(val))
                if c_idx == 4:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    bg_hex, fg_hex = palette.get(row.status, ("#21262d", "#e6edf3"))
                    item.setBackground(QColor(bg_hex))
                    item.setForeground(QBrush(QColor(fg_hex)))
                    item.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                t.setItem(r_idx, c_idx, item)
        t.resizeColumnsToContents()
        max_widths = [115, 145, 130, 155, 92]
        for c_idx, mw in enumerate(max_widths):
            if t.columnWidth(c_idx) > mw:
                t.setColumnWidth(c_idx, mw)
            elif c_idx == 4 and t.columnWidth(c_idx) < 82:
                t.setColumnWidth(c_idx, 82)
