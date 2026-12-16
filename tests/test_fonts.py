"""Schriften der Oberfläche: Hanken Grotesk, Rollen an EINER Stelle (qt_app/fonts.py)."""
import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtGui, QtWidgets  # noqa: E402

from qt_app import fonts  # noqa: E402


def _app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_all_five_files_load():
    _app()
    assert fonts.load_fonts() is True


def test_every_role_resolves_to_hanken_grotesk_with_the_right_weight():
    _app()
    fonts.load_fonts()
    for role, (size, weight, _sp, _ln) in fonts.ROLES.items():
        f = fonts.font(role)
        info = QtGui.QFontInfo(f)
        assert info.family() == fonts.FAMILY, role
        assert f.pixelSize() == size, role
        assert int(f.weight()) == weight, role


def test_stylesheet_takes_sizes_from_roles_only():
    import inspect

    import qt_app.main_window as mw
    src = inspect.getsource(mw._base_style)
    for line in src.split("\n"):
        if re.search(r"font-size|font-weight", line) and "qss(" not in line:
            assert line.startswith("QWidget") or "boardflip" in line or "tone=" in line or "#search" in line, line
