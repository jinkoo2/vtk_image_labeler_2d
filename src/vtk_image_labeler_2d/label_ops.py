"""In-place edits of a 2D segmentation vtkImageData."""

from __future__ import annotations

import numpy as np


def _zyx(image):
    from vtk.util import numpy_support

    dims = image.GetDimensions()
    scalars = image.GetPointData().GetScalars()
    if scalars is None:
        raise ValueError("Image has no scalars")
    values = numpy_support.vtk_to_numpy(scalars)
    expected = int(dims[0]) * int(dims[1]) * int(dims[2])
    flat = np.asarray(values).reshape(-1)[:expected]
    volume = flat.reshape((int(dims[2]), int(dims[1]), int(dims[0])))
    return volume, scalars


def _label_value(volume) -> int:
    nonzero = volume[volume != 0]
    return int(nonzero.flat[0]) if nonzero.size else 1


def write_mask(image, mask, label_value=None) -> int:
    """Write a boolean mask into image. Returns the foreground count."""
    volume, scalars = _zyx(image)
    if label_value is None:
        label_value = _label_value(volume)
    mask = np.asarray(mask, dtype=bool)
    if mask.shape != volume.shape:
        raise ValueError(f"Mask shape {mask.shape} does not match {volume.shape}")
    volume[:] = np.where(mask, label_value, 0).astype(volume.dtype, copy=False)
    scalars.Modified()
    image.Modified()
    return int(np.count_nonzero(mask))


def boolean_mask(image_a, image_b, operation: str):
    a, _ = _zyx(image_a)
    b, _ = _zyx(image_b)
    if a.shape != b.shape:
        raise ValueError(f"Layer shapes differ: {a.shape} vs {b.shape}")
    left = a != 0
    right = b != 0
    op = (operation or "").upper()
    if op == "AND":
        return left & right
    if op == "OR":
        return left | right
    if op == "SUB":
        return left & ~right
    raise ValueError(f"Unknown boolean operation: {operation}")


def largest_component_mask(image, keep_n: int = 1):
    """Boolean mask of the N largest 2D connected components. None if empty."""
    import cv2

    volume, _ = _zyx(image)
    labeled_any = volume != 0
    if not labeled_any.any():
        return None
    keep_n = max(1, int(keep_n))
    mask = np.zeros(volume.shape, dtype=bool)
    for zi in range(volume.shape[0]):
        plane = (volume[zi] != 0).astype(np.uint8)
        count, labels, stats, _centroids = cv2.connectedComponentsWithStats(plane, connectivity=8)
        if count <= 1:
            continue
        areas = stats[1:, cv2.CC_STAT_AREA]
        order = np.argsort(areas)[::-1][:keep_n]
        keep_ids = {int(index) + 1 for index in order}
        mask[zi] = np.isin(labels, list(keep_ids))
    return mask


def binary_morphology(image, operation: str, radius: int = 1):
    """Return a new array after a binary dilate, erode, open, or close."""
    import SimpleITK as sitk

    from itkvtk import vtk_to_sitk

    operation = (operation or "").strip().lower()
    if operation not in ("dilate", "erode", "open", "close"):
        raise ValueError("operation must be dilate, erode, open, or close")
    radius = max(1, int(radius))
    sitk_image = vtk_to_sitk(image)
    arr = sitk.GetArrayFromImage(sitk_image)
    nonzero = arr[arr != 0]
    foreground = int(nonzero[0]) if nonzero.size else 1
    binary = sitk.Cast(sitk_image != 0, sitk.sitkUInt8)
    if operation == "dilate":
        filt = sitk.BinaryDilateImageFilter()
    elif operation == "erode":
        filt = sitk.BinaryErodeImageFilter()
    elif operation == "open":
        filt = sitk.BinaryMorphologicalOpeningImageFilter()
    else:
        filt = sitk.BinaryMorphologicalClosingImageFilter()
    filt.SetKernelRadius([radius] * sitk_image.GetDimension())
    filt.SetKernelType(sitk.sitkBall)
    filt.SetForegroundValue(1)
    if hasattr(filt, "SetBackgroundValue"):
        filt.SetBackgroundValue(0)
    out_bin = filt.Execute(binary)
    out_arr = sitk.GetArrayFromImage(out_bin)
    labeled = np.zeros_like(arr)
    labeled[out_arr != 0] = foreground
    return labeled
