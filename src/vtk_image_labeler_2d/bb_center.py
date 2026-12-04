"""Find a ball-bearing blob and its center.

Algorithms match the Winston-Lutz search methods: iterative confidence-connected
region growing, Laplacian of Gaussian, and Otsu. A region mask limits both the
search and the pixels that can belong to the BB.
"""

from __future__ import annotations

import numpy as np

from threshold_tool import otsu_threshold_value


def _sitk():
    import SimpleITK as sitk
    return sitk


def _as_sitk(image_yx, spacing):
    sitk = _sitk()
    image = sitk.GetImageFromArray(np.asarray(image_yx, dtype=np.float32))
    image.SetSpacing((float(spacing[0]), float(spacing[1])))
    return image


def _erode(mask, radius: int) -> np.ndarray:
    mask = np.asarray(mask, dtype=bool)
    if radius <= 0 or not mask.any():
        return mask
    sitk = _sitk()
    image = sitk.GetImageFromArray(mask.astype(np.uint8) * 255)
    eroded = sitk.BinaryErode(image, [int(radius), int(radius)], sitk.sitkBall, 0.0, 255.0)
    kept = sitk.GetArrayFromImage(eroded) > 0
    if not kept.any():
        return mask
    return kept


def _center_of_mask(mask, origin, spacing):
    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        return None
    x = float(xs.mean()) * float(spacing[0]) + float(origin[0])
    y = float(ys.mean()) * float(spacing[1]) + float(origin[1])
    return [x, y]


def _bounds(region):
    ys, xs = np.nonzero(region)
    if xs.size == 0:
        return None
    return int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1


def _confidence_mask(image, region, spacing, origin, params):
    sitk = _sitk()
    ys, xs = np.nonzero(region)
    if xs.size == 0:
        return np.zeros(image.shape, dtype=bool)
    height, width = image.shape
    seed = params.get("seed")
    if seed is None:
        seed_x = int(round(float(xs.mean())))
        seed_y = int(round(float(ys.mean())))
    else:
        seed_x = int(round((float(seed[0]) - float(origin[0])) / float(spacing[0])))
        seed_y = int(round((float(seed[1]) - float(origin[1])) / float(spacing[1])))
        if not (0 <= seed_x < width and 0 <= seed_y < height) or not region[seed_y, seed_x]:
            return np.zeros(image.shape, dtype=bool)
    seed_x = min(max(seed_x, 0), width - 1)
    seed_y = min(max(seed_y, 0), height - 1)
    sitk_image = _as_sitk(image, spacing)
    multiplier = float(params.get("multiplier", 2.5))
    radius = int(params.get("radius", 2))
    iterations = int(params.get("iterations", 5))
    refinements = max(int(params.get("refinements", 10)), 1)
    last = [
        float(origin[0]) + seed_x * float(spacing[0]),
        float(origin[1]) + seed_y * float(spacing[1]),
    ]
    mask = np.zeros(image.shape, dtype=bool)
    for _ in range(refinements):
        grown = sitk.ConfidenceConnected(
            sitk_image,
            [(seed_x, seed_y)],
            iterations,
            multiplier,
            radius,
            1,
        )
        mask = (sitk.GetArrayFromImage(grown) > 0) & region
        center = _center_of_mask(mask, origin, spacing)
        if center is None:
            break
        dist = ((center[0] - last[0]) ** 2 + (center[1] - last[1]) ** 2) ** 0.5
        last = center
        if dist < 0.01:
            break
        seed_x = int(round((center[0] - float(origin[0])) / float(spacing[0])))
        seed_y = int(round((center[1] - float(origin[1])) / float(spacing[1])))
        seed_x = min(max(seed_x, 0), width - 1)
        seed_y = min(max(seed_y, 0), height - 1)
    return mask


def _log_mask(image, region, spacing, params):
    sitk = _sitk()
    sigma = float(params.get("sigma", 1.0))
    fraction = float(params.get("fraction", 0.5))
    allowed = _erode(region, int(params.get("erode", 10)))
    response = sitk.GetArrayFromImage(
        sitk.LaplacianRecursiveGaussian(_as_sitk(image, spacing), sigma, True)
    )
    response = np.where(allowed, response, 0.0)
    maximum = float(response.max()) if response.size else 0.0
    if maximum <= 0:
        return np.zeros(image.shape, dtype=bool)
    return (response >= maximum * fraction) & (response > 0) & allowed


def _otsu_mask(image, region, params):
    samples = np.asarray(image, dtype=np.float64)[np.asarray(region, dtype=bool)]
    level = otsu_threshold_value(samples)
    if str(params.get("otsu_class", "darker")).lower() == "brighter":
        chosen = np.asarray(image, dtype=np.float64) >= level
    else:
        chosen = np.asarray(image, dtype=np.float64) < level
    return chosen & np.asarray(region, dtype=bool)


def detect_bb(image_yx, origin, spacing, algorithm, region=None, **params):
    """Return ``(mask, center)`` for one 2D image.

    ``center`` is ``[x, y]`` in the image's physical coordinates, or ``None``
    when no BB pixels were found. ``mask`` is false outside ``region``.
    """
    image = np.asarray(image_yx, dtype=np.float64)
    if image.ndim != 2:
        raise ValueError(f"Expected a 2D image, got shape {image.shape}")
    if region is None:
        region = np.ones(image.shape, dtype=bool)
    else:
        region = np.asarray(region, dtype=bool)
        if region.shape != image.shape:
            raise ValueError(f"Region shape {region.shape} does not match {image.shape}")
    bounds = _bounds(region)
    if bounds is None:
        return np.zeros(image.shape, dtype=bool), None
    x0, x1, y0, y1 = bounds
    sub = image[y0:y1, x0:x1]
    sub_region = region[y0:y1, x0:x1]
    sub_origin = (
        float(origin[0]) + x0 * float(spacing[0]),
        float(origin[1]) + y0 * float(spacing[1]),
    )
    name = str(algorithm or "").replace(" ", "").lower()
    if name in ("connectedcomponent", "confidenceconnected"):
        sub_mask = _confidence_mask(sub, sub_region, spacing, sub_origin, params)
    elif name == "log":
        sub_mask = _log_mask(sub, sub_region, spacing, params)
    elif name in ("otsuthreshold", "otsu"):
        sub_mask = _otsu_mask(sub, sub_region, params)
    else:
        raise ValueError(f"Unknown BB algorithm '{algorithm}'")
    mask = np.zeros(image.shape, dtype=bool)
    mask[y0:y1, x0:x1] = sub_mask
    return mask, _center_of_mask(mask, origin, spacing)


def detect_bb_vtk(vtk_image, algorithm, region=None, **params):
    """Run :func:`detect_bb` on the first slice of a VTK image.

    Returns ``(flat_mask, center)``. ``flat_mask`` follows VTK scalar order.
    ``center`` is ``[x, y]`` in world millimeters, or ``None``.
    """
    from threshold_tool import _vtk_scalars_as_xyz_flat

    values, dims = _vtk_scalars_as_xyz_flat(vtk_image)
    nx, ny, nz = dims
    volume = np.asarray(values, dtype=np.float64).reshape((nz, ny, nx))
    image = volume[0]
    region_yx = None
    if region is not None:
        region_yx = np.asarray(region, dtype=bool).reshape(-1)[: nx * ny * nz].reshape((nz, ny, nx))[0]
    origin = vtk_image.GetOrigin()
    spacing = vtk_image.GetSpacing()
    mask, center = detect_bb(
        image,
        (float(origin[0]), float(origin[1])),
        (float(spacing[0]), float(spacing[1])),
        algorithm,
        region=region_yx,
        **params,
    )
    flat = np.zeros(values.shape[0], dtype=bool)
    flat[: nx * ny] = mask.reshape(-1)
    return flat, center
