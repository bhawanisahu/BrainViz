import os
import numpy as np
from PIL import Image
import SimpleITK as sitk

from app.utils.fs import derivatives_dir


def detect_mask_type(study_id: str) -> dict:
    """Heuristic to classify mask type: 'tumor' vs 'brain' vs 'none'.

    Rules:
    - If no mask file: has_mask=False, mask_type='none'
    - Coverage > 10% of voxels -> likely a brain extraction mask
    - Coverage <= 10% and sparse -> likely tumor/pathology
    Returns dict with has_mask, mask_type, coverage and shape.
    """
    out_dir = derivatives_dir(study_id)
    vol_path = os.path.join(out_dir, "volume.nii.gz")
    mask_path = os.path.join(out_dir, "mask.nii.gz")
    result = {
        "has_mask": False,
        "mask_type": "none",
        "coverage": 0.0,
        "shape": None,
    }
    if not os.path.isfile(mask_path) or not os.path.isfile(vol_path):
        return result

    vol = sitk.ReadImage(vol_path)
    vol_arr = sitk.GetArrayFromImage(vol)
    total = float(vol_arr.size)
    mask_arr = sitk.GetArrayFromImage(sitk.ReadImage(mask_path))
    # Consider any non-zero as mask
    nz = float(np.count_nonzero(mask_arr))
    coverage = (nz / total) if total > 0 else 0.0

    result.update({
        "has_mask": True,
        "coverage": coverage,
        "shape": tuple(int(x) for x in mask_arr.shape),
        "mask_type": "brain" if coverage > 0.10 else "tumor",
    })
    return result


def _get_arrays(study_id: str):
    out_dir = derivatives_dir(study_id)
    vol = sitk.ReadImage(os.path.join(out_dir, "volume.nii.gz"))
    vol_arr = sitk.GetArrayFromImage(vol)  # [z,y,x]
    mask_path = os.path.join(out_dir, "mask.nii.gz")
    mask_arr = None
    if os.path.isfile(mask_path):
        mask_arr = sitk.GetArrayFromImage(sitk.ReadImage(mask_path)).astype(bool)
    return vol, vol_arr, mask_arr


def _window_level(slice2d: np.ndarray, window=None, level=None):
    img = slice2d.astype(np.float32)
    if window is None or level is None:
        # Check if this is normalized data (mean≈0, values around -3 to +3)
        is_normalized = abs(img.mean()) < 1.0 and img.std() < 2.0
        
        if is_normalized:
            # For normalized data, use percentiles of all values
            low, high = np.percentile(img, [5, 99])
        else:
            # For raw intensity data, use percentiles of positive values only
            positive_vals = img[img > 0]
            if len(positive_vals) > 100:
                low, high = np.percentile(positive_vals, [10, 95])
            else:
                # Fallback: use all values
                low, high = np.percentile(img, [10, 95])
        
        if high - low < 1e-6:
            # If the range is too small, use min/max
            low, high = img.min(), img.max()
            if high - low < 1e-6:
                # If still too small, just return middle gray
                return np.full_like(img, 128, dtype=np.uint8)
        img = (img - low) / (high - low)
    else:
        low = level - window / 2
        high = level + window / 2
        img = (img - low) / max(high - low, 1e-6)
    img = np.clip(img, 0, 1)
    return (img * 255).astype(np.uint8)


def _extract_slice(arr3d: np.ndarray, plane: str, index: int | None) -> np.ndarray:
    z, y, x = arr3d.shape
    if plane == "axial":
        idx = z // 2 if index is None else max(0, min(z - 1, index))
        return arr3d[idx, :, :]
    if plane == "coronal":
        idx = y // 2 if index is None else max(0, min(y - 1, index))
        return arr3d[:, idx, :]
    if plane == "sagittal":
        idx = x // 2 if index is None else max(0, min(x - 1, index))
        return arr3d[:, :, idx]
    raise ValueError("invalid plane")


def render_slice_png(study_id: str, plane: str = "axial", index: int | None = None, overlay_mask: bool = True, window=None, level=None) -> Image.Image:
    vol, vol_arr, mask_arr = _get_arrays(study_id)
    img2d = _extract_slice(vol_arr, plane, index)
    base = _window_level(img2d, window=window, level=level)
    rgb = np.stack([base, base, base], axis=-1)
    if overlay_mask and mask_arr is not None:
        # Skip overlay if this looks like a brain extraction mask
        info = detect_mask_type(study_id)
        if info.get("mask_type") == "brain":
            return Image.fromarray(rgb)
        m2d = _extract_slice(mask_arr, plane, index)
        # red overlay with transparency
        red = np.zeros_like(rgb)
        red[..., 0] = 255
        alpha = (m2d.astype(np.uint8) * 180)[..., None]
        rgb = (rgb * (255 - alpha) + red * alpha) / 255
        rgb = rgb.astype(np.uint8)
    return Image.fromarray(rgb)
