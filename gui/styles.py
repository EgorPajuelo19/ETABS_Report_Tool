"""
# styles.py
Premium Dark Design System – ETABS Report Tool v4.0
Full dark mode theme for reduced eye strain.
"""

import os

_ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
CHECK_ICON_URL = os.path.join(_ASSETS_DIR, "check_white.svg").replace("\\", "/")
CHEVRON_ICON_URL = os.path.join(_ASSETS_DIR, "chevron_down.svg").replace("\\", "/")

# ── Color Palette ──
COLORS = {
    "bg_dark":      "#0d1117",
    "bg_sidebar":   "#161b22",
    "bg_content":   "#0d1117",
    "bg_card":      "#161b22",
    "bg_hover":     "#21262d",
    "bg_input":     "#0d1117",
    "accent":       "#58a6ff",
    "accent_dark":  "#388bfd",
    "accent_light": "#79c0ff",
    "success":      "#3fb950",
    "success_dark": "#2ea043",
    "warning":      "#d29922",
    "warning_dark": "#bb8009",
    "danger":       "#f85149",
    "danger_dark":  "#da3633",
    "purple":       "#bc8cff",
    "purple_dark":  "#a371f7",
    "text_primary": "#e6edf3",
    "text_secondary":"#8b949e",
    "text_muted":   "#6e7681",
    "text_on_dark": "#e6edf3",
    "border":       "#30363d",
    "border_dark":  "#21262d",
    "divider":      "#21262d",
}

APP_STYLESHEET = """
/* ═══════════════════════════════════════════
   GLOBAL
   ═══════════════════════════════════════════ */
QMainWindow {
    background-color: #0d1117;
}

* {
    font-family: "Segoe UI", "Arial", sans-serif;
}

/* ═══════════════════════════════════════════
   HEADER BAR
   ═══════════════════════════════════════════ */
QFrame#header_bar {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #0d1117, stop:1 #161b22);
    border: none;
    border-bottom: 2px solid #58a6ff;
    min-height: 56px;
    max-height: 56px;
}

QLabel#header_title {
    color: #e6edf3;
    font-size: 15px;
    font-weight: bold;
    letter-spacing: 0.5px;
    background: transparent;
}

QLabel#header_subtitle {
    color: #8b949e;
    font-size: 10px;
    background: transparent;
}

QLabel#header_version {
    color: #58a6ff;
    font-size: 10px;
    font-weight: bold;
    background: transparent;
}

/* ═══════════════════════════════════════════
   MAIN TAB WIDGET (Vertical Side Tabs)
   ═══════════════════════════════════════════ */
QTabWidget#main_tabs::pane {
    border: none;
    background-color: #0d1117;
    border-radius: 0;
}

QTabWidget#main_tabs > QTabBar {
    background-color: #0d1117;
}

QTabBar#main_tab_bar {
    background-color: #0d1117;
}

QTabBar#main_tab_bar::tab {
    background-color: #0d1117;
    color: #6e7681;
    font-size: 10px;
    font-weight: 600;
    padding: 14px 16px;
    margin: 0px;
    border: none;
    border-left: 3px solid transparent;
    min-width: 140px;
    text-align: left;
    text-transform: uppercase;
    letter-spacing: 1px;
}

QTabBar#main_tab_bar::tab:hover {
    background-color: #161b22;
    color: #e6edf3;
}

QTabBar#main_tab_bar::tab:selected {
    background-color: #161b22;
    color: #e6edf3;
    border-left: 3px solid #58a6ff;
    font-weight: bold;
}

/* ═══════════════════════════════════════════
   CATEGORY TAB WIDGET (ETABS Grouped Tabs)
   ═══════════════════════════════════════════ */
QTabWidget#category_tabs::pane {
    border: 1px solid #30363d;
    border-radius: 0 0 8px 8px;
    background-color: #0d1117;
    padding: 2px;
}

QTabWidget#category_tabs > QTabBar::tab {
    font-size: 11px;
    font-weight: bold;
    padding: 8px 16px;
    margin-right: 2px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    background: #161b22;
    color: #8b949e;
    border: 1px solid #30363d;
    border-bottom: none;
    min-width: 140px;
}

QTabWidget#category_tabs > QTabBar::tab:selected {
    background: #1c2128;
    color: #e6edf3;
    border-bottom: 3px solid #a371f7;
}

QTabWidget#category_tabs > QTabBar::tab:hover:!selected {
    background: #21262d;
    color: #c9d1d9;
}

/* ═══════════════════════════════════════════
   SUB-TAB WIDGETS (ETABS Results)
   ═══════════════════════════════════════════ */
QTabWidget#results_tabs::pane {
    border: 1px solid #30363d;
    border-radius: 6px;
    background-color: #161b22;
    padding: 2px;
}

QTabWidget#results_tabs > QTabBar::tab {
    font-size: 10px;
    font-weight: 600;
    padding: 5px 8px;
    margin-right: 1px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    background: #21262d;
    color: #8b949e;
    border: 1px solid #30363d;
    border-bottom: none;
}

QTabWidget#results_tabs > QTabBar::tab:selected {
    background: #161b22;
    color: #e6edf3;
    border-bottom: 2px solid #58a6ff;
    font-weight: bold;
}

QTabWidget#results_tabs > QTabBar::tab:hover {
    background: #30363d;
    color: #e6edf3;
}

QTabBar QToolButton {
    background-color: #161b22;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 3px;
}

QTabBar QToolButton:hover {
    background-color: #21262d;
    border-color: #58a6ff;
}

/* ═══════════════════════════════════════════
   STYLED CARDS (replaces QGroupBox)
   ═══════════════════════════════════════════ */
QFrame#styled_card {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
    padding: 0px;
}

QFrame#styled_card:hover {
    border: 1px solid #58a6ff44;
}

QFrame#card_header {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #1c2128, stop:1 #161b22);
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    border-bottom: 1px solid #30363d;
    padding: 10px 14px;
    min-height: 32px;
}

QLabel#card_title {
    color: #e6edf3;
    font-size: 12px;
    font-weight: bold;
    background: transparent;
}

QLabel#card_icon {
    font-size: 16px;
    background: transparent;
    min-width: 20px;
    max-width: 20px;
}

/* ═══════════════════════════════════════════
   LABELS
   ═══════════════════════════════════════════ */
QLabel {
    color: #c9d1d9;
    font-size: 11px;
    background-color: transparent;
}

QLabel#section_header {
    color: #e6edf3;
    font-size: 13px;
    font-weight: bold;
    padding-bottom: 4px;
    border-bottom: 2px solid #58a6ff;
    background: transparent;
}

QLabel#value_display {
    color: #e6edf3;
    font-size: 12px;
    font-weight: bold;
    font-family: "Cascadia Code", "Consolas", monospace;
    background: transparent;
}

QLabel#accent_value {
    color: #58a6ff;
    font-size: 18px;
    font-weight: bold;
    font-family: "Cascadia Code", "Consolas", monospace;
    background: transparent;
}

/* ═══════════════════════════════════════════
   FORM INPUTS
   ═══════════════════════════════════════════ */
QComboBox {
    padding: 6px 10px;
    border: 1px solid #30363d;
    border-radius: 6px;
    background-color: #0d1117;
    color: #e6edf3;
    font-size: 11px;
    min-height: 20px;
    selection-background-color: #388bfd;
}

QComboBox:hover {
    border-color: #58a6ff;
}

QComboBox:focus {
    border-color: #58a6ff;
    border-width: 2px;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border-left: 1px solid #30363d;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    background-color: #161b22;
}

QComboBox::down-arrow {
    image: url(""" + CHEVRON_ICON_URL + """);
    width: 12px;
    height: 12px;
}

QComboBox QAbstractItemView {
    background-color: #161b22;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 4px;
    padding: 4px;
    selection-background-color: #388bfd;
    selection-color: #ffffff;
}

QLineEdit {
    padding: 6px 10px;
    border: 1px solid #30363d;
    border-radius: 6px;
    background-color: #0d1117;
    color: #e6edf3;
    font-size: 11px;
    min-height: 20px;
}

QLineEdit:hover {
    border-color: #58a6ff;
}

QLineEdit:focus {
    border-color: #58a6ff;
    border-width: 2px;
}

QLineEdit[readOnly="true"] {
    background-color: #161b22;
    color: #79c0ff;
    font-weight: bold;
    font-family: "Cascadia Code", "Consolas", monospace;
    border: 1px solid #30363d;
}

/* ═══════════════════════════════════════════
   CHECKBOXES
   ═══════════════════════════════════════════ */
QCheckBox {
    font-size: 11px;
    color: #c9d1d9;
    spacing: 6px;
    background-color: transparent;
}

QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border: 2px solid #6e7681;
    border-radius: 4px;
    background-color: #0d1117;
}

QCheckBox::indicator:hover {
    border-color: #58a6ff;
    background-color: #161b22;
}

QCheckBox::indicator:checked {
    border-color: #58a6ff;
    background-color: #1f6feb;
    image: url(""" + CHECK_ICON_URL + """);
}

QCheckBox::indicator:checked:hover {
    background-color: #388bfd;
    border-color: #79c0ff;
    image: url(""" + CHECK_ICON_URL + """);
}

/* ═══════════════════════════════════════════
   BUTTONS
   ═══════════════════════════════════════════ */
QPushButton {
    padding: 8px 16px;
    border-radius: 6px;
    font-weight: bold;
    font-size: 11px;
    border: 1px solid #484f58;
    min-height: 28px;
    background-color: #21262d;
    color: #e6edf3;
}

QPushButton:hover {
    background-color: #30363d;
    border-color: #8b949e;
}

QPushButton:pressed {
    background-color: #161b22;
}

QPushButton#btn_secondary {
    background-color: #21262d;
    color: #e6edf3;
    border: 1px solid #484f58;
    border-radius: 6px;
    padding: 8px 14px;
    font-weight: bold;
    font-size: 11px;
}
QPushButton#btn_secondary:hover {
    background-color: #30363d;
    border-color: #58a6ff;
}
QPushButton#btn_secondary:pressed {
    background-color: #161b22;
}

QPushButton#btn_primary {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #388bfd, stop:1 #1f6feb);
    color: white;
    font-size: 12px;
    border: 1px solid #58a6ff;
    border-radius: 6px;
}
QPushButton#btn_primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #58a6ff, stop:1 #388bfd);
    border-color: #79c0ff;
}
QPushButton#btn_primary:pressed {
    background: #1f6feb;
}

QPushButton#btn_success {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #3fb950, stop:1 #2ea043);
    color: white;
    font-size: 12px;
    border: 1px solid #56d364;
    border-radius: 6px;
}
QPushButton#btn_success:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #56d364, stop:1 #3fb950);
}
QPushButton#btn_success:pressed {
    background: #2ea043;
}

QPushButton#btn_danger {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #f85149, stop:1 #da3633);
    color: white;
    font-size: 12px;
    padding: 10px 18px;
    border: 1px solid #ff7b72;
    border-radius: 6px;
}
QPushButton#btn_danger:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ff7b72, stop:1 #f85149);
}
QPushButton#btn_danger:pressed {
    background: #da3633;
}

QPushButton#btn_purple {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #a371f7, stop:1 #8957e5);
    color: white;
    font-size: 12px;
    border: 1px solid #bc8cff;
    border-radius: 6px;
}
QPushButton#btn_purple:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #bc8cff, stop:1 #a371f7);
}
QPushButton#btn_purple:pressed {
    background: #8957e5;
}

QPushButton:disabled {
    background-color: #21262d;
    color: #484f58;
    border: 1px solid #30363d;
}

/* ═══════════════════════════════════════════
   TABLES
   ═══════════════════════════════════════════ */
QTableWidget {
    gridline-color: #30363d;
    font-size: 11px;
    background-color: #0d1117;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 6px;
    selection-background-color: #388bfd44;
    selection-color: #e6edf3;
}

QTableWidget::item {
    padding: 5px 8px;
    color: #e6edf3;
    border-bottom: 1px solid #21262d;
}

QTableWidget::item:selected {
    background-color: #388bfd44;
    color: #e6edf3;
}

QHeaderView::section {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #1c2128, stop:1 #161b22);
    color: #e6edf3;
    font-weight: bold;
    font-size: 10px;
    padding: 6px 8px;
    border: none;
    border-right: 1px solid #30363d;
    border-bottom: 2px solid #58a6ff;
}

QHeaderView::section:first {
    border-top-left-radius: 6px;
}

QHeaderView::section:last {
    border-top-right-radius: 6px;
    border-right: none;
}

QTableWidget QTableCornerButton::section {
    background-color: #161b22;
    border: none;
}

QAbstractScrollArea {
    background-color: #0d1117;
}

/* ═══════════════════════════════════════════
   SCROLL AREAS & SCROLL BARS
   ═══════════════════════════════════════════ */
QScrollArea {
    background-color: transparent;
    border: none;
}

QScrollArea > QWidget > QWidget {
    background-color: transparent;
}

QScrollBar:vertical {
    background: #0d1117;
    width: 8px;
    margin: 0;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #30363d;
    min-height: 30px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #484f58;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
    height: 0px;
}

QScrollBar:horizontal {
    background: #0d1117;
    height: 8px;
    margin: 0;
    border-radius: 4px;
}

QScrollBar::handle:horizontal {
    background: #30363d;
    min-width: 30px;
    border-radius: 4px;
}

QScrollBar::handle:horizontal:hover {
    background: #484f58;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
    width: 0px;
}

/* ═══════════════════════════════════════════
   LOG CONSOLE
   ═══════════════════════════════════════════ */
QTextEdit#log_console {
    background-color: #010409;
    color: #56d364;
    font-family: "Cascadia Code", "Consolas", "Courier New", monospace;
    font-size: 10px;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 8px;
    selection-background-color: #388bfd44;
}

/* ═══════════════════════════════════════════
   BOTTOM SUMMARY BAR
   ═══════════════════════════════════════════ */
QFrame#summary_bar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #161b22, stop:1 #0d1117);
    border: 1px solid #30363d;
    border-radius: 8px;
    min-height: 50px;
    max-height: 50px;
}

QLabel#summary_label {
    color: #8b949e;
    font-size: 10px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    background: transparent;
}

QLabel#summary_value {
    color: #e6edf3;
    font-size: 14px;
    font-weight: bold;
    font-family: "Cascadia Code", "Consolas", monospace;
    background: transparent;
}

QFrame#summary_divider {
    background-color: #30363d;
    max-width: 1px;
    min-width: 1px;
    margin: 6px 0px;
}

/* ═══════════════════════════════════════════
   STATUS BAR
   ═══════════════════════════════════════════ */
QStatusBar {
    background-color: #010409;
    color: #8b949e;
    font-size: 10px;
    border-top: 1px solid #30363d;
    min-height: 24px;
}

QStatusBar::item {
    border: none;
}

/* ═══════════════════════════════════════════
   GRAPH PANEL
   ═══════════════════════════════════════════ */
QFrame#graph_panel {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
}

/* ═══════════════════════════════════════════
   SPLITTER
   ═══════════════════════════════════════════ */
QSplitter::handle {
    background-color: #30363d;
    width: 2px;
}

QSplitter::handle:hover {
    background-color: #58a6ff;
}

/* ═══════════════════════════════════════════
   GROUP BOX (fallback)
   ═══════════════════════════════════════════ */
QGroupBox {
    font-weight: bold;
    font-size: 11px;
    border: 1px solid #30363d;
    border-radius: 8px;
    margin-top: 12px;
    padding: 16px 12px 8px 12px;
    background-color: #161b22;
    color: #e6edf3;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 8px;
    color: #e6edf3;
    background-color: #161b22;
    font-size: 11px;
}

/* ═══════════════════════════════════════════
   STATUS BADGES
   ═══════════════════════════════════════════ */
QLabel#badge_connected {
    background-color: #0d1117;
    color: #3fb950;
    border: 1px solid #238636;
    border-radius: 12px;
    padding: 4px 14px;
    font-weight: bold;
    font-size: 10px;
}

QLabel#badge_disconnected {
    background-color: #0d1117;
    color: #f85149;
    border: 1px solid #da3633;
    border-radius: 12px;
    padding: 4px 14px;
    font-weight: bold;
    font-size: 10px;
}

QLabel#badge_info {
    background-color: #0d1117;
    color: #58a6ff;
    border: 1px solid #388bfd;
    border-radius: 12px;
    padding: 4px 14px;
    font-weight: bold;
    font-size: 10px;
}

/* ═══════════════════════════════════════════
   RESULT STATUS LABELS
   ═══════════════════════════════════════════ */
QLabel#result_ok {
    background-color: #0d1117;
    color: #3fb950;
    border: 1px solid #238636;
    border-radius: 6px;
    padding: 8px 12px;
    font-weight: bold;
    font-size: 12px;
}

QLabel#result_warning {
    background-color: #0d1117;
    color: #d29922;
    border: 1px solid #bb8009;
    border-radius: 6px;
    padding: 8px 12px;
    font-weight: bold;
    font-size: 12px;
}

QLabel#result_irregular {
    background-color: #0d1117;
    color: #d29922;
    border: 1px solid #bb8009;
    border-radius: 6px;
    padding: 8px 12px;
    font-weight: bold;
    font-size: 12px;
}

QLabel#result_extreme {
    background-color: #0d1117;
    color: #f85149;
    border: 1px solid #da3633;
    border-radius: 6px;
    padding: 8px 12px;
    font-weight: bold;
    font-size: 12px;
}

QLabel#result_system {
    background-color: #0d1117;
    color: #58a6ff;
    border: 1px solid #388bfd;
    border-radius: 6px;
    padding: 8px 12px;
    font-weight: bold;
    font-size: 12px;
}

QLabel#result_neutral {
    background-color: #21262d;
    color: #8b949e;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 8px 12px;
    font-weight: bold;
    font-size: 11px;
}

QLabel#criteria_banner {
    background-color: #161b22;
    color: #58a6ff;
    border: 1px solid #30363d;
    border-left: 3px solid #58a6ff;
    border-radius: 4px;
    padding: 8px 12px;
    font-size: 10px;
    line-height: 1.4;
}

/* ═══════════════════════════════════════════
   TOOLTIP
   ═══════════════════════════════════════════ */
QToolTip {
    background-color: #1c2128;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 4px;
    padding: 6px 10px;
    font-size: 10px;
}

/* ═══════════════════════════════════════════
   CONTENT PANEL BACKGROUND
   ═══════════════════════════════════════════ */
QWidget#tab_content {
    background-color: #0d1117;
}
"""
