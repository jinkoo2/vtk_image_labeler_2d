"""nnUNet dashboard participates in workspace save without its own dirty flag."""

from nnunet_client_manager import nnUNetDatasetManager


def test_nnunet_manager_has_no_dirty_state():
    manager = nnUNetDatasetManager(None, "nnUNet Dashboard")
    assert manager.modified() is False
    manager.reset_modified()
    manager.clear()
    manager.save_state({}, "")
    manager.load_state({}, "", {})
