"""Canny edges on a 2D image, optionally limited to a region."""

from __future__ import annotations

import numpy as np


def canny_edges(image_yx, low: float, high: float, aperture: int = 3, region=None) -> np.ndarray:
    """Return a boolean edge mask.

    The 8-bit scaling uses the min and max of the pixels inside ``region``.
    Pixels outside that region are filled with the region's median before the
    filter runs, so they do not set the contrast, and any edges they would
    cause are discarded. The result is false outside the region.
    """
    import cv2

    image = np.asarray(image_yx, dtype=np.float64)
    if image.ndim != 2:
        raise ValueError(f"Expected a 2D image, got shape {image.shape}")
    if region is None:
        region = np.ones(image.shape, dtype=bool)
    else:
        region = np.asarray(region, dtype=bool)
        if region.shape != image.shape:
            raise ValueError(f"Region shape {region.shape} does not match {image.shape}")
    edges = np.zeros(image.shape, dtype=bool)
    if not region.any():
        return edges
    samples = image[region]
    low_value = float(np.min(samples))
    high_value = float(np.max(samples))
    if high_value <= low_value:
        scaled = np.zeros(image.shape, dtype=np.uint8)
    else:
        scaled = np.clip((image - low_value) / (high_value - low_value) * 255.0, 0, 255)
        scaled = scaled.astype(np.uint8)
    work = scaled
    if not region.all():
        work = scaled.copy()
        work[~region] = int(np.median(scaled[region]))
    if low > high:
        low, high = high, low
    kernel = int(aperture)
    if kernel not in (3, 5, 7):
        kernel = 3
    found = cv2.Canny(work, float(low), float(high), apertureSize=kernel, L2gradient=True)
    edges[(found > 0) & region] = True
    return edges


def canny_edges_vtk(vtk_image, low: float, high: float, aperture: int = 3, region=None) -> np.ndarray:
    """Canny edges for the first slice. The mask is flat in VTK scalar order."""
    from threshold_tool import _vtk_scalars_as_xyz_flat

    values, dims = _vtk_scalars_as_xyz_flat(vtk_image)
    nx, ny, nz = dims
    volume = np.asarray(values, dtype=np.float64).reshape((nz, ny, nx))
    region_yx = None
    if region is not None:
        region_yx = np.asarray(region, dtype=bool).reshape(-1)[: nx * ny * nz].reshape((nz, ny, nx))[0]
    edges = canny_edges(volume[0], low, high, aperture=aperture, region=region_yx)
    flat = np.zeros(values.shape[0], dtype=bool)
    flat[: nx * ny] = edges.reshape(-1)
    return flat
