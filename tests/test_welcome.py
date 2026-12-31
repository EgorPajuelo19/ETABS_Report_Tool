"""
test_welcome.py
Pantalla de bienvenida y arranque de la aplicación.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QDialog, QLabel

import gui.welcome_dialog as wd


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_muestra_nombre_autor_e_imagenes(app):
    dlg = wd.WelcomeDialog()
    labels = dlg.findChildren(QLabel)
    texto = " ".join(lbl.text() for lbl in labels)
    assert "ETABS REPORT TOOL" in texto and "EGOR LELIS PAJUELO SOLIS" in texto
    assert "Bachiller en Ingeniería Civil" in texto
    assert all(url in texto for _name, url in wd.LINKS)
    assert sum(not lbl.pixmap().isNull() for lbl in labels) == 2  # logo y foto
    assert not QIcon(wd.LOGO_PATH).isNull()


def test_sin_imagenes_muestra_texto(app, monkeypatch):
    monkeypatch.setattr(wd, "LOGO_PATH", "no_existe.png")
    dlg = wd.WelcomeDialog()
    assert "LOGO" in [lbl.text() for lbl in dlg.findChildren(QLabel)]


def test_boton_inicia_y_esc_cancela(app):
    dlg = wd.WelcomeDialog()
    dlg.btn_continue.click()
    assert dlg.result() == QDialog.DialogCode.Accepted
    dlg = wd.WelcomeDialog()
    dlg.reject()
    assert dlg.result() == QDialog.DialogCode.Rejected


@pytest.mark.parametrize("respuesta,abre", [(QDialog.DialogCode.Accepted, True), (QDialog.DialogCode.Rejected, False)])
def test_la_ventana_principal_solo_abre_al_iniciar(app, monkeypatch, respuesta, abre):
    import main
    abiertas = []

    class FakeApp:
        def __init__(self, _argv): pass
        def __getattr__(self, _name): return lambda *a: 0

    class FakeWindow:
        def show(self): abiertas.append(self)

    monkeypatch.setattr(main, "QApplication", FakeApp)
    monkeypatch.setattr(main, "MainWindow", FakeWindow)
    monkeypatch.setattr(main.WelcomeDialog, "exec", lambda self: respuesta)
    with pytest.raises(SystemExit) as salida:
        main.main()
    assert salida.value.code == 0 and bool(abiertas) is abre
