"""Threshold the base image into a binary segmentation layer."""

from __future__ import annotations

import numpy as np


def scalar_range_of_vtk_image(vtk_image) -> tuple[float, float]:
    if vtk_image is None:
        raise ValueError("VTK image is None")
    scalars = vtk_image.GetPointData().GetScalars()
    if scalars is None:
        raise ValueError("VTK image has no scalars")
    r = scalars.GetRange()
    return float(r[0]), float(r[1])


def _vtk_scalars_as_xyz_flat(vtk_image) -> tuple[np.ndarray, tuple[int, int, int]]:
    from vtk.util import numpy_support

    dims = vtk_image.GetDimensions()  # x, y, z
    scalars = vtk_image.GetPointData().GetScalars()
    if scalars is None:
        raise ValueError("VTK image has no scalars")
    arr = numpy_support.vtk_to_numpy(scalars)
    expected = int(dims[0]) * int(dims[1]) * int(dims[2])
    if arr.ndim > 1:
        arr = arr.reshape(-1, arr.shape[-1])[:, 0]
    arr = np.asarray(arr).reshape(-1)[:expected]
    if arr.size != expected:
        raise ValueError(
            f"Scalar size {arr.size} does not match dimensions {dims} (expected {expected})"
        )
    return arr, (int(dims[0]), int(dims[1]), int(dims[2]))


def label_region_mask(vtk_image) -> np.ndarray:
    """True where the segmentation layer has a labeled pixel."""
    values, _dims = _vtk_scalars_as_xyz_flat(vtk_image)
    return np.asarray(values != 0)


def rect_region_mask(vtk_image, corner_a, corner_b) -> np.ndarray:
    """True where a pixel center lies inside an axis-aligned world rectangle.

    ``corner_a`` and ``corner_b`` are the diagonal corners in world coordinates.
    Pixel ``i`` is centered at ``origin + i * spacing``, matching the viewer.
    """
    dims = vtk_image.GetDimensions()
    nx, ny, nz = int(dims[0]), int(dims[1]), int(dims[2])
    origin = vtk_image.GetOrigin()
    spacing = vtk_image.GetSpacing()
    x0, x1 = sorted((float(corner_a[0]), float(corner_b[0])))
    y0, y1 = sorted((float(corner_a[1]), float(corner_b[1])))
    xs = float(origin[0]) + np.arange(nx, dtype=float) * float(spacing[0])
    ys = float(origin[1]) + np.arange(ny, dtype=float) * float(spacing[1])
    inside = (
        (ys[:, None] >= y0)
        & (ys[:, None] <= y1)
        & (xs[None, :] >= x0)
        & (xs[None, :] <= x1)
    )
    volume = np.broadcast_to(inside, (max(nz, 1), ny, nx))
    return np.ascontiguousarray(volume).reshape(-1)


def otsu_threshold_value(values: np.ndarray) -> float:
    """Otsu split. Pixels greater than or equal to the result are the bright class."""
    data = np.asarray(values, dtype=np.float64).reshape(-1)
    data = data[np.isfinite(data)]
    if data.size == 0:
        return 0.0
    low = float(data.min())
    high = float(data.max())
    if high <= low:
        return low
    hist, edges = np.histogram(data, bins=256, range=(low, high))
    hist = hist.astype(np.float64)
    total = float(hist.sum())
    if total <= 0:
        return low
    probability = hist / total
    weight = np.cumsum(probability)
    centers = (edges[:-1] + edges[1:]) * 0.5
    mean = np.cumsum(probability * centers)
    total_mean = float(mean[-1])
    between = np.zeros_like(weight)
    valid = (weight > 0) & (weight < 1)
    between[valid] = (total_mean * weight[valid] - mean[valid]) ** 2 / (weight[valid] * (1.0 - weight[valid]))
    split = int(np.argmax(between))
    return float(edges[split + 1])


def apply_otsu_to_layer(
    base_vtk_image,
    target_vtk_image,
    foreground: int = 1,
    background: int = 0,
    region=None,
) -> tuple[int, float]:
    """Label pixels at or above an Otsu threshold.

    When ``region`` is set, the threshold is computed from those pixels only,
    and pixels outside the region are left unchanged. Returns ``(count, threshold)``.
    """
    base_flat, base_dims = _vtk_scalars_as_xyz_flat(base_vtk_image)
    _target_flat, target_dims = _vtk_scalars_as_xyz_flat(target_vtk_image)
    if base_dims != target_dims:
        raise ValueError(
            f"Base and target dimensions differ: {base_dims} vs {target_dims}"
        )
    if region is None:
        samples = base_flat
    else:
        region = np.asarray(region, dtype=bool).reshape(-1)
        if region.size != base_flat.size:
            raise ValueError(
                f"Region size {region.size} does not match image size {base_flat.size}"
            )
        # Histogram and threshold come only from pixels inside the limit.
        samples = np.array(base_flat[region], copy=True)
    if samples.size == 0:
        return 0, 0.0
    level = otsu_threshold_value(samples)
    upper = float(np.max(samples))
    if upper < level:
        upper = level
    count = apply_threshold_to_layer(
        base_vtk_image,
        target_vtk_image,
        lower=level,
        upper=upper,
        foreground=foreground,
        background=background,
        region=region,
    )
    return count, level


def apply_threshold_to_layer(
    base_vtk_image,
    target_vtk_image,
    lower: float,
    upper: float,
    foreground: int = 1,
    background: int = 0,
    region=None,
) -> int:
    """
    Write a binary mask into target_vtk_image from base_vtk_image intensities.

    Voxels with lower <= intensity <= upper become ``foreground``, else ``background``.
    When ``region`` is a boolean array, only those voxels are written. The rest of
    the target stays as it was. Returns the number of foreground voxels written.
    """
    if lower > upper:
        lower, upper = upper, lower

    base_flat, base_dims = _vtk_scalars_as_xyz_flat(base_vtk_image)
    tgt_flat, tgt_dims = _vtk_scalars_as_xyz_flat(target_vtk_image)
    if base_dims != tgt_dims:
        raise ValueError(
            f"Base and target dimensions differ: {base_dims} vs {tgt_dims}"
        )

    mask = (base_flat >= float(lower)) & (base_flat <= float(upper))
    from vtk.util import numpy_support

    scalars = target_vtk_image.GetPointData().GetScalars()
    view = numpy_support.vtk_to_numpy(scalars)
    expected = tgt_flat.size
    if view.ndim > 1:
        shaped = view.reshape(expected, -1)
        current = shaped[:, 0]
    else:
        shaped = None
        current = view.reshape(-1)[:expected]

    if region is None:
        updated = np.where(mask, foreground, background).astype(current.dtype, copy=False)
        labeled = mask
    else:
        region = np.asarray(region, dtype=bool).reshape(-1)
        if region.size != expected:
            raise ValueError(
                f"Region size {region.size} does not match image size {expected}"
            )
        updated = np.array(current, copy=True)
        updated[region] = np.where(mask[region], foreground, background).astype(updated.dtype, copy=False)
        labeled = mask & region

    if shaped is not None:
        shaped[:, 0] = updated
    else:
        current[:] = updated

    scalars.Modified()
    target_vtk_image.Modified()
    return int(np.count_nonzero(labeled))
