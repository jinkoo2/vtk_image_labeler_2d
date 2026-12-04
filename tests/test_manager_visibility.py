"""Manager panels stay hidden or shown across application launches."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication


def _flush(window):
    app = QApplication.instance()
    app.processEvents()
    window._finish_ui_restore()
    app.processEvents()


def test_hidden_manager_stays_hidden_on_next_launch(tmp_path):
    import vtkapp

    app = QApplication.instance() or QApplication([])
    vtkapp.settings = QSettings(str(tmp_path / "settings.conf"), QSettings.IniFormat)

    first = vtkapp.MainWindow()
    first.show()
    _flush(first)
    first._on_manager_toggle_triggered(first.point_list_dock_widget, False)
    first._on_manager_toggle_triggered(first.line_list_dock_widget, False)
    assert first.point_list_dock_widget.isHidden()
    assert first.line_list_dock_widget.isHidden()
    assert not first.segmentation_list_dock_widget.isHidden()
    first.close()
    app.processEvents()

    second = vtkapp.MainWindow()
    second.show()
    _flush(second)
    assert second.point_list_dock_widget.isHidden()
    assert second.line_list_dock_widget.isHidden()
    assert not second.segmentation_list_dock_widget.isHidden()
    assert not second.rect_list_dock_widget.isHidden()
    second.close()
    app.processEvents()


def test_shutdown_hide_signal_does_not_forget_open_managers(tmp_path):
    import vtkapp

    app = QApplication.instance() or QApplication([])
    vtkapp.settings = QSettings(str(tmp_path / "settings.conf"), QSettings.IniFormat)

    first = vtkapp.MainWindow()
    first.show()
    _flush(first)
    for action, dock in first._manager_visibility_actions:
        action.setChecked(True)
        action.triggered.emit(True)
    first.close()
    app.processEvents()

    second = vtkapp.MainWindow()
    second.show()
    _flush(second)
    for action, dock in second._manager_visibility_actions:
        assert not dock.isHidden()
        assert action.isChecked()
    second.close()
    app.processEvents()


def test_show_manager_opens_a_hidden_rect_list(tmp_path):
    import vtkapp

    app = QApplication.instance() or QApplication([])
    vtkapp.settings = QSettings(str(tmp_path / "settings.conf"), QSettings.IniFormat)

    window = vtkapp.MainWindow()
    window.show()
    _flush(window)
    window._on_manager_toggle_triggered(window.rect_list_dock_widget, False)
    assert window.rect_list_dock_widget.isHidden()

    window.show_manager(window.rect_list_manager)
    app.processEvents()
    assert not window.rect_list_dock_widget.isHidden()
    assert window.rect_list_dock_widget.isVisible()
    action = next(
        action
        for action, dock in window._manager_visibility_actions
        if dock is window.rect_list_dock_widget
    )
    assert action.isChecked()
    window.close()
    app.processEvents()
