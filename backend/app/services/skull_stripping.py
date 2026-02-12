"""
Brain Extraction (Skull Stripping) for Anatomical Surface Rendering

This module implements robust brain extraction to isolate brain tissue from skull,
CSF, and other non-brain structures for clean anatomical visualization.
"""

import numpy as np
import SimpleITK as sitk
from scipy import ndimage
from skimage import morphology, filters
import logging

logger = logging.getLogger(__name__)


def extract_brain_mask(volume: sitk.Image, aggressive: bool = False) -> sitk.Image:
    """
    Extract brain tissue mask from MRI volume (skull stripping).
    
    Uses multi-stage morphological processing and intensity thresholding
    to separate brain from skull, meninges, and background.
    
    Args:
        volume: Input MRI volume (SimpleITK Image)
        aggressive: If True, more aggressive skull removal (may remove some brain tissue)
    
    Returns:
        Binary brain mask (SimpleITK Image)
    """
    print("\n🧠 BRAIN EXTRACTION (Skull Stripping)")
    print("="*60)
    
    # Get numpy array
    arr = sitk.GetArrayFromImage(volume).astype(np.float32)
    original_shape = arr.shape
    
    print(f"Input volume: {original_shape}, range: [{arr.min():.2f}, {arr.max():.2f}]")
    
    # Step 1: Robust intensity normalization
    print("\n1️⃣  Intensity normalization...")
    arr_normalized = _normalize_intensity(arr)
    
    # Step 2: Initial threshold to separate brain from background
    print("2️⃣  Initial brain/background separation...")
    initial_mask = _initial_brain_threshold(arr_normalized)
    
    # Step 3: Morphological operations to clean up mask
    print("3️⃣  Morphological cleanup...")
    cleaned_mask = _morphological_cleanup(initial_mask, aggressive=aggressive)
    
    # Step 4: Keep only largest connected component (the brain)
    print("4️⃣  Extracting largest connected component...")
    brain_mask = _largest_connected_component(cleaned_mask)
    
    # Step 5: Smooth the brain boundary
    print("5️⃣  Smoothing brain boundary...")
    brain_mask = _smooth_brain_boundary(brain_mask)
    
    brain_voxels = np.count_nonzero(brain_mask)
    total_voxels = brain_mask.size
    brain_percentage = (brain_voxels / total_voxels) * 100
    
    print(f"\n✅ Brain extraction complete:")
    print(f"   Brain voxels: {brain_voxels:,} ({brain_percentage:.1f}% of volume)")
    print("="*60)
    
    # Convert back to SimpleITK
    brain_img = sitk.GetImageFromArray(brain_mask.astype(np.uint8))
    brain_img.CopyInformation(volume)
    
    return brain_img


def _normalize_intensity(arr: np.ndarray) -> np.ndarray:
    """
    Normalize MRI intensity to [0, 1] range using robust percentiles.
    Handles both raw and pre-normalized data.
    """
    # Remove background noise
    threshold = filters.threshold_otsu(arr[arr > 0]) if np.any(arr > 0) else arr.mean()
    foreground = arr > threshold * 0.1
    
    if np.count_nonzero(foreground) == 0:
        return arr
    
    # Use 2nd-98th percentile for robust normalization
    p2, p98 = np.percentile(arr[foreground], [2, 98])
    
    if p98 - p2 < 1e-6:
        return arr
    
    arr_norm = np.clip(arr, p2, p98)
    arr_norm = (arr_norm - p2) / (p98 - p2)
    
    return arr_norm


def _initial_brain_threshold(arr: np.ndarray) -> np.ndarray:
    """
    Initial brain tissue segmentation using multi-level thresholding.
    
    CONSERVATIVE approach: Preserve cortical gray matter for anatomical mesh quality.
    Uses Otsu's method with lower threshold to keep cortex.
    """
    # Multi-Otsu thresholding to separate brain tissue classes
    # We want: background | CSF/skull | brain tissue (gray + white matter)
    try:
        thresholds = filters.threshold_multiotsu(arr, classes=3)
        
        # CONSERVATIVE: Use lower threshold to PRESERVE cortical gray matter
        # thresholds[0] separates background from tissue
        # We use this (not thresholds[1]) to keep all gray matter
        brain_mask = arr > thresholds[0]
        
    except Exception as e:
        logger.warning(f"Multi-Otsu failed ({e}), using standard Otsu")
        threshold = filters.threshold_otsu(arr)
        # Even more conservative: use 0.7 * threshold to preserve cortex
        brain_mask = arr > (threshold * 0.7)
    
    return brain_mask.astype(np.uint8)


def _morphological_cleanup(mask: np.ndarray, aggressive: bool = False) -> np.ndarray:
    """
    Apply morphological operations to remove skull fragments and fill holes.
    """
    # Remove small objects (skull fragments, vessels)
    min_size = 1000 if aggressive else 500
    mask_cleaned = morphology.remove_small_objects(mask, min_size=min_size)
    
    # Fill holes inside brain
    mask_filled = ndimage.binary_fill_holes(mask_cleaned)
    
    # Closing operation to smooth boundaries and connect nearby regions
    footprint_size = 5 if aggressive else 3
    footprint = morphology.ball(footprint_size)
    mask_closed = ndimage.binary_closing(mask_filled, structure=footprint)
    
    # Erosion then dilation to remove thin connections (skull/meninges)
    if aggressive:
        footprint_small = morphology.ball(2)
        mask_eroded = ndimage.binary_erosion(mask_closed, structure=footprint_small)
        mask_closed = ndimage.binary_dilation(mask_eroded, structure=footprint_small, iterations=2)
    
    return mask_closed


def _largest_connected_component(mask: np.ndarray) -> np.ndarray:
    """
    Keep only the largest connected component (should be the brain).
    Removes disconnected skull fragments and noise.
    """
    labeled, num_features = ndimage.label(mask)
    
    if num_features == 0:
        return mask
    
    # Find largest component
    component_sizes = np.bincount(labeled.ravel())[1:]  # Skip background (0)
    largest_component = np.argmax(component_sizes) + 1
    
    brain_mask = labeled == largest_component
    
    print(f"   Kept largest component: {component_sizes[largest_component-1]:,} voxels "
          f"(removed {num_features-1} smaller components)")
    
    return brain_mask


def _smooth_brain_boundary(mask: np.ndarray, sigma: float = 1.5) -> np.ndarray:
    """
    Smooth the brain mask boundary using Gaussian filter.
    This creates smoother gyri/sulci in the final mesh.
    """
    # Convert to float, smooth, then threshold back
    mask_float = mask.astype(np.float32)
    mask_smooth = ndimage.gaussian_filter(mask_float, sigma=sigma)
    mask_smoothed = mask_smooth > 0.5
    
    return mask_smoothed


def apply_brain_mask(volume: sitk.Image, brain_mask: sitk.Image) -> sitk.Image:
    """
    Apply brain mask to volume, setting non-brain voxels to zero.
    
    Args:
        volume: Original MRI volume
        brain_mask: Binary brain mask
    
    Returns:
        Masked volume (brain only)
    """
    # Use SimpleITK's mask filter
    masked = sitk.Mask(volume, brain_mask)
    return masked
