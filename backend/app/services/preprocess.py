import os
import numpy as np
import SimpleITK as sitk
from pathlib import Path
import logging

from app.utils.fs import dicom_dir, derivatives_dir
from app.services.dicom_io import collect_series, read_volume_from_series_dir
from app.services.validation import validate_brain_volume

logger = logging.getLogger(__name__)


def _resample_isotropic(image: sitk.Image, spacing: float = 1.0) -> sitk.Image:
    """
    Resample image to isotropic voxel spacing while preserving all data.
    
    CRITICAL: Correctly calculates output size to avoid losing slices.
    For example, 400 slices at 0.0677mm spacing = 27.07mm physical size,
    which at 1mm spacing should give 27 slices (not 400 slices crushed to 27!).
    
    The input data may have very thin slices that oversample the volume.
    This resampling consolidates them to standard clinical resolution (1mm).
    """
    original_spacing = image.GetSpacing()
    original_size = image.GetSize()
    
    # Calculate physical size of volume
    physical_size = tuple(osz * ospc for osz, ospc in zip(original_size, original_spacing))
    
    print(f"Original: size={original_size}, spacing={original_spacing}")
    print(f"Physical size: {physical_size} mm")
    
    # Calculate new size for isotropic spacing
    out_spacing = [spacing] * 3
    out_size = [
        int(round(phys / spacing))
        for phys in physical_size
    ]
    
    print(f"Resampled: size={tuple(out_size)}, spacing={out_spacing}")
    print(f"Note: Z dimension {original_size[2]} -> {out_size[2]} (physical size={physical_size[2]:.1f}mm)")
    
    if out_size[2] < 100:
        print(f"⚠️  WARNING: Z dimension only {out_size[2]} slices!")
        print(f"   This suggests partial brain coverage (expected ~180 slices for full brain)")
        print(f"   Original Z spacing was {original_spacing[2]:.4f}mm (very thin slices)")
    
    resampler = sitk.ResampleImageFilter()
    resampler.SetOutputSpacing(out_spacing)
    resampler.SetSize(out_size)
    resampler.SetInterpolator(sitk.sitkLinear)
    resampler.SetOutputDirection(image.GetDirection())
    resampler.SetOutputOrigin(image.GetOrigin())
    resampler.SetDefaultPixelValue(0)
    
    return resampler.Execute(image)


def _normalize_zscore(image: sitk.Image) -> sitk.Image:
    arr = sitk.GetArrayFromImage(image).astype(np.float32)
    m = np.mean(arr)
    s = np.std(arr) + 1e-6
    arr = (arr - m) / s
    # Clip for stability
    arr = np.clip(arr, -3.0, 3.0)
    img = sitk.GetImageFromArray(arr)
    img.CopyInformation(image)
    return img


def build_volume(study_id: str):
    """
    Build normalized 3D volume from DICOM series or existing NIfTI with validation.
    Ensures we have complete anatomical brain data, not fragments.
    
    If volume.nii.gz already exists (from multi-format upload), use that instead of DICOM.
    """
    import zipfile
    import shutil
    
    deriv_dir = Path(derivatives_dir(study_id))
    dcm_dir = Path(dicom_dir(study_id))
    
    # Ensure derivatives directory exists with explicit creation
    deriv_dir.mkdir(parents=True, exist_ok=True)
    logger.info(f"Derivatives directory: {deriv_dir} (exists: {deriv_dir.exists()})")
    
    existing_volume = deriv_dir / "volume.nii.gz"
    
    # Handle any single pending uploaded file (ZIP/NIfTI/MAT/DICOM)
    pending_files = list(dcm_dir.parent.glob("upload.*"))
    if pending_files and not existing_volume.exists():
        upload_path = pending_files[0]
        print(f"Found uploaded file: {upload_path.name}")
        try:
            # Use universal loader to handle ZIP, NIfTI, MAT, or DICOM
            from app.services.file_handlers import load_volume_from_file
            vol_img, mask_img, meta = load_volume_from_file(upload_path, extract_dir=dcm_dir)

            # Validate volume before saving
            vol_arr = sitk.GetArrayFromImage(vol_img)
            logger.info(f"Loaded volume shape: {vol_arr.shape}, spacing: {vol_img.GetSpacing()}")
            
            if vol_arr.shape[0] < 10:
                raise ValueError(
                    f"Volume has only {vol_arr.shape[0]} slices - this is insufficient for brain imaging. "
                    f"Expected at least 20 slices. Please check the uploaded data."
                )
            
            # Ensure derivatives directory is writable
            test_file = deriv_dir / ".write_test"
            try:
                test_file.write_text("test")
                test_file.unlink()
            except Exception as e:
                raise RuntimeError(
                    f"Cannot write to derivatives directory {deriv_dir}: {e}. "
                    f"Check disk space and permissions."
                )

            # Save volume
            logger.info(f"Writing volume to {existing_volume}")
            sitk.WriteImage(vol_img, str(existing_volume))
            print(f"✅ Saved volume: {existing_volume}")

            # Save mask if present (ground truth from upload)
            if mask_img is not None:
                # Save ONLY as backup (ground truth) - segmentation will create mask.nii.gz
                backup_path = deriv_dir / "mask_automatic_backup.nii.gz"
                sitk.WriteImage(mask_img, str(backup_path))
                print(f"✅ Saved ground truth mask as backup: {backup_path}")
                print(f"   (Automatic segmentation will create mask.nii.gz for comparison)")

            # Clean up the uploaded file once processed
            try:
                upload_path.unlink()
            except Exception:
                pass
        except Exception as e:
            print(f"❌ Failed to process uploaded file: {str(e)}")
            raise
    
    # Check for .mat files and convert to NIfTI
    mat_files = list(dcm_dir.rglob("*.mat"))
    if mat_files and not existing_volume.exists():
        print(f"Found {len(mat_files)} .mat files, loading as MATLAB slices...")
        from app.services.file_handlers import load_matlab_slices_to_volume
        
        try:
            volume, mask = load_matlab_slices_to_volume(sorted(mat_files))
            
            # Save volume
            sitk.WriteImage(volume, str(existing_volume))
            print(f"✅ Saved volume from .mat files: {existing_volume}")
            
            # Save mask if present (ground truth from .mat files)
            if mask is not None:
                # Save ONLY as backup (ground truth) - segmentation will create mask.nii.gz
                backup_path = deriv_dir / "mask_automatic_backup.nii.gz"
                sitk.WriteImage(mask, str(backup_path))
                print(f"✅ Saved ground truth mask from .mat as backup: {backup_path}")
                print(f"   (Automatic segmentation will create mask.nii.gz for comparison)")
            
            print(f"Volume exists check: {existing_volume.exists()}")
                
        except Exception as e:
            print(f"❌ Failed to load .mat files: {str(e)}")
            import traceback
            print(traceback.format_exc())
            raise ValueError(f"MATLAB file loading failed: {str(e)}")
    
    # Check if volume already exists from upload (e.g., NIfTI/MAT/ZIP conversion)
    if existing_volume.exists():
        print(f"Using existing volume from upload: {existing_volume}")
        vol = sitk.ReadImage(str(existing_volume))
        
        # Get current properties
        current_size = vol.GetSize()
        current_spacing = vol.GetSpacing()
        arr = sitk.GetArrayFromImage(vol)
        
        print(f"Input volume: size={current_size}, spacing={current_spacing}")
        print(f"Array: shape={arr.shape}, dtype={arr.dtype}, range=[{arr.min():.1f}, {arr.max():.1f}]")
        
        # Check if already preprocessed (normalized values around -3 to +3)
        is_normalized = arr.dtype in [np.float32, np.float64] and abs(arr.mean()) < 1.0 and arr.std() < 2.0
        needs_resampling = max(current_size) > 256  # Downsample if too large
        
        if needs_resampling or not is_normalized:
            print(f"\n🔄 Preprocessing required:")
            if needs_resampling:
                print(f"  - Resampling (current max dimension: {max(current_size)} > 256)")
            if not is_normalized:
                print(f"  - Normalizing (current range not standardized)")
            
            # Resample to reasonable size (max 256 on any axis)
            if needs_resampling:
                # Calculate target spacing to get ~256 max dimension
                max_dim_idx = current_size.index(max(current_size))
                target_spacing_factor = current_size[max_dim_idx] / 256.0
                target_spacing = tuple(s * target_spacing_factor for s in current_spacing)
                
                print(f"  Resampling to target spacing: {target_spacing}")
                
                resampler = sitk.ResampleImageFilter()
                resampler.SetOutputSpacing(target_spacing)
                
                # Calculate output size
                out_size = [
                    int(round(current_size[i] * current_spacing[i] / target_spacing[i]))
                    for i in range(3)
                ]
                resampler.SetSize(out_size)
                resampler.SetInterpolator(sitk.sitkLinear)
                resampler.SetOutputDirection(vol.GetDirection())
                resampler.SetOutputOrigin(vol.GetOrigin())
                resampler.SetDefaultPixelValue(0)
                
                vol = resampler.Execute(vol)
                print(f"  ✅ Resampled to: size={vol.GetSize()}, spacing={vol.GetSpacing()}")
            
            # Normalize intensity
            print(f"  Normalizing intensity...")
            vol = _normalize_zscore(vol)
            print(f"  ✅ Normalized")
            
            # Save preprocessed version
            sitk.WriteImage(vol, str(existing_volume))
            print(f"  ✅ Saved preprocessed volume")
        else:
            print(f"✅ Volume already preprocessed, using as-is")
        
        # Validate
        validation = validate_brain_volume(vol)
        print(f"\n=== Volume Validation ===")
        print(f"Type: {validation['type']}")
        print(f"Shape: {validation['shape']}")
        print(f"Coverage: {validation['coverage']:.1f}%")
        
        if validation['warnings']:
            print(f"Warnings:")
            for w in validation['warnings']:
                print(f"  {w}")
        
        if validation['is_valid']:
            print(f"✅ Valid full-brain volume\n")
        
        size = vol.GetSize()
        spacing = vol.GetSpacing()
        
        return {
            "volume_path": str(existing_volume),
            "size": {"x": size[0], "y": size[1], "z": size[2]},
            "spacing": {"x": spacing[0], "y": spacing[1], "z": spacing[2]},
            "validation": {
                "is_valid": validation['is_valid'],
                "type": validation['type'],
                "coverage": validation['coverage'],
                "warnings": validation['warnings']
            }
        }
    
    # Otherwise, process DICOM files with comprehensive validation
    print(f"\n🔍 Running comprehensive DICOM validation...")
    
    try:
        from app.services.dicom_validator import validate_dicom_upload
        validation_report = validate_dicom_upload(dcm_dir)
        
        if not validation_report.get("has_valid_series"):
            # Build detailed error message
            error_lines = ["❌ DICOM Upload Validation Failed\n"]
            error_lines.extend(validation_report.get("errors", []))
            error_lines.append("\n💡 Recommendations:")
            error_lines.extend(validation_report.get("recommendations", []))
            
            if validation_report.get("series_list"):
                error_lines.append(f"\n📋 Found {len(validation_report['series_list'])} series:")
                for series in validation_report["series_list"][:5]:
                    error_lines.append(
                        f"  • {series.get('series_description', 'Unknown')} "
                        f"({series.get('num_slices', 0)} slices, "
                        f"{series.get('modality', 'Unknown')}, "
                        f"{'VALID' if series.get('valid') else 'INVALID'})"
                    )
            
            raise ValueError("\n".join(error_lines))
        
        selected_series = validation_report["selected_series"]
        print(f"\n✅ VALIDATED SERIES SELECTED:")
        print(f"   Description: {selected_series['series_description']}")
        print(f"   Modality: {selected_series['modality']}")
        print(f"   Slices: {selected_series['num_slices']}")
        print(f"   Quality Score: {selected_series['quality_score']:.0f}%")
        
        if selected_series.get("has_gaps"):
            print(f"\n⚠️  WARNING: {len(selected_series['gaps'])} gap(s) detected in slice positions")
            for gap in selected_series['gaps'][:3]:
                print(f"   - Gap of {gap['gap_mm']}mm at slice index {gap['index']}")
        
        # Get series UID to load files
        series_uid = selected_series['series_uid']
        
    except ImportError:
        logger.warning("dicom_validator not available, falling back to legacy series selection")
        # Fallback to old method
        from app.services.dicom_series_selector import (
            analyze_dicom_directory,
            select_best_anatomical_series,
        )
        series_analysis = analyze_dicom_directory(dcm_dir)
        if not series_analysis:
            raise ValueError("No DICOM files found")
        selected = select_best_anatomical_series(series_analysis)
        if not selected:
            raise ValueError("No suitable anatomical series found")
        series_uid, series_info = selected
    
    # Now use the old dicom_io to load the validated series
    from app.services.dicom_io import collect_series, read_volume_from_series_dir
    from app.services.dicom_series_selector import sort_series_by_position
    
    print(f"\n🔧 Loading DICOM series {series_uid[:16]}...")
    series_map = collect_series(dcm_dir)
    
    if series_uid not in series_map:
        raise ValueError(f"Selected series {series_uid} not found in directory")
    
    series_files = series_map[series_uid]
    
    # Sort files by anatomical position
    print(f"🔧 Sorting {len(series_files)} slices by ImagePositionPatient...")
    series_files = sort_series_by_position(series_files)
    print(f"✅ Slices sorted in anatomical order")
    
    print(f"\n📖 Reading DICOM volume from {len(series_files)} slices...")
    vol = read_volume_from_series_dir(series_files)
    
    # Read raw volume
    print(f"\n📖 Reading DICOM volume from {len(series_files)} slices...")
    vol = read_volume_from_series_dir(series_files)
    print(f"✅ Volume loaded: {vol.GetSize()} voxels, spacing: {vol.GetSpacing()}")

    
    # CRITICAL: Validate this is full brain, not mask/fragment
    validation = validate_brain_volume(vol)
    print(f"\n=== Volume Validation ===")
    print(f"Type: {validation['type']}")
    print(f"Shape: {validation['shape']}")
    print(f"Coverage: {validation['coverage']:.1f}%")
    print(f"Intensity range: {validation.get('intensity_range', 'N/A')}")
    print(f"Intensity peaks: {validation.get('num_intensity_peaks', 'N/A')}")
    
    if validation['warnings']:
        print(f"Warnings:")
        for w in validation['warnings']:
            print(f"  - {w}")
    
    if not validation['is_valid']:
        # Still process but add note to study
        note = f"Volume validation failed: {validation['type']}. " + "; ".join(validation['warnings'][:2])
        print(f"\n⚠️  WARNING: {note}")
        print("Proceeding anyway, but results may not show full anatomical brain.\n")
    else:
        print(f"✅ Valid full-brain volume\n")
    
    # Resample to isotropic spacing
    iso = _resample_isotropic(vol, spacing=1.0)
    
    # Normalize intensity
    norm = _normalize_zscore(iso)

    # Save volume
    out_dir = derivatives_dir(study_id)
    vol_path = os.path.join(out_dir, "volume.nii.gz")
    sitk.WriteImage(norm, vol_path)

    size = norm.GetSize()
    spacing = norm.GetSpacing()
    
    return {
        "volume_path": vol_path,
        "size": {"x": size[0], "y": size[1], "z": size[2]},
        "spacing": {"x": spacing[0], "y": spacing[1], "z": spacing[2]},
        "validation": {
            "is_valid": validation['is_valid'],
            "type": validation['type'],
            "coverage": validation['coverage'],
            "warnings": validation['warnings']
        }
    }


# Alias for API consistency
def run(study_id: str):
    """Preprocess DICOM data into a normalized volume."""
    return build_volume(study_id)
