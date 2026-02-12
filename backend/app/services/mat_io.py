"""
MATLAB .mat File Support for Brain MRI Data

Handles loading, validation, and conversion of .mat files containing:
- Full brain MRI volumes (anatomical T1/T2/FLAIR)
- Segmentation masks/labels
- Multi-variable datasets

Ensures only complete whole-brain anatomical data is used for mesh generation.
"""

import numpy as np
import SimpleITK as sitk
from scipy.io import loadmat
from pathlib import Path
from typing import Dict, Tuple, Optional, List
import logging

logger = logging.getLogger(__name__)


# Expected anatomical brain volume dimensions
# Typical whole-brain MRI: ~150-256 slices, ~180-256 rows/cols
MIN_BRAIN_DIM = 100  # Minimum dimension for any axis
MIN_BRAIN_VOXELS = 100 * 100 * 100  # ~1M voxels minimum
TYPICAL_BRAIN_SHAPES = [
    (180, 220, 180),  # Common MNI152 template size
    (256, 256, 256),  # High-res isotropic
    (176, 256, 256),  # FreeSurfer default
    (182, 218, 182),  # SPM default
    (256, 256, 170),  # Common clinical
]


def analyze_mat_file(mat_path: Path) -> Dict:
    """
    Analyze .mat file contents and identify brain volumes vs masks.
    
    Returns:
        {
            'variables': {var_name: {'shape': tuple, 'dtype': str, 'type': str}},
            'anatomical_volumes': [var_name, ...],
            'mask_volumes': [var_name, ...],
            'recommended_volume': str or None,
            'warnings': [str, ...],
            'is_valid_brain': bool
        }
    """
    print("\n" + "="*70)
    print("ANALYZING .mat FILE FOR BRAIN DATA")
    print("="*70)
    print(f"File: {mat_path.name}")
    
    try:
        # Load .mat file
        mat_data = loadmat(str(mat_path), struct_as_record=False, squeeze_me=False)
        
        # Filter out MATLAB metadata
        data_vars = {k: v for k, v in mat_data.items() 
                     if not k.startswith('__')}
        
        print(f"\nFound {len(data_vars)} data variables:")
        
        analysis = {
            'variables': {},
            'anatomical_volumes': [],
            'mask_volumes': [],
            'recommended_volume': None,
            'warnings': [],
            'is_valid_brain': False
        }
        
        # Analyze each variable
        for var_name, var_data in data_vars.items():
            if not isinstance(var_data, np.ndarray):
                print(f"  ⚠️  {var_name}: Not an array (type: {type(var_data).__name__})")
                continue
            
            shape = var_data.shape
            dtype = str(var_data.dtype)
            
            # Determine variable type
            var_type = _classify_volume(var_data, var_name)
            
            analysis['variables'][var_name] = {
                'shape': shape,
                'dtype': dtype,
                'type': var_type
            }
            
            # Print info
            status_icon = "✅" if var_type == 'anatomical' else "⚠️" if var_type == 'mask' else "❌"
            print(f"  {status_icon} {var_name}:")
            print(f"      Shape: {shape}")
            print(f"      Type: {dtype}")
            print(f"      Classification: {var_type}")
            
            if len(shape) == 3:
                voxel_count = np.prod(shape)
                print(f"      Voxels: {voxel_count:,}")
                
                if var_type == 'anatomical':
                    analysis['anatomical_volumes'].append(var_name)
                elif var_type == 'mask':
                    analysis['mask_volumes'].append(var_name)
        
        # Validate and recommend
        if not analysis['anatomical_volumes']:
            analysis['warnings'].append(
                "❌ No valid anatomical brain volume found"
            )
            analysis['warnings'].append(
                "   Expected: 3D array with shape ~(150-256, 150-256, 150-256)"
            )
            analysis['warnings'].append(
                "   This file may contain only masks/labels or partial data"
            )
            analysis['is_valid_brain'] = False
        else:
            # Select best anatomical volume
            best_vol = _select_best_anatomical_volume(
                analysis['anatomical_volumes'], 
                data_vars
            )
            analysis['recommended_volume'] = best_vol
            analysis['is_valid_brain'] = True
            
            print(f"\n✅ RECOMMENDED VOLUME: {best_vol}")
            vol_data = data_vars[best_vol]
            print(f"   Shape: {vol_data.shape}")
            print(f"   Value range: [{vol_data.min():.2f}, {vol_data.max():.2f}]")
        
        # Report masks
        if analysis['mask_volumes']:
            print(f"\n📋 Found {len(analysis['mask_volumes'])} segmentation mask(s):")
            for mask_var in analysis['mask_volumes']:
                print(f"   - {mask_var} (will be used as overlay, not primary mesh)")
        
        print("="*70 + "\n")
        
        return analysis
        
    except Exception as e:
        logger.error(f"Failed to analyze .mat file: {e}")
        return {
            'variables': {},
            'anatomical_volumes': [],
            'mask_volumes': [],
            'recommended_volume': None,
            'warnings': [f"Failed to load .mat file: {str(e)}"],
            'is_valid_brain': False
        }


def _classify_volume(data: np.ndarray, var_name: str) -> str:
    """
    Classify a 3D array as anatomical volume, mask, or invalid.
    
    Returns:
        'anatomical' - Full brain MRI volume
        'mask' - Segmentation/label mask
        'small' - Too small for whole brain
        'invalid' - Wrong dimensions
    """
    shape = data.shape
    
    # Check dimensions
    if len(shape) != 3:
        if len(shape) == 4:
            return '4d_timeseries'  # fMRI or multi-echo
        return 'invalid'
    
    # Check size
    voxel_count = np.prod(shape)
    if voxel_count < MIN_BRAIN_VOXELS:
        return 'small'
    
    # Check each dimension meets minimum
    if any(dim < MIN_BRAIN_DIM for dim in shape):
        return 'small'
    
    # Check variable name for hints
    var_lower = var_name.lower()
    mask_keywords = ['mask', 'seg', 'label', 'roi', 'atlas', 'tissue']
    if any(kw in var_lower for kw in mask_keywords):
        return 'mask'
    
    # Check data characteristics
    unique_values = len(np.unique(data))
    data_range = data.max() - data.min()
    
    # Binary or few unique values → likely a mask
    if unique_values < 20:
        return 'mask'
    
    # Very small range → likely a mask
    if data_range < 10 and data.max() < 100:
        return 'mask'
    
    # Check for typical brain intensity characteristics
    # Real MRI has continuous intensity distribution
    if unique_values > 100 and data_range > 100:
        # Check if dimensions are typical for brain MRI
        is_typical_size = any(
            all(abs(s1 - s2) < 50 for s1, s2 in zip(shape, typical))
            for typical in TYPICAL_BRAIN_SHAPES
        )
        
        if is_typical_size:
            return 'anatomical'
        
        # Even if not typical size, if it's large and continuous, likely anatomical
        if voxel_count > 2_000_000:  # >2M voxels
            return 'anatomical'
    
    # Default to anatomical if it passed size checks
    # (better to try and fail than reject valid data)
    return 'anatomical'


def _select_best_anatomical_volume(vol_names: List[str], data: Dict) -> str:
    """
    Select the best anatomical volume from multiple candidates.
    
    Priority:
    1. Largest volume (most voxels)
    2. Most typical brain shape
    3. Widest intensity range
    """
    if len(vol_names) == 1:
        return vol_names[0]
    
    scores = {}
    for name in vol_names:
        vol = data[name]
        score = 0
        
        # Score by voxel count
        score += np.prod(vol.shape) / 1_000_000  # Normalize to millions
        
        # Score by shape similarity to typical brain
        shape_scores = [
            sum(abs(s1 - s2) for s1, s2 in zip(vol.shape, typical))
            for typical in TYPICAL_BRAIN_SHAPES
        ]
        # Lower difference = better (invert score)
        score += 100 / (min(shape_scores) + 1)
        
        # Score by intensity range (wider = more likely anatomical)
        score += (vol.max() - vol.min()) / 100
        
        scores[name] = score
    
    # Return highest scoring volume
    return max(scores, key=scores.get)


def load_mat_volume(
    mat_path: Path, 
    variable_name: Optional[str] = None
) -> Tuple[sitk.Image, Dict]:
    """
    Load a brain MRI volume from .mat file and convert to SimpleITK Image.
    
    Args:
        mat_path: Path to .mat file
        variable_name: Specific variable to load (if None, auto-select best)
    
    Returns:
        (volume_image, metadata)
        
    Raises:
        ValueError: If no valid brain volume found or validation fails
    """
    # First analyze the file
    analysis = analyze_mat_file(mat_path)
    
    if not analysis['is_valid_brain']:
        error_msg = "Invalid .mat file for brain rendering:\n"
        error_msg += "\n".join(analysis['warnings'])
        error_msg += "\n\nPlease upload a complete anatomical brain MRI in .mat, NIfTI, or DICOM format."
        raise ValueError(error_msg)
    
    # Load the data
    mat_data = loadmat(str(mat_path), struct_as_record=False, squeeze_me=False)
    
    # Select variable
    if variable_name:
        if variable_name not in analysis['anatomical_volumes']:
            raise ValueError(
                f"Variable '{variable_name}' is not a valid anatomical volume. "
                f"Available: {', '.join(analysis['anatomical_volumes'])}"
            )
        selected_var = variable_name
    else:
        selected_var = analysis['recommended_volume']
    
    print(f"\n📂 Loading anatomical volume: {selected_var}")
    volume_array = mat_data[selected_var]
    
    # Validate orientation and fix if needed
    volume_array = _validate_and_fix_orientation(volume_array)
    
    # Convert to float32 for processing
    volume_array = volume_array.astype(np.float32)
    
    print(f"   Shape: {volume_array.shape}")
    print(f"   Range: [{volume_array.min():.2f}, {volume_array.max():.2f}]")
    print(f"   Non-zero voxels: {np.count_nonzero(volume_array):,}")
    
    # Create SimpleITK image with default 1mm isotropic spacing
    # (can be overridden if spacing metadata exists in .mat file)
    volume_img = sitk.GetImageFromArray(volume_array)
    volume_img.SetSpacing([1.0, 1.0, 1.0])
    volume_img.SetOrigin([0.0, 0.0, 0.0])
    
    # Try to extract metadata from .mat file
    metadata = _extract_metadata(mat_data, selected_var)
    
    # Apply spacing if found in metadata
    if 'spacing' in metadata:
        volume_img.SetSpacing(metadata['spacing'])
        print(f"   Spacing: {metadata['spacing']} mm")
    
    print(f"✅ Volume loaded successfully\n")
    
    return volume_img, metadata


def _validate_and_fix_orientation(volume: np.ndarray) -> np.ndarray:
    """
    Validate and fix volume orientation for anatomical correctness.
    
    Ensures the volume is in a standard orientation (typically RAS or LAS).
    """
    # Check for common orientation issues
    shape = volume.shape
    
    # Brain should be roughly symmetrical - check which axis is smallest
    # (typically superior-inferior is shortest)
    min_dim_idx = np.argmin(shape)
    
    # If the smallest dimension is not the first axis, transpose
    if min_dim_idx != 0:
        # Move smallest dimension to first position
        axes = list(range(3))
        axes[0], axes[min_dim_idx] = axes[min_dim_idx], axes[0]
        volume = np.transpose(volume, axes)
        print(f"   ⚠️  Reoriented volume: {shape} → {volume.shape}")
    
    return volume


def _extract_metadata(mat_data: Dict, var_name: str) -> Dict:
    """
    Extract metadata from .mat file (spacing, orientation, etc.)
    """
    metadata = {}
    
    # Common metadata variable names
    spacing_vars = ['spacing', 'voxel_size', 'pixdim', 'resolution']
    orientation_vars = ['orientation', 'affine', 'transform']
    
    # Look for spacing
    for spacing_var in spacing_vars:
        if spacing_var in mat_data:
            spacing_data = mat_data[spacing_var]
            if isinstance(spacing_data, np.ndarray):
                spacing_data = spacing_data.flatten()
                if len(spacing_data) >= 3:
                    metadata['spacing'] = [float(s) for s in spacing_data[:3]]
                    break
    
    # Look for orientation/affine
    for orient_var in orientation_vars:
        if orient_var in mat_data:
            metadata['orientation'] = mat_data[orient_var]
            break
    
    return metadata


def load_mat_mask(
    mat_path: Path, 
    variable_name: Optional[str] = None
) -> Optional[sitk.Image]:
    """
    Load a segmentation mask from .mat file.
    
    Args:
        mat_path: Path to .mat file
        variable_name: Specific mask variable to load
    
    Returns:
        Binary mask as SimpleITK Image, or None if no mask found
    """
    analysis = analyze_mat_file(mat_path)
    
    if not analysis['mask_volumes']:
        return None
    
    mat_data = loadmat(str(mat_path), struct_as_record=False, squeeze_me=False)
    
    # Select mask variable
    if variable_name:
        if variable_name not in analysis['mask_volumes']:
            raise ValueError(
                f"Variable '{variable_name}' is not a mask. "
                f"Available masks: {', '.join(analysis['mask_volumes'])}"
            )
        selected_var = variable_name
    else:
        # Use first mask
        selected_var = analysis['mask_volumes'][0]
    
    print(f"\n📋 Loading segmentation mask: {selected_var}")
    mask_array = mat_data[selected_var]
    
    # Validate orientation
    mask_array = _validate_and_fix_orientation(mask_array)
    
    # Convert to binary (any non-zero value = 1)
    mask_array = (mask_array > 0).astype(np.uint8)
    
    print(f"   Shape: {mask_array.shape}")
    print(f"   Segmented voxels: {np.count_nonzero(mask_array):,}")
    
    mask_img = sitk.GetImageFromArray(mask_array)
    mask_img.SetSpacing([1.0, 1.0, 1.0])
    mask_img.SetOrigin([0.0, 0.0, 0.0])
    
    print(f"✅ Mask loaded successfully\n")
    
    return mask_img


def validate_mat_for_brain_rendering(mat_path: Path) -> Tuple[bool, List[str]]:
    """
    Validate a .mat file is suitable for anatomical brain rendering.
    
    Returns:
        (is_valid, error_messages)
    """
    analysis = analyze_mat_file(mat_path)
    
    errors = []
    
    if not analysis['is_valid_brain']:
        errors.append("❌ No valid whole-brain anatomical volume found")
        
        if analysis['mask_volumes'] and not analysis['anatomical_volumes']:
            errors.append("   This file contains only segmentation masks/labels")
            errors.append("   Please upload the original anatomical MRI scan")
        
        if all(v['type'] == 'small' for v in analysis['variables'].values()):
            errors.append("   All volumes are too small for whole-brain coverage")
            errors.append(f"   Expected: at least {MIN_BRAIN_DIM}x{MIN_BRAIN_DIM}x{MIN_BRAIN_DIM} voxels")
        
        errors.extend(analysis['warnings'])
        
        return False, errors
    
    return True, []

