import pytest
import vtk

from vtk_tools import (
    apply_display_orientation,
    view_center_world,
    view_to_world_point,
    world_to_view_vector,
)


def test_row_zero_is_shown_on_top_without_mirroring_x():
    camera = vtk.vtkCamera()
    apply_display_orientation(camera)
    matrix = camera.GetModelTransformMatrix()
    assert matrix.GetElement(0, 0) == 1.0
    assert matrix.GetElement(1, 1) == -1.0
    assert matrix.GetElement(2, 2) == 1.0


def test_camera_space_round_trips_to_image_world():
    renderer = vtk.vtkRenderer()
    camera = renderer.GetActiveCamera()
    apply_display_orientation(camera)
    # The camera looks at the mirrored location of image point (30, 40).
    camera.SetFocalPoint(30.0, -40.0, 0.0)
    camera.SetPosition(30.0, -40.0, 100.0)
    assert view_to_world_point(camera, camera.GetFocalPoint()) == pytest.approx([30.0, 40.0, 0.0])
    assert view_center_world(renderer) == pytest.approx([30.0, 40.0, 0.0])
    assert world_to_view_vector(camera, [2.0, 3.0, 0.0]) == pytest.approx([2.0, -3.0, 0.0])


def test_orientation_can_be_turned_off():
    camera = vtk.vtkCamera()
    apply_display_orientation(camera, row_zero_on_top=False)
    camera.SetFocalPoint(5.0, 6.0, 0.0)
    assert view_to_world_point(camera, camera.GetFocalPoint()) == pytest.approx([5.0, 6.0, 0.0])
