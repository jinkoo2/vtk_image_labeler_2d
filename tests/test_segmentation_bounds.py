"""Bounding box of a 2D segmentation in world coordinates."""

import vtk
from vtk.util import numpy_support

from vtk_segmentation_list_manager import segmentation_bounds_world


def _image(values, origin=(0.0, 0.0, 0.0), spacing=(1.0, 1.0, 1.0)):
    height = len(values)
    width = len(values[0])
    image = vtk.vtkImageData()
    image.SetDimensions(width, height, 1)
    image.SetOrigin(*origin)
    image.SetSpacing(*spacing)
    image.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 1)
    array = numpy_support.vtk_to_numpy(image.GetPointData().GetScalars())
    for y, row in enumerate(values):
        for x, value in enumerate(row):
            array[y * width + x] = value
    return image


def test_bounds_cover_labeled_pixels_and_ignore_background():
    image = _image(
        [
            [0, 0, 0, 0],
            [0, 1, 1, 0],
            [0, 0, 1, 0],
            [0, 0, 0, 0],
        ],
        origin=(-10.0, 4.0, 0.0),
        spacing=(2.0, 3.0, 1.0),
    )
    corner1, corner2 = segmentation_bounds_world(image)
    assert corner1 == [-10.0 + (1 - 0.5) * 2.0, 4.0 + (1 - 0.5) * 3.0, 0.1]
    assert corner2 == [-10.0 + (2 + 0.5) * 2.0, 4.0 + (2 + 0.5) * 3.0, 0.1]


def test_empty_segmentation_has_no_bounds():
    image = _image([[0, 0], [0, 0]])
    assert segmentation_bounds_world(image) is None
    assert segmentation_bounds_world(None) is None
