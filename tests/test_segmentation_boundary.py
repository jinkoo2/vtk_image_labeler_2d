"""Segmentation layers draw an outline around labeled pixels."""

import vtk
from vtk.util import numpy_support

from vtk_segmentation_list_manager import (
    SegmentationListManager,
    create_segmentation_boundary_actor,
)


def _image(values):
    height = len(values)
    width = len(values[0])
    image = vtk.vtkImageData()
    image.SetDimensions(width, height, 1)
    image.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 1)
    array = numpy_support.vtk_to_numpy(image.GetPointData().GetScalars())
    for y, row in enumerate(values):
        for x, value in enumerate(row):
            array[y * width + x] = value
    return image


def test_boundary_traces_labeled_pixels_in_the_layer_color():
    image = _image(
        [
            [0, 0, 0, 0],
            [0, 1, 1, 0],
            [0, 1, 0, 0],
            [0, 0, 0, 0],
        ]
    )
    actor = create_segmentation_boundary_actor(image, (0.2, 0.4, 0.8))
    poly = actor.GetMapper().GetInput()
    assert poly.GetNumberOfLines() > 0
    assert actor.GetProperty().GetColor() == (0.2, 0.4, 0.8)
    assert actor.GetProperty().GetOpacity() == 1.0


def test_empty_layer_has_no_boundary_lines():
    actor = create_segmentation_boundary_actor(_image([[0, 0], [0, 0]]), (1, 0, 0))
    assert actor.GetMapper().GetInput().GetNumberOfLines() == 0


def test_segmentation_actor_keeps_a_boundary_with_the_fill():
    image = _image([[0, 1], [0, 0]])
    actor = SegmentationListManager.create_segmentation_actor(
        None, image, color=(1, 0, 0), alpha=0.4
    )
    boundary = actor._boundary_actor
    assert boundary is not None
    assert boundary.GetMapper().GetInput().GetNumberOfLines() > 0
    assert actor._label_lookup.GetTableValue(1)[3] == 0.4
