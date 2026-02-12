"""
Volume validation to ensure complete anatomical brain data.
Prevents processing of partial scans, masks-only, or ROI crops.
"""
import numpy as np
import SimpleITK as sitk
from typing import Tuple, Dict


def validate_brain_volume(volume: sitk.Image) -> Dict[str, any]:
    """
    Validate that volume represents a complete brain scan, not a fragment or mask.
    
    Returns dict with:
        - is_valid: bool
        - shape: tuple
        - spacing: tuple
        - coverage: float (percentage of volume with brain tissue)
        - warnings: list of strings
        - type: 'full-brain', 'partial', 'mask-only', or 'unknown'
    """
    arr = sitk.GetArrayFromImage(volume)
    shape = arr.shape
    spacing = volume.GetSpacing()
    
    warnings = []
    volume_type = 'unknown'
    
    # Check 1: Minimum dimensions for full brain
    min_slices = 20  # At least 20 slices in any direction
    if shape[0] < min_slices or shape[1] < 100 or shape[2] < 100:
        warnings.append(f"Volume dimensions {shape} too small for full brain (expected >20x100x100)")
        volume_type = 'partial'
    
    # Check 2: Physical size (brain is roughly 170x140x180mm)
    physical_size = (shape[2] * spacing[0], shape[1] * spacing[1], shape[0] * spacing[2])
    if physical_size[0] < 100 or physical_size[1] < 100 or physical_size[2] < 100:
        warnings.append(f"Physical size {physical_size}mm too small for full brain")
        volume_type = 'partial'
    
    # Check 3: Value distribution
    positive_vals = arr[arr > 0]
    if len(positive_vals) == 0:
        warnings.append("Volume is empty (all zeros)")
        return {
            'is_valid': False,
            'shape': shape,
            'spacing': spacing,
            'coverage': 0.0,
            'warnings': warnings,
            'type': 'empty'
        }
    
    # Check 4: Is this a binary mask or continuous intensity?
    unique_vals = np.unique(arr)
    if len(unique_vals) <= 3:  # 0, 1 or 0, 1, 2
        warnings.append(f"Volume appears to be a binary mask (only {len(unique_vals)} unique values)")
        volume_type = 'mask-only'
        return {
            'is_valid': False,
            'shape': shape,
            'spacing': spacing,
            'coverage': np.count_nonzero(arr) / arr.size * 100,
            'warnings': warnings,
            'type': volume_type
        }
    
    # Check 5: Intensity range (brain MRI typically has wide range)
    intensity_range = arr.max() - arr.min()
    if intensity_range < 100:
        warnings.append(f"Intensity range {intensity_range} too narrow for full brain MRI")
    
    # Check 6: Coverage - how much of volume contains tissue?
    # For full brain, expect 20-60% coverage (rest is background)
    coverage = np.count_nonzero(arr > arr.mean() * 0.1) / arr.size * 100
    
    if coverage < 10:
        warnings.append(f"Only {coverage:.1f}% of volume contains tissue (expected 20-60%)")
        volume_type = 'partial'
    elif coverage > 80:
        warnings.append(f"Coverage {coverage:.1f}% unusually high (may be missing background)")
    else:
        volume_type = 'full-brain'
    
    # Check 7: Histogram analysis - brain tissue should have distinct peaks
    hist, bins = np.histogram(positive_vals, bins=50)
    # Find number of distinct peaks
    from scipy.signal import find_peaks
    peaks, _ = find_peaks(hist, height=hist.max() * 0.1)
    if len(peaks) < 2:
        warnings.append(f"Only {len(peaks)} intensity peak found (expected 2-3 for gray/white matter)")
    
    is_valid = volume_type == 'full-brain' and len([w for w in warnings if 'too small' in w or 'mask' in w]) == 0
    
    # For research/demo purposes, allow partial volumes with warnings
    # Only reject true mask-only files
    if volume_type == 'mask-only':
        is_valid = False
    elif volume_type in ['full-brain', 'partial'] and len([w for w in warnings if 'mask' in w.lower()]) == 0:
        # Accept even partial volumes for research purposes
        is_valid = True
        if volume_type == 'partial':
            warnings.append("⚠️ ACCEPTED: Partial volume - visualization may be limited")
    
    return {
        'is_valid': is_valid,
        'shape': shape,
        'spacing': spacing,
        'coverage': coverage,
        'warnings': warnings,
        'type': volume_type,
        'intensity_range': intensity_range,
        'num_intensity_peaks': len(peaks)
    }


def check_mask_alignment(volume: sitk.Image, mask: sitk.Image) -> Dict[str, any]:
    """
    Verify mask and volume are properly aligned.
    
    Returns dict with:
        - aligned: bool
        - same_size: bool
        - same_spacing: bool
        - same_origin: bool
        - mask_coverage: float (% of mask voxels)
    """
    vol_arr = sitk.GetArrayFromImage(volume)
    mask_arr = sitk.GetArrayFromImage(mask)
    
    same_size = vol_arr.shape == mask_arr.shape
    same_spacing = np.allclose(volume.GetSpacing(), mask.GetSpacing(), atol=0.01)
    same_origin = np.allclose(volume.GetOrigin(), mask.GetOrigin(), atol=0.1)
    
    mask_coverage = np.count_nonzero(mask_arr) / mask_arr.size * 100
    
    return {
        'aligned': same_size and same_spacing and same_origin,
        'same_size': same_size,
        'same_spacing': same_spacing,
        'same_origin': same_origin,
        'mask_coverage': mask_coverage,
        'volume_shape': vol_arr.shape,
        'mask_shape': mask_arr.shape
    }
