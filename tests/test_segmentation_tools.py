"""Segmentation tool operations on a 2D label image."""

import numpy as np
import vtk
from vtk.util import numpy_support

from label_ops import binary_morphology, boolean_mask, largest_component_mask, write_mask
from threshold_tool import apply_otsu_to_layer, apply_threshold_to_layer, label_region_mask, rect_region_mask
from vtk_segmentation_list_manager import SegmentationItem


def _image(values):
    array = np.asarray(values)
    if array.ndim == 2:
        array = array[None, ...]
    image = vtk.vtkImageData()
    depth, height, width = array.shape
    image.SetDimensions(width, height, depth)
    image.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 1)
    scalars = numpy_support.vtk_to_numpy(image.GetPointData().GetScalars())
    scalars[:] = array.reshape(-1)
    return image


def test_new_layer_is_empty_until_a_pixel_is_labeled():
    blank = _image([[0, 0], [0, 0]])
    painted = _image([[0, 1], [0, 0]])
    assert SegmentationItem(blank).is_empty()
    assert not SegmentationItem(painted).is_empty()


def _values(image):
    return numpy_support.vtk_to_numpy(image.GetPointData().GetScalars()).reshape(-1).copy()


def test_bb_center_finds_a_dark_blob_inside_the_limit():
    from bb_center import detect_bb

    image = np.full((11, 11), 100.0)
    image[4:7, 4:7] = 0.0
    searches = (
        ("ConnectedComponent", {"multiplier": 2.5, "radius": 1, "iterations": 3, "refinements": 5}),
        ("LoG", {"sigma": 1.0, "erode": 0, "fraction": 0.5}),
        ("OtsuThreshold", {"otsu_class": "darker"}),
    )
    for algorithm, params in searches:
        _mask, center = detect_bb(image, (0.0, 0.0), (1.0, 1.0), algorithm, **params)
        assert center is not None, algorithm
        assert abs(center[0] - 5.0) < 1.5, (algorithm, center)
        assert abs(center[1] - 5.0) < 1.5, (algorithm, center)

    both = np.full((11, 21), 100.0)
    both[4:7, 2:5] = 0.0
    both[4:7, 15:18] = 0.0
    _mask, seeded = detect_bb(
        both,
        (0.0, 0.0),
        (1.0, 1.0),
        "ConnectedComponent",
        multiplier=2.5,
        radius=1,
        iterations=3,
        refinements=5,
        seed=(16.0, 5.0),
    )
    assert seeded is not None
    assert abs(seeded[0] - 16.0) < 1.5
    assert abs(seeded[1] - 5.0) < 1.5

    outside = np.zeros(image.shape, dtype=bool)
    outside[:, :3] = True
    _mask, center = detect_bb(
        image, (0.0, 0.0), (1.0, 1.0), "OtsuThreshold", region=outside, otsu_class="darker"
    )
    assert center is None


def test_canny_keeps_edges_inside_the_limit():
    from canny_tool import canny_edges

    image = np.zeros((32, 32), dtype=np.float64)
    image[:, 16:] = 255.0
    edges = canny_edges(image, low=40, high=120)
    assert edges.any()
    columns = np.nonzero(edges)[1]
    assert columns.min() >= 12
    assert columns.max() <= 20

    region = np.zeros(image.shape, dtype=bool)
    region[:, 12:20] = True
    limited = canny_edges(image, low=40, high=120, region=region)
    assert limited.any()
    assert not limited[:, :12].any()
    assert not limited[:, 20:].any()

    quiet = np.zeros(image.shape, dtype=bool)
    quiet[:, :8] = True
    assert not canny_edges(image, low=40, high=120, region=quiet).any()


def test_otsu_labels_the_bright_class_inside_the_limit():
    base = _image([[0, 0, 100], [0, 0, 100]])
    target = _image([[0, 0, 0], [0, 0, 0]])
    count, level = apply_otsu_to_layer(base, target)
    assert 0 < level <= 100
    assert count == 2
    assert list(_values(target)) == [0, 0, 1, 0, 0, 1]

    target = _image([[0, 0, 0], [0, 0, 0]])
    # The bright column is outside the rect, so Otsu only sees the zeros inside it.
    region = rect_region_mask(base, (-0.5, -0.5, 0), (1.5, 1.5, 0))
    count, level = apply_otsu_to_layer(base, target, region=region)
    assert level == 0
    assert count == 4
    assert list(_values(target)) == [1, 1, 0, 1, 1, 0]

    # 1000s outside the rect would dominate a whole-image Otsu and leave the 10s unlabeled.
    base = _image([[0, 10, 1000], [0, 10, 1000]])
    target = _image([[7, 7, 7], [7, 7, 7]])
    whole_count, whole_level = apply_otsu_to_layer(base, _image([[0, 0, 0], [0, 0, 0]]))
    assert whole_level > 10
    assert whole_count == 2
    count, level = apply_otsu_to_layer(base, target, region=region)
    assert level <= 10
    assert count == 2
    assert list(_values(target)) == [0, 1, 7, 0, 1, 7]


def test_threshold_can_be_limited_to_a_rect_or_layer():
    base = _image([[0, 5, 9], [1, 4, 8]])
    target = _image([[0, 0, 1], [0, 0, 0]])
    # Pixel centers are at x = 0, 1, 2. This rect covers the middle column only.
    region = rect_region_mask(base, (0.5, -0.5, 0), (1.5, 1.5, 0))
    count = apply_threshold_to_layer(base, target, lower=4, upper=8, region=region)
    assert count == 2
    assert list(_values(target)) == [0, 1, 1, 0, 1, 0]

    target = _image([[0, 0, 0], [0, 0, 0]])
    limit = _image([[0, 1, 0], [0, 0, 1]])
    count = apply_threshold_to_layer(base, target, lower=4, upper=8, region=label_region_mask(limit))
    assert count == 2
    assert list(_values(target)) == [0, 1, 0, 0, 0, 1]


def test_threshold_boolean_largest_and_morph():
    base = _image([[0, 5, 9], [1, 4, 8]])
    target = _image([[0, 0, 0], [0, 0, 0]])
    count = apply_threshold_to_layer(base, target, lower=4, upper=8)
    assert count == 3

    other = _image([[0, 1, 0], [0, 1, 1]])
    mask = boolean_mask(target, other, "AND")
    assert int(mask.sum()) == 3
    write_mask(target, mask)
    kept = largest_component_mask(target, keep_n=1)
    assert kept is not None
    assert int(kept.sum()) == 3

    grown = binary_morphology(target, "dilate", radius=1)
    assert int((grown != 0).sum()) >= int((numpy_support.vtk_to_numpy(target.GetPointData().GetScalars()) != 0).sum())

