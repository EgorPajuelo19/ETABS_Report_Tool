"""
# gui/ui_pages.py
# Modulo de paginas para la nueva arquitectura de MainWindow.
# Separa la logica de presentacion de cada seccion.
"""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QComboBox, QPushButton,
    QScrollArea, QFrame, QTableWidget, QTableWidgetItem, QCheckBox,
    QSplitter, QListWidget, QListWidgetItem, QAbstractItemView,
    QFormLayout, QSizePolicy, QHeaderView, QTextEdit, QTabWidget
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QIcon, QFont, QColor, QBrush

# Importar widgets personalizados y constantes
from gui.widgets import StyledCard, StatusBadge, SectionHeader, InfoBanner
from gui.styles import CHECK_ICON_URL
from config.normativa_e030 import (
    TABLA_U, TABLA_R0, IRREG_ALTURA, IRREG_PLANTA, DRIFT_LIMITS
)


def _compact_combo(combo, min_chars=10):
    """Evita que un combo con texto largo expanda el ancho del panel."""
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    combo.setMinimumContentsLength(min_chars)
    return combo

# Estilo para el Sidebar (ambos estados)
SIDEBAR_EXPANDED_WIDTH = 180
SIDEBAR_COLLAPSED_WIDTH = 48

SIDEBAR_STYLE = """
    QListWidget {
        background-color: #0d1117;
        border: none;
        outline: none;
    }
    QListWidget::item {
        color: #8b949e;
        padding: 10px 12px;
        border-left: 3px solid transparent;
        font-family: 'Segoe UI';
        font-size: 13px;
        font-weight: 500;
    }
    QListWidget::item:hover {
        background-color: #161b22;
        color: #e6edf3;
    }
    QListWidget::item:selected {
        background-color: #1f2428;
        color: #58a6ff;
        border-left: 3px solid #58a6ff;
        font-weight: bold;
    }
"""

SIDEBAR_TOGGLE_STYLE = """
    QPushButton {
        background: #161b22;
        color: #8b949e;
        border: none;
        border-bottom: 1px solid #21262d;
        font-size: 14px;
        font-weight: bold;
        padding: 8px;
        text-align: center;
    }
    QPushButton:hover {
        background: #1f2428;
        color: #58a6ff;
    }
"""


class SidebarWidget(QWidget):
    """Collapsible navigation sidebar with icon-only mode."""
    
    page_changed = pyqtSignal(int)
    
    NAV_ITEMS = [
        ("📍", "Ubicación"),
        ("🏗", "Estructura"),
        ("⚠", "Irregularidades"),
        ("🔗", "ETABS Auditoría"),
        ("📄", "Generar Reporte"),
    ]
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._collapsed = False
        self.setObjectName("sidebar_widget")
        self.setFixedWidth(SIDEBAR_EXPANDED_WIDTH)
        self.setStyleSheet("QWidget#sidebar_widget { background-color: #0d1117; }")
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # Toggle button
        self.btn_toggle = QPushButton("◀  Colapsar")
        self.btn_toggle.setFixedHeight(36)
        self.btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle.setStyleSheet(SIDEBAR_TOGGLE_STYLE)
        self.btn_toggle.clicked.connect(self.toggle_collapse)
        layout.addWidget(self.btn_toggle)
        
        # Navigation list
        self.nav_list = QListWidget()
        self.nav_list.setStyleSheet(SIDEBAR_STYLE)
        self.nav_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        
        for icon, text in self.NAV_ITEMS:
            item = QListWidgetItem(f"{icon}  {text}")
            item.setSizeHint(QSize(0, 44))
            self.nav_list.addItem(item)
        
        self.nav_list.setCurrentRow(0)
        self.nav_list.currentRowChanged.connect(self.page_changed.emit)
        layout.addWidget(self.nav_list)
    
    def toggle_collapse(self):
        self._collapsed = not self._collapsed
        if self._collapsed:
            self.setFixedWidth(SIDEBAR_COLLAPSED_WIDTH)
            self.btn_toggle.setText("▶")
            # Icon-only mode — disable text elision so emojis are visible
            self.nav_list.setTextElideMode(Qt.TextElideMode.ElideNone)
            self.nav_list.setStyleSheet(SIDEBAR_STYLE + """
                QListWidget::item {
                    text-align: center;
                    padding: 10px 0px;
                }
            """)
            for i in range(self.nav_list.count()):
                icon = self.NAV_ITEMS[i][0]
                self.nav_list.item(i).setText(icon)
                self.nav_list.item(i).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            self.setFixedWidth(SIDEBAR_EXPANDED_WIDTH)
            self.btn_toggle.setText("◀  Colapsar")
            self.nav_list.setTextElideMode(Qt.TextElideMode.ElideRight)
            self.nav_list.setStyleSheet(SIDEBAR_STYLE)
            for i in range(self.nav_list.count()):
                icon, text = self.NAV_ITEMS[i]
                self.nav_list.item(i).setText(f"{icon}  {text}")
                self.nav_list.item(i).setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    
    # Backward compatibility: currentRowChanged signal
    @property
    def currentRowChanged(self):
        return self.page_changed


class PageBase(QWidget):
    """Clase base para paginas con estilos comunes."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout_main = QVBoxLayout(self)
        self.layout_main.setContentsMargins(0, 0, 0, 0)
        self.layout_main.setSpacing(0)


class LocationPage(PageBase):
    """
    Pagina 1: Ubicacion y Sitio.
    Layout: Splitter [ScrollArea(Inputs) | Grafico (MplCanvas de Main)]
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        
        # Splitter principal
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet("QSplitter::handle { background-color: #30363d; }")
        
        # --- LEFT: INPUTS (ScrollArea) + FIXED ACTION BAR ---
        left_container = QWidget()
        left_container.setMinimumWidth(410)
        left_container.setMaximumWidth(540)
        left_outer = QVBoxLayout(left_container)
        left_outer.setContentsMargins(0, 0, 0, 0)
        left_outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        self.left_panel = QWidget()
        l_layout = QVBoxLayout(self.left_panel)
        l_layout.setContentsMargins(14, 10, 14, 10)
        l_layout.setSpacing(10)
        
        # 1. Info Proyecto
        card_info = StyledCard("Información del Proyecto", "📋")
        form_info = QFormLayout()
        form_info.setSpacing(7)
        form_info.setContentsMargins(0, 2, 0, 2)
        self.txt_project = QLineEdit()
        self.txt_client = QLineEdit()
        self.txt_engineer = QLineEdit()
        self.txt_code = QLineEdit()
        form_info.addRow("Proyecto:", self.txt_project)
        form_info.addRow("Cliente:", self.txt_client)
        form_info.addRow("Ingeniero:", self.txt_engineer)
        form_info.addRow("Código:", self.txt_code)
        card_info.add_form_layout(form_info)
        l_layout.addWidget(card_info)

        # 2. Zonificacion y Suelo (sin recorte horizontal)
        card_grid = StyledCard("Parámetros de Diseño", "🌍")
        grid = QGridLayout()
        grid.setSpacing(7)
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 0)
        
        # Fila 0: Departamento (ancho completo)
        grid.addWidget(QLabel("Departamento:"), 0, 0)
        self.combo_dep = _compact_combo(QComboBox())
        grid.addWidget(self.combo_dep, 0, 1, 1, 3)
        
        # Fila 1: Provincia (ancho completo)
        grid.addWidget(QLabel("Provincia:"), 1, 0)
        self.combo_prov = _compact_combo(QComboBox())
        grid.addWidget(self.combo_prov, 1, 1, 1, 3)

        # Fila 2: Distrito (ancho completo)
        grid.addWidget(QLabel("Distrito:"), 2, 0)
        self.combo_dist = _compact_combo(QComboBox())
        grid.addWidget(self.combo_dist, 2, 1, 1, 3)

        # Fila 3: Perfil Suelo + Zona Z
        grid.addWidget(QLabel("Perfil Suelo:"), 3, 0)
        self.combo_perfil = _compact_combo(QComboBox(), 4)
        self.combo_perfil.addItems(["S0", "S1", "S2", "S3", "S4"])
        grid.addWidget(self.combo_perfil, 3, 1)

        grid.addWidget(QLabel("Zona Z:"), 3, 2)
        self.txt_zona = QLineEdit()
        self.txt_zona.setReadOnly(True)
        self.txt_zona.setFixedWidth(72)
        self.txt_zona.setAlignment(Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.txt_zona, 3, 3)

        # Fila 4: Categoría (ancho completo)
        grid.addWidget(QLabel("Categoría:"), 4, 0)
        self.combo_categoria = _compact_combo(QComboBox())
        self.combo_categoria.addItems(list(TABLA_U.keys()))
        grid.addWidget(self.combo_categoria, 4, 1, 1, 3)

        # Fila 5: Factores S, Tp, Tl, U (compactos en una sola línea)
        self.txt_s = QLineEdit(); self.txt_s.setReadOnly(True); self.txt_s.setPlaceholderText("S"); self.txt_s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.txt_tp = QLineEdit(); self.txt_tp.setReadOnly(True); self.txt_tp.setPlaceholderText("Tp"); self.txt_tp.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.txt_tl = QLineEdit(); self.txt_tl.setReadOnly(True); self.txt_tl.setPlaceholderText("Tl"); self.txt_tl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.txt_u = QLineEdit(); self.txt_u.setReadOnly(True); self.txt_u.setPlaceholderText("U"); self.txt_u.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        sub_grid = QHBoxLayout()
        sub_grid.setSpacing(6)
        for lbl_txt, widget in (("S:", self.txt_s), ("Tp:", self.txt_tp), ("Tl:", self.txt_tl), ("U:", self.txt_u)):
            sub_grid.addWidget(QLabel(lbl_txt))
            sub_grid.addWidget(widget, 1)
        
        grid.addLayout(sub_grid, 5, 0, 1, 4)

        # Fila 6: Aviso EMS (S4 en Z4)
        self.lbl_s4_warning = QLabel(
            "⚠ Suelo S4 en Zona 4 requiere Estudio de Sitio (EMS): ingrese S, Tp y Tl manualmente."
        )
        self.lbl_s4_warning.setWordWrap(True)
        self.lbl_s4_warning.setStyleSheet(
            "color: #d29922; background-color: #2d2208; "
            "border: 1px solid #9e6a03; border-radius: 4px; "
            "padding: 6px; font-size: 11px;"
        )
        self.lbl_s4_warning.hide()
        grid.addWidget(self.lbl_s4_warning, 6, 0, 1, 4)

        card_grid.content_layout.addLayout(grid)
        l_layout.addWidget(card_grid)
        l_layout.addStretch()

        scroll.setWidget(self.left_panel)
        left_outer.addWidget(scroll, 1)

        # Barra inferior fija para botones (siempre visible sin scroll)
        action_bar = QFrame()
        action_bar.setObjectName("loc_action_bar")
        action_bar.setStyleSheet(
            "QFrame#loc_action_bar { background-color: #0d1117; border-top: 1px solid #21262d; }"
        )
        btn_layout = QHBoxLayout(action_bar)
        btn_layout.setContentsMargins(14, 10, 14, 10)
        btn_layout.setSpacing(8)
        self.btn_graficar = QPushButton("🔄  ACTUALIZAR ESPECTRO")
        self.btn_graficar.setObjectName("btn_primary")
        self.btn_graficar.setMinimumHeight(38)
        self.btn_graficar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_layout.addWidget(self.btn_graficar, 1)
        
        self.btn_export_txt = QPushButton("💾  EXPORTAR TXT")
        self.btn_export_txt.setObjectName("btn_secondary")
        self.btn_export_txt.setMinimumHeight(38)
        self.btn_export_txt.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_layout.addWidget(self.btn_export_txt, 1)
        left_outer.addWidget(action_bar, 0)

        # --- RIGHT: GRAPH CONTAINER ---
        self.right_panel = QWidget()
        self.right_layout = QVBoxLayout(self.right_panel)
        self.right_layout.setContentsMargins(6, 6, 6, 6)
        
        self.splitter.addWidget(left_container)
        self.splitter.addWidget(self.right_panel)
        self.splitter.setSizes([450, 750])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        
        self.layout_main.addWidget(self.splitter)


# ══════════════════════════════════════════════════════════════
#  COMPACT TABLE HELPERS
# ══════════════════════════════════════════════════════════════

COMPACT_TABLE_STYLE = """
    QTableWidget {
        background-color: #0d1117;
        alternate-background-color: #161b22;
        color: #e6edf3;
        border: 1px solid #21262d;
        border-radius: 6px;
        gridline-color: #21262d;
        font-family: 'Segoe UI';
        font-size: 12px;
        selection-background-color: #1f6feb33;
    }
    QTableWidget::item {
        padding: 4px 8px;
    }
    QHeaderView::section {
        background-color: #161b22;
        color: #58a6ff;
        border: none;
        border-bottom: 2px solid #21262d;
        border-right: 1px solid #21262d;
        padding: 6px 8px;
        font-weight: bold;
        font-size: 11px;
    }
    QTableCornerButton::section {
        background-color: #161b22;
        border: none;
    }
"""

SUMMARY_TABLE_STYLE = """
    QTableWidget {
        background-color: #0d1117;
        alternate-background-color: #161b22;
        color: #e6edf3;
        border: 1px solid #30363d;
        border-radius: 6px;
        gridline-color: #21262d;
        font-family: 'Segoe UI';
        font-size: 12px;
        selection-background-color: transparent;
    }
    QTableWidget::item {
        padding: 4px 8px;
    }
    QHeaderView::section {
        background-color: #1c2128;
        color: #3fb950;
        border: none;
        border-bottom: 2px solid #238636;
        border-right: 1px solid #21262d;
        padding: 6px 8px;
        font-weight: bold;
        font-size: 11px;
    }
"""


def _create_readonly_item(text, align_center=True):
    """Create a non-editable table item."""
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if align_center:
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    return item


class StructurePage(PageBase):
    """
    Pagina 2: Estructura.
    Compact layout: Inline table + Summary table | Chart
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet("QSplitter::handle { background-color: #30363d; }")

        # --- LEFT: COMPACT INPUTS ---
        self.left_panel = QWidget()
        l_layout = QVBoxLayout(self.left_panel)
        l_layout.setContentsMargins(12, 12, 12, 12)
        l_layout.setSpacing(10)

        # Section: Sistema Estructural (compact table)
        lbl_sys = QLabel("SISTEMA ESTRUCTURAL")
        lbl_sys.setStyleSheet("color: #58a6ff; font-weight: bold; font-size: 12px; padding: 4px 0;")
        l_layout.addWidget(lbl_sys)
        
        self.table_system = QTableWidget(2, 3)
        self.table_system.setStyleSheet(COMPACT_TABLE_STYLE)
        self.table_system.setHorizontalHeaderLabels(["Dirección", "Sistema Estructural", "R₀"])
        self.table_system.verticalHeader().setVisible(False)
        self.table_system.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table_system.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        
        # Row heights
        self.table_system.verticalHeader().setDefaultSectionSize(34)
        self.table_system.setMaximumHeight(106)
        
        # Column widths
        header = self.table_system.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_system.setColumnWidth(0, 70)
        self.table_system.setColumnWidth(2, 60)
        
        # Direction labels
        self.table_system.setItem(0, 0, _create_readonly_item("X-X"))
        self.table_system.setItem(1, 0, _create_readonly_item("Y-Y"))
        
        # Combo widgets in cells
        self.combo_sistema_x = _compact_combo(QComboBox(), 14)
        self.combo_sistema_x.addItems(list(TABLA_R0.keys()))
        self.combo_sistema_x.setStyleSheet("QComboBox { background: #21262d; color: #e6edf3; border: 1px solid #30363d; border-radius: 4px; padding: 2px 6px; font-size: 11px; }")
        self.table_system.setCellWidget(0, 1, self.combo_sistema_x)
        
        self.combo_sistema_y = _compact_combo(QComboBox(), 14)
        self.combo_sistema_y.addItems(list(TABLA_R0.keys()))
        self.combo_sistema_y.setStyleSheet("QComboBox { background: #21262d; color: #e6edf3; border: 1px solid #30363d; border-radius: 4px; padding: 2px 6px; font-size: 11px; }")
        self.table_system.setCellWidget(1, 1, self.combo_sistema_y)
        
        # R0 readonly items (will be updated by main_window)
        self.txt_r0_x = _create_readonly_item("8")
        self.txt_r0_x.setForeground(QBrush(QColor("#f0883e")))
        self.txt_r0_x.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        self.table_system.setItem(0, 2, self.txt_r0_x)
        
        self.txt_r0_y = _create_readonly_item("8")
        self.txt_r0_y.setForeground(QBrush(QColor("#f0883e")))
        self.txt_r0_y.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        self.table_system.setItem(1, 2, self.txt_r0_y)
        
        l_layout.addWidget(self.table_system)

        # Section: Resumen de Reducción Sísmica
        lbl_summary = QLabel("RESUMEN DE REDUCCIÓN SÍSMICA")
        lbl_summary.setStyleSheet("color: #3fb950; font-weight: bold; font-size: 12px; padding: 8px 0 4px 0;")
        l_layout.addWidget(lbl_summary)
        
        self.table_summary = QTableWidget(2, 6)
        self.table_summary.setStyleSheet(SUMMARY_TABLE_STYLE)
        self.table_summary.setHorizontalHeaderLabels(["Dir", "R₀", "Ia", "Ip", "R", "Sa/g"])
        self.table_summary.verticalHeader().setVisible(False)
        self.table_summary.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table_summary.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table_summary.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        
        self.table_summary.verticalHeader().setDefaultSectionSize(32)
        self.table_summary.setMinimumHeight(104)
        self.table_summary.setMaximumHeight(112)
        self.table_summary.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        # Column widths
        s_header = self.table_summary.horizontalHeader()
        for col in range(6):
            s_header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        
        # Init with defaults
        self.table_summary.setItem(0, 0, _create_readonly_item("X-X"))
        self.table_summary.setItem(1, 0, _create_readonly_item("Y-Y"))
        for row in range(2):
            for col in range(1, 6):
                self.table_summary.setItem(row, col, _create_readonly_item("—"))
        
        l_layout.addWidget(self.table_summary)
        
        l_layout.addStretch()
        
        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        
        self.btn_graficar = QPushButton("🔄  ACTUALIZAR ESPECTRO")
        self.btn_graficar.setObjectName("btn_primary")
        self.btn_graficar.setMinimumHeight(38)
        self.btn_graficar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_layout.addWidget(self.btn_graficar)
        
        self.btn_export_txt = QPushButton("💾  EXPORTAR TXT")
        self.btn_export_txt.setObjectName("btn_secondary")
        self.btn_export_txt.setMinimumHeight(38)
        self.btn_export_txt.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_layout.addWidget(self.btn_export_txt)
        
        l_layout.addLayout(btn_layout)

        # --- RIGHT: GRAPH CONTAINER ---
        self.right_panel = QWidget()
        self.right_layout = QVBoxLayout(self.right_panel)
        self.right_layout.setContentsMargins(6, 6, 6, 6)

        self.splitter.addWidget(self.left_panel)
        self.splitter.addWidget(self.right_panel)
        self.splitter.setSizes([460, 740])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        
        self.layout_main.addWidget(self.splitter)

    def update_summary_table(self, r0_x, r0_y, ia_x, ia_y, ip_x, ip_y, rx, ry, sa_x=None, sa_y=None):
        """Update the summary table with computed values."""
        data = [
            [r0_x, ia_x, ip_x, rx, sa_x],
            [r0_y, ia_y, ip_y, ry, sa_y],
        ]
        colors = {
            "green": QColor("#3fb950"),
            "yellow": QColor("#d29922"),
            "red": QColor("#f85149"),
            "normal": QColor("#e6edf3"),
        }
        
        for row, vals in enumerate(data):
            for col, v in enumerate(vals):
                idx = col + 1
                if v is not None:
                    item = _create_readonly_item(f"{v:.2f}")
                else:
                    item = _create_readonly_item("—")
                
                # Color code R column (index 4)
                if idx == 4 and v is not None:
                    if v >= 6:
                        item.setForeground(QBrush(colors["green"]))
                    elif v >= 3:
                        item.setForeground(QBrush(colors["yellow"]))
                    else:
                        item.setForeground(QBrush(colors["red"]))
                    item.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
                
                self.table_summary.setItem(row, idx, item)


# ══════════════════════════════════════════════════════════════
# IRREGULARITIES TABLE STYLES
# ══════════════════════════════════════════════════════════════

IRREG_TAB_STYLE = """
    QTabWidget::pane {
        border: 1px solid #21262d;
        border-radius: 0 0 8px 8px;
        background: #0d1117;
        top: -1px;
    }
    QTabBar::tab {
        background: #161b22;
        color: #8b949e;
        border: 1px solid #21262d;
        border-bottom: none;
        padding: 7px 14px;
        font-weight: bold;
        font-size: 11px;
        min-width: 120px;
    }
    QTabBar::tab:selected {
        background: #0d1117;
        color: #58a6ff;
        border-bottom: 2px solid #58a6ff;
    }
    QTabBar::tab:hover:!selected {
        background: #1f2428;
        color: #e6edf3;
    }
"""

IRREG_CHECK_STYLE = """
    QCheckBox {
        spacing: 4px;
        color: #c9d1d9;
        background: transparent;
    }
    QCheckBox::indicator {
        width: 17px;
        height: 17px;
        border-radius: 3px;
        border: 1px solid #6e7681;
        background: #0d1117;
    }
    QCheckBox::indicator:checked {
        background: #238636;
        border-color: #3fb950;
        image: url(""" + CHECK_ICON_URL + """);
    }
    QCheckBox::indicator:hover {
        border-color: #58a6ff;
    }
"""

RESULT_BANNER_STYLE = """
    QFrame#results_banner {
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 #0d1117, stop:1 #161b22);
        border: 1px solid #21262d;
        border-radius: 6px;
        padding: 8px;
    }
"""


class IrregularitiesPage(PageBase):
    """
    Pagina 3: Irregularidades.
    Layout: Splitter [Left(Tabs + Banner + Buttons) | Right(Spectrum Canvas)]
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        
        # Splitter principal horizontal
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet("QSplitter::handle { background-color: #30363d; }")
        
        # --- LEFT PANEL: Tabs + Banner + Buttons ---
        self.left_panel = QWidget()
        container = QVBoxLayout(self.left_panel)
        container.setContentsMargins(12, 8, 12, 8)
        container.setSpacing(8)
        
        # Tabs: Altura / Planta
        self.tab_widget = QTabWidget()
        self.tab_widget.setStyleSheet(IRREG_TAB_STYLE)
        self.tab_widget.setObjectName("irreg_tabs")
        
        # Tab 1: Altura
        tab_altura = QWidget()
        lay_a = QVBoxLayout(tab_altura)
        lay_a.setContentsMargins(8, 8, 8, 8)
        lay_a.setSpacing(4)
        
        self.table_ia = QTableWidget(0, 4)
        self.table_ia.setStyleSheet(COMPACT_TABLE_STYLE)
        self.table_ia.setHorizontalHeaderLabels(["Irregularidad", "Factor", "Dir X", "Dir Y"])
        self.table_ia.verticalHeader().setVisible(False)
        self.table_ia.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table_ia.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table_ia.verticalHeader().setDefaultSectionSize(32)
        
        h_ia = self.table_ia.horizontalHeader()
        h_ia.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h_ia.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        h_ia.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        h_ia.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_ia.setColumnWidth(1, 65)
        self.table_ia.setColumnWidth(2, 65)
        self.table_ia.setColumnWidth(3, 65)
        
        lay_a.addWidget(self.table_ia)
        self.tab_widget.addTab(tab_altura, "Irregularidades en Altura (Ia)")
        
        # Tab 2: Planta
        tab_planta = QWidget()
        lay_p = QVBoxLayout(tab_planta)
        lay_p.setContentsMargins(8, 8, 8, 8)
        lay_p.setSpacing(4)
        
        self.table_ip = QTableWidget(0, 4)
        self.table_ip.setStyleSheet(COMPACT_TABLE_STYLE)
        self.table_ip.setHorizontalHeaderLabels(["Irregularidad", "Factor", "Dir X", "Dir Y"])
        self.table_ip.verticalHeader().setVisible(False)
        self.table_ip.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table_ip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table_ip.verticalHeader().setDefaultSectionSize(32)
        
        h_ip = self.table_ip.horizontalHeader()
        h_ip.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        h_ip.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        h_ip.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        h_ip.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_ip.setColumnWidth(1, 65)
        self.table_ip.setColumnWidth(2, 65)
        self.table_ip.setColumnWidth(3, 65)
        
        lay_p.addWidget(self.table_ip)
        self.tab_widget.addTab(tab_planta, "Irregularidades en Planta (Ip)")
        
        container.addWidget(self.tab_widget, 1)
        
        # Results banner (compact 2-row layout so graph pane keeps generous width)
        self.results_banner = QFrame()
        self.results_banner.setObjectName("results_banner")
        self.results_banner.setStyleSheet(RESULT_BANNER_STYLE)
        self.results_banner.setMinimumHeight(64)
        
        banner_vbox = QVBoxLayout(self.results_banner)
        banner_vbox.setContentsMargins(12, 4, 12, 4)
        banner_vbox.setSpacing(2)

        row_factors = QHBoxLayout()
        row_factors.setSpacing(14)
        row_r = QHBoxLayout()
        row_r.setSpacing(20)
        
        # Result labels
        self.lbl_ia_x = QLabel("Ia_x: 1.00")
        self.lbl_ia_y = QLabel("Ia_y: 1.00")
        self.lbl_ip_x = QLabel("Ip_x: 1.00")
        self.lbl_ip_y = QLabel("Ip_y: 1.00")
        self.lbl_rx = QLabel("Rx: 8.00")
        self.lbl_ry = QLabel("Ry: 8.00")
        
        result_style = "color: #e6edf3; font-weight: bold; font-size: 12px; font-family: 'Consolas';"
        accent_style = "color: #58a6ff; font-weight: bold; font-size: 13px; font-family: 'Consolas';"
        
        for lbl in [self.lbl_ia_x, self.lbl_ia_y, self.lbl_ip_x, self.lbl_ip_y]:
            lbl.setStyleSheet(result_style)
            row_factors.addWidget(lbl)
        row_factors.addStretch()
        
        for lbl in [self.lbl_rx, self.lbl_ry]:
            lbl.setStyleSheet(accent_style)
            row_r.addWidget(lbl)
        row_r.addStretch()

        banner_vbox.addLayout(row_factors)
        banner_vbox.addLayout(row_r)
        self.lbl_art_24_3 = QLabel()
        self.lbl_art_24_3.setWordWrap(True)
        self.lbl_art_24_3.setStyleSheet("color: #d29922; font-size: 11px;")
        self.lbl_art_24_3.hide()
        banner_vbox.addWidget(self.lbl_art_24_3)
        container.addWidget(self.results_banner)
        
        # Action buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        
        self.btn_recalc = QPushButton("🔄  RECALCULAR ESPECTRO")
        self.btn_recalc.setObjectName("btn_primary")
        self.btn_recalc.setMinimumHeight(38)
        self.btn_recalc.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_layout.addWidget(self.btn_recalc)
        
        self.btn_export_txt = QPushButton("💾  EXPORTAR TXT ETABS")
        self.btn_export_txt.setObjectName("btn_secondary")
        self.btn_export_txt.setMinimumHeight(38)
        self.btn_export_txt.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_layout.addWidget(self.btn_export_txt)
        
        container.addLayout(btn_layout)
        
        # --- RIGHT PANEL: Spectrum Graph Container ---
        self.right_panel = QWidget()
        self.right_layout = QVBoxLayout(self.right_panel)
        self.right_layout.setContentsMargins(6, 6, 6, 6)
        
        # Assemble splitter
        self.splitter.addWidget(self.left_panel)
        self.splitter.addWidget(self.right_panel)
        self.splitter.setSizes([560, 620])
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        
        self.layout_main.addWidget(self.splitter)
        
        # Data collections (backward compatible)
        self.checks_ia = []
        self.checks_ip = []
        # Keep layout refs for backward compat with _populate_irregularities_matrix
        self.layout_ia = None
        self.layout_ip = None

    def add_row(self, table_type, row_idx, name, value, tipo, collection):
        """Add a row to the appropriate table. table_type = 'ia' or 'ip'."""
        table = self.table_ia if table_type == 'ia' else self.table_ip
        
        row = table.rowCount()
        table.insertRow(row)
        
        # Col 0: Name
        item_name = _create_readonly_item(name, align_center=False)
        item_name.setForeground(QBrush(QColor("#e6edf3")))
        table.setItem(row, 0, item_name)
        
        # Col 1: Factor value
        item_val = _create_readonly_item(str(value))
        item_val.setForeground(QBrush(QColor("#f0883e")))
        item_val.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
        table.setItem(row, 1, item_val)
        
        # Col 2-3: Direction checkboxes
        if tipo == "por_dir":
            cb_x = QCheckBox()
            cb_x.setStyleSheet(IRREG_CHECK_STYLE)
            container_x = QWidget()
            lx = QHBoxLayout(container_x)
            lx.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lx.setContentsMargins(0, 0, 0, 0)
            lx.addWidget(cb_x)
            table.setCellWidget(row, 2, container_x)
            
            cb_y = QCheckBox()
            cb_y.setStyleSheet(IRREG_CHECK_STYLE)
            container_y = QWidget()
            ly = QHBoxLayout(container_y)
            ly.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ly.setContentsMargins(0, 0, 0, 0)
            ly.addWidget(cb_y)
            table.setCellWidget(row, 3, container_y)
            
            collection.append((value, "por_dir", cb_x, cb_y))
        else:
            cb_ambas = QCheckBox("AMBAS")
            cb_ambas.setStyleSheet(IRREG_CHECK_STYLE)
            container_a = QWidget()
            la = QHBoxLayout(container_a)
            la.setAlignment(Qt.AlignmentFlag.AlignCenter)
            la.setContentsMargins(0, 0, 0, 0)
            la.addWidget(cb_ambas)
            table.setCellWidget(row, 2, container_a)
            # Span col 2+3 visually (set empty col 3)
            table.setSpan(row, 2, 1, 2)
            
            collection.append((value, "ambas", cb_ambas, None))
    
    def update_results(self, ia_x, ia_y, ip_x, ip_y, rx, ry, marcados=None):
        """
        Update the result banner labels. `marcados` son los factores por dirección según las
        casillas: si difieren, se explica por qué rige el mismo valor en X e Y.
        """
        partes = []
        if marcados is not None:
            mia_x, mia_y, mip_x, mip_y = marcados
            for nombre, x, y in (("Ia", mia_x, mia_y), ("Ip", mip_x, mip_y)):
                if x != y:
                    partes.append(f"{nombre}: X = {x:.2f}, Y = {y:.2f} → rige {min(x, y):.2f} en ambas")
        self.lbl_art_24_3.setText(
            "; ".join(partes) + " (E.030 Art. 24.3: menor valor de las dos direcciones)."
        )
        self.lbl_art_24_3.setVisible(bool(partes))
        self.lbl_ia_x.setText(f"Ia_x: {ia_x:.2f}")
        self.lbl_ia_y.setText(f"Ia_y: {ia_y:.2f}")
        self.lbl_ip_x.setText(f"Ip_x: {ip_x:.2f}")
        self.lbl_ip_y.setText(f"Ip_y: {ip_y:.2f}")
        self.lbl_rx.setText(f"Rx: {rx:.2f}")
        self.lbl_ry.setText(f"Ry: {ry:.2f}")
        
        # Color code R values
        for lbl, val in [(self.lbl_rx, rx), (self.lbl_ry, ry)]:
            color = "#3fb950" if val >= 6 else "#d29922" if val >= 3 else "#f85149"
            lbl.setStyleSheet(f"color: {color}; font-weight: bold; font-size: 13px; font-family: 'Consolas';")



class EtabsPage(PageBase):
    """
    Pagina 4: ETABS Audit.
    Layout: Splitter [ControlPanel (Narrow) | Dashboard (Wide)]
    Dashboard: VSplit [Graph (30%) | Table (Full Width)]
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet("QSplitter::handle { background-color: #30363d; }")

        # --- LEFT: CONTROL PANEL (scrollable, scoped stylesheet!) ---
        ctrl_scroll = QScrollArea()
        ctrl_scroll.setWidgetResizable(True)
        ctrl_scroll.setFrameShape(QFrame.Shape.NoFrame)
        ctrl_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ctrl_scroll.setMinimumWidth(270)
        ctrl_scroll.setMaximumWidth(340)

        panel_ctrl = QFrame()
        panel_ctrl.setObjectName("etabs_ctrl_panel")
        panel_ctrl.setStyleSheet("QFrame#etabs_ctrl_panel { background-color: #0d1117; }")
        l_layout = QVBoxLayout(panel_ctrl)
        l_layout.setContentsMargins(12, 12, 12, 12)
        l_layout.setSpacing(10)

        # 1. Connection
        l_layout.addWidget(SectionHeader("Conexión"))
        self.btn_connect = QPushButton("🔗  Conectar ETABS")
        self.btn_connect.setObjectName("btn_purple")
        self.btn_connect.setMinimumHeight(40)
        self.btn_connect.setCursor(Qt.CursorShape.PointingHandCursor)
        l_layout.addWidget(self.btn_connect)
        
        self.badge_status = StatusBadge("disconnected")
        l_layout.addWidget(self.badge_status)
        
        # 2. Cargas
        l_layout.addSpacing(4)
        l_layout.addWidget(SectionHeader("Cargas"))
        self.combo_peso = _compact_combo(QComboBox(), 12); self.combo_peso.setPlaceholderText("Peso Sísmico")
        self.combo_sx = _compact_combo(QComboBox(), 12); self.combo_sx.setPlaceholderText("Sismo X")
        self.combo_sy = _compact_combo(QComboBox(), 12); self.combo_sy.setPlaceholderText("Sismo Y")
        l_layout.addWidget(QLabel("Masa/Peso:"))
        l_layout.addWidget(self.combo_peso)
        l_layout.addWidget(QLabel("Sismo X:"))
        l_layout.addWidget(self.combo_sx)
        l_layout.addWidget(QLabel("Sismo Y:"))
        l_layout.addWidget(self.combo_sy)

        # 2b. Cargas de Derivas
        l_layout.addSpacing(4)
        l_layout.addWidget(SectionHeader("Cargas de Derivas"))
        self.combo_deriva_x = _compact_combo(QComboBox(), 12); self.combo_deriva_x.setPlaceholderText("Caso de Deriva X")
        self.combo_deriva_y = _compact_combo(QComboBox(), 12); self.combo_deriva_y.setPlaceholderText("Caso de Deriva Y")
        l_layout.addWidget(QLabel("Deriva X:"))
        l_layout.addWidget(self.combo_deriva_x)
        l_layout.addWidget(QLabel("Deriva Y:"))
        l_layout.addWidget(self.combo_deriva_y)

        # Factor de deriva: texto corto para no ensanchar el panel
        l_layout.addWidget(QLabel("Factor de deriva:"))
        self.combo_factor_deriva = _compact_combo(QComboBox(), 12)
        self.combo_factor_deriva.addItems([
            "Automático (E.030)",
            "1.0 (ya amplificado)",
            "0.75·R (regular)",
            "0.85·R (irregular)",
        ])
        self.combo_factor_deriva.setToolTip(
            "Factor que multiplica la deriva de ETABS (E.030 Art. 50).\n"
            "• Automático: 0.75·R (regular) o 0.85·R (irregular). En combinaciones lee su\n"
            "  factor de escala y completa lo que falte.\n"
            "• Use 1.0 si el caso elegido ya incluye 0.75R/0.85R (p. ej. 'DERIVA XX')."
        )
        l_layout.addWidget(self.combo_factor_deriva)

        # Cualquier caso o combinación: los selectores aceptan también nombres escritos a mano
        for cb in (self.combo_peso, self.combo_sx, self.combo_sy,
                   self.combo_deriva_x, self.combo_deriva_y):
            cb.setEditable(True)
            cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)

        # 3. Material (for drift limits — single source of truth from normativa_e030)
        l_layout.addSpacing(4)
        l_layout.addWidget(SectionHeader("Material"))
        self.combo_material = _compact_combo(QComboBox(), 12)
        self.combo_material.addItems(list(DRIFT_LIMITS.keys()))
        l_layout.addWidget(self.combo_material)

        # 4. Actions
        l_layout.addStretch()
        ctrl_scroll.setWidget(panel_ctrl)

        ctrl_wrapper = QWidget()
        ctrl_wrapper.setMinimumWidth(270)
        ctrl_wrapper.setMaximumWidth(340)
        cw_layout = QVBoxLayout(ctrl_wrapper)
        cw_layout.setContentsMargins(0, 0, 0, 0)
        cw_layout.setSpacing(0)
        cw_layout.addWidget(ctrl_scroll, 1)

        verify_bar = QFrame()
        verify_bar.setObjectName("etabs_verify_bar")
        verify_bar.setStyleSheet(
            "QFrame#etabs_verify_bar { background-color: #0d1117; border-top: 1px solid #21262d; }"
        )
        vb_layout = QVBoxLayout(verify_bar)
        vb_layout.setContentsMargins(12, 10, 12, 10)
        self.btn_verify = QPushButton("▶  VERIFICAR TODO")
        self.btn_verify.setObjectName("btn_primary")
        self.btn_verify.setMinimumHeight(46)
        self.btn_verify.setCursor(Qt.CursorShape.PointingHandCursor)
        vb_layout.addWidget(self.btn_verify)
        cw_layout.addWidget(verify_bar, 0)

        # --- RIGHT: DASHBOARD ---
        panel_dash = QWidget()
        r_layout = QVBoxLayout(panel_dash)
        r_layout.setContentsMargins(0, 0, 0, 0)
        r_layout.setSpacing(0)

        # Context Graph (Top 30%) - Placeholder
        self.ctx_graph_container = QFrame()
        self.ctx_graph_container.setFrameShape(QFrame.Shape.StyledPanel)
        self.ctx_graph_container.setStyleSheet("background-color: #010409;")
        self.ctx_graph_layout = QVBoxLayout(self.ctx_graph_container)
        self.ctx_graph_layout.setContentsMargins(0, 0, 0, 0)
        # Canvas will be injected by MainWindow
        self.ctx_canvas = None
        self.ctx_placeholder = QLabel("Gráfico Contextual (Seleccione una tabla)")
        self.ctx_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ctx_placeholder.setStyleSheet("color: #30363d; font-size: 16px; font-weight: bold;")
        self.ctx_graph_layout.addWidget(self.ctx_placeholder)

        # Category Tabs (Bottom 70%) — nested tabs system
        self.tabs_categories = QTabWidget()
        self.tabs_categories.setObjectName("category_tabs")
        self.tabs_categories.setUsesScrollButtons(True)
        self.tabs_categories.setElideMode(Qt.TextElideMode.ElideNone)

        # Create category sub-tab widgets
        self.sub_tabs = {}  # category_name -> QTabWidget
        self._sub_tab_keys = {}  # category_name -> [list of tab key strings]
        self._active_result_key = None  # current active tab key string

        # Backward compat: keep tabs_results pointing to categories
        self.tabs_results = self.tabs_categories

        # Splitter Vertical for Dashboard
        self.dash_splitter = QSplitter(Qt.Orientation.Vertical)
        self.dash_splitter.setHandleWidth(1)
        self.dash_splitter.addWidget(self.ctx_graph_container)
        self.dash_splitter.addWidget(self.tabs_categories)
        self.dash_splitter.setSizes([300, 700]) # 30% / 70% approx
        
        r_layout.addWidget(self.dash_splitter)

        # Hide graph when "Análisis Modal" category is active
        self.tabs_categories.currentChanged.connect(self._on_category_tab_changed)

        self.splitter.addWidget(ctrl_wrapper)
        self.splitter.addWidget(panel_dash)
        self.splitter.setSizes([300, 920])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setCollapsible(0, False)

        self.layout_main.addWidget(self.splitter)

    # Signal emitted when active sub-tab changes (emits string key)
    active_result_changed = pyqtSignal(str)

    def create_category(self, category_name, icon=""):
        """Create a category tab containing a sub-tab QTabWidget. Returns the sub-tab widget."""
        sub_tabs = QTabWidget()
        sub_tabs.setObjectName("results_tabs")
        sub_tabs.setUsesScrollButtons(True)
        sub_tabs.setElideMode(Qt.TextElideMode.ElideNone)

        label = f"{icon}  {category_name}" if icon else category_name
        self.tabs_categories.addTab(sub_tabs, label)
        self.sub_tabs[category_name] = sub_tabs
        self._sub_tab_keys[category_name] = []

        # Connect sub-tab change to emit active_result_changed
        sub_tabs.currentChanged.connect(
            lambda idx, cat=category_name: self._on_sub_tab_changed(cat, idx)
        )
        return sub_tabs

    def _on_sub_tab_changed(self, category_name, sub_index):
        """Emit active_result_changed with the string key of the new sub-tab."""
        keys = self._sub_tab_keys.get(category_name, [])
        if 0 <= sub_index < len(keys):
            self._active_result_key = keys[sub_index]
            self.active_result_changed.emit(self._active_result_key)

    def _on_category_changed(self, cat_index):
        """When the user switches category tab, emit for the active sub-tab within it."""
        cat_names = list(self.sub_tabs.keys())
        if 0 <= cat_index < len(cat_names):
            cat_name = cat_names[cat_index]
            sub_widget = self.sub_tabs[cat_name]
            self._on_sub_tab_changed(cat_name, sub_widget.currentIndex())

    def _on_category_tab_changed(self, cat_index):
        """Hide graph container for categories that don't need it (e.g. Modal)."""
        cat_names = list(self.sub_tabs.keys())
        if 0 <= cat_index < len(cat_names):
            cat_name = cat_names[cat_index]
            # Hide the graph for "Análisis Modal" — table uses full space
            if "Modal" in cat_name:
                self.ctx_graph_container.hide()
            else:
                self.ctx_graph_container.show()
        # Also emit sub-tab changed
        self._on_category_changed(cat_index)

    def get_active_result_key(self):
        """Return the string key of the currently active sub-tab."""
        return self._active_result_key

    def create_result_tab(self, target_sub_tabs, name, description):
        """Create a result sub-tab inside the given sub-tab widget.
        
        Args:
            target_sub_tabs: QTabWidget (from create_category) to add the tab to
            name: display name and string key for this tab
            description: info banner text
        """
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8,8,8,8)
        
        if description:
            lay.addWidget(InfoBanner(description))
            
        lbl_state = QLabel("Pendiente...")
        lbl_state.setObjectName("result_neutral")
        lbl_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lbl_state)
        
        table = QTableWidget()
        table.setAlternatingRowColors(True)
        lay.addWidget(table)
        
        target_sub_tabs.addTab(page, name)

        # Register the key in the correct category
        for cat_name, st in self.sub_tabs.items():
            if st is target_sub_tabs:
                self._sub_tab_keys[cat_name].append(name)
                if self._active_result_key is None:
                    self._active_result_key = name
                break

        return {"widget": page, "table": table, "lbl_state": lbl_state}


from gui.report_page import ReportPage  # Rediseñado: Editor de Portada + Previsualizador + Trazabilidad


