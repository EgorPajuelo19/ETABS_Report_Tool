"""
# spectrum_export_dialog.py
Opciones para exportar el espectro a ETABS: en fracción de g o multiplicado por g.
"""
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout,
)

from utils.exportador import G_POR_UNIDAD, factores_escala_etabs


class SpectrumExportDialog(QDialog):
    def __init__(self, multiplicar_g: bool, unidad: str, parent=None, unidad_anterior: str = ""):
        super().__init__(parent)
        self._unidad_anterior = unidad_anterior
        self.setWindowTitle("Exportar espectro para ETABS")
        self.setMinimumWidth(500)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        self.chk_g = QCheckBox("Multiplicar por g (Sa = Z·U·C·S/R · g)")
        self.chk_g.setChecked(multiplicar_g)
        lay.addWidget(self.chk_g)

        form = QFormLayout()
        self.combo_unidad = QComboBox()
        self.combo_unidad.addItems(G_POR_UNIDAD)
        self.combo_unidad.setCurrentText(unidad)
        form.addRow("Unidad de aceleración:", self.combo_unidad)
        lay.addLayout(form)

        self.lbl_factores = QLabel()
        self.lbl_factores.setWordWrap(True)
        self.lbl_factores.setStyleSheet(
            "background-color: #161b22; color: #e6edf3; border: 1px solid #30363d; "
            "border-radius: 6px; padding: 10px;"
        )
        lay.addWidget(self.lbl_factores)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Elegir archivo…")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self.chk_g.toggled.connect(self._refresh)
        self.combo_unidad.currentTextChanged.connect(self._refresh)
        self._refresh()

    def values(self):
        return self.chk_g.isChecked(), self.combo_unidad.currentText()

    def _refresh(self, *_):
        con_g, unidad = self.values()
        texto = scale_factor_help(con_g, unidad)
        if con_g and self._unidad_anterior and unidad != self._unidad_anterior:
            texto += (
                f"\n\n⚠ La exportación anterior fue en {self._unidad_anterior}. Si reemplaza esa función en "
                "ETABS, vuelva a escribir los Scale Factor: los actuales ya no sirven."
            )
        self.lbl_factores.setText(texto)
        self.adjustSize()


def scale_factor_help(multiplicar_g: bool, unidad: str) -> str:
    """Qué escribir en Load Case Data > Scale Factor para SX y SY."""
    f1, f2 = factores_escala_etabs(multiplicar_g, unidad)
    largo = unidad.split("/")[0]
    contenido = f"en {unidad} (ya incluye g)" if multiplicar_g else "en fracción de g"
    return (
        f"Archivo {contenido}. Scale Factor en ETABS:\n"
        f"   SX:  U1 → {f1:.6g}   (espectro X)     U2 → {f2:.6g}   (espectro Y)\n"
        f"   SY:  U2 → {f1:.6g}   (espectro Y)     U1 → {f2:.6g}   (espectro X)\n"
        f"Escríbalos con las unidades de ETABS en {largo}: el Scale Factor cambia con las unidades."
    )
