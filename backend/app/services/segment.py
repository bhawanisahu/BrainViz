import os
import numpy as np
import SimpleITK as sitk
from skimage.filters import threshold_otsu
from skimage.morphology import remove_small_objects, ball, dilation

from app.utils.fs import derivatives_dir

# Optional: MONAI/PyTorch model can be integrated here using settings.MODEL_PATH


def _fallback_segmentation(volume_img: sitk.Image) -> sitk.Image:
    arr = sitk.GetArrayFromImage(volume_img).astype(np.float32)  # [z, y, x]
    
    # Validate array is 3D
    if arr.ndim != 3:
        raise ValueError(f"Expected 3D volume, got {arr.ndim}D array with shape {arr.shape}")
    
    # Simple Otsu on positive intensities
    pos = arr[arr > arr.mean()]
    if pos.size < 10:
        thresh = arr.mean() + arr.std()
    else:
        thresh = threshold_otsu(pos)
    mask = arr > thresh
    # Morphological cleanup
    mask = remove_small_objects(mask, min_size=500)
    
    # Create 3D ball structuring element for morphology
    try:
        mask = dilation(mask, footprint=ball(1))
    except Exception as e:
        print(f"  Warning: Morphological dilation failed ({e}), skipping")
    
    out = sitk.GetImageFromArray(mask.astype(np.uint8))
    out.CopyInformation(volume_img)
    return out


def run(study_id: str):
    out_dir = derivatives_dir(study_id)
    vol_path = os.path.join(out_dir, "volume.nii.gz")
    mask_path = os.path.join(out_dir, "mask.nii.gz")
    backup_path = os.path.join(out_dir, "mask_automatic_backup.nii.gz")
    
    if not os.path.isfile(vol_path):
        raise RuntimeError("volume.nii.gz not found; run preprocessing")
    
    # If ground truth backup exists, ALWAYS run automatic segmentation for comparison
    if os.path.isfile(backup_path):
        print(f"Ground truth backup found - running automatic segmentation for validation")
    # Otherwise, check if mask already exists (e.g., from previous run)
    elif os.path.isfile(mask_path):
        print(f"Using existing segmentation mask: {mask_path}")
        # Verify it's valid
        mask = sitk.ReadImage(mask_path)
        mask_array = sitk.GetArrayFromImage(mask)
        unique_labels = np.unique(mask_array)
        tumor_voxels = np.sum(mask_array > 0)
        print(f"  Labels: {unique_labels}")
        print(f"  Tumor voxels: {tumor_voxels:,}")
        
        if tumor_voxels > 0:
            print("✅ Valid tumor mask found, skipping automatic segmentation")
            return {"mask_path": mask_path, "source": "existing"}
        else:
            print("⚠️  Mask exists but is empty, running automatic segmentation")
    
    # Run automatic segmentation
    vol = sitk.ReadImage(vol_path)

    # TODO: if a trained model exists, run it here; fallback otherwise
    print("Running automatic Otsu-based segmentation...")
    mask_img = _fallback_segmentation(vol)

    sitk.WriteImage(mask_img, mask_path)
    print(f"✅ Segmentation complete: {mask_path}")

    return {"mask_path": mask_path, "source": "automatic"}
