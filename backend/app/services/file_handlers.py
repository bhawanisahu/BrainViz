"""
Multi-format file handlers for medical imaging data.
Supports: DICOM, NIfTI, MATLAB .mat, ZIP archives, and TAR archives.
"""
import os
import zipfile
import tarfile
import tempfile
import shutil
from pathlib import Path
from typing import Optional, Dict, Tuple, List
import numpy as np
import SimpleITK as sitk
import nibabel as nib
from scipy.io import loadmat
import h5py

from app.services.validation import validate_brain_volume


class FileFormatError(Exception):
    """Raised when file format is not recognized or invalid."""
    pass


def detect_file_type(file_path: Path) -> str:
    """
    Detect medical imaging file type.
    
    Returns: 'dicom', 'nifti', 'matlab', 'zip', 'tar', 'unknown'
    """
    suffix = file_path.suffix.lower()
    
    if suffix in ['.nii', '.gz']:
        return 'nifti'
    elif suffix == '.mat':
        return 'matlab'
    elif suffix == '.zip':
        return 'zip'
    elif suffix in ['.tar', '.tgz', '.tar.gz', '.tar.bz2']:
        return 'tar'
    elif suffix in ['.dcm', '.dicom', '']:
        # Check if it's actually a DICOM file
        try:
            import pydicom
            pydicom.dcmread(str(file_path), stop_before_pixels=True)
            return 'dicom'
        except:
            pass
    
    return 'unknown'


def load_nifti_volume(file_path: Path) -> Tuple[sitk.Image, Optional[sitk.Image]]:
    """
    Load NIfTI file(s) as SimpleITK image.
    
    Returns: (volume_image, mask_image or None)
    
    Handles:
    - Single .nii/.nii.gz file (volume only)
    - Paired files: name.nii + name_seg.nii (volume + mask)
    """
    print(f"Loading NIfTI: {file_path}")
    
    # Load main volume
    try:
        nii_img = nib.load(str(file_path))
        data = nii_img.get_fdata()
        
        # Handle 4D data (multi-channel MRI: T1, T1ce, T2, FLAIR)
        if data.ndim == 4:
            print(f"  4D volume detected with {data.shape[3]} channels - using first channel only")
            data = data[..., 0]  # Take first channel (usually T1)
        
        # Convert to SimpleITK (NIfTI is typically X,Y,Z, SimpleITK expects Z,Y,X for GetArrayFromImage)
        # But we need to use GetImageFromArray which expects Z,Y,X input
        if data.ndim == 3:
            # Reorder from (X,Y,Z) to (Z,Y,X) for SimpleITK
            data = np.transpose(data, (2, 1, 0))
        
        volume = sitk.GetImageFromArray(data.astype(np.float32))
        
        # Set spacing from header (in X,Y,Z order for SimpleITK)
        if hasattr(nii_img.header, 'get_zooms'):
            zooms = nii_img.header.get_zooms()[:3]
            # Reverse to match SimpleITK's X,Y,Z order
            volume.SetSpacing([float(zooms[2]), float(zooms[1]), float(zooms[0])])
        
        print(f"  Shape: {data.shape} (Z,Y,X)")
        print(f"  Spacing: {volume.GetSpacing()}")
        print(f"  Value range: [{data.min():.2f}, {data.max():.2f}]")
        
    except Exception as e:
        raise FileFormatError(f"Failed to load NIfTI file: {e}")
    
    # Look for accompanying segmentation mask
    mask = None
    base_name = file_path.stem.replace('.nii', '')
    
    # First check: same directory with common suffixes
    for suffix in ['_seg', '_mask', '_label', '_segmentation']:
        mask_path = file_path.parent / f"{base_name}{suffix}.nii.gz"
        if not mask_path.exists():
            mask_path = file_path.parent / f"{base_name}{suffix}.nii"
        
        if mask_path.exists():
            print(f"  Found mask: {mask_path.name}")
            try:
                mask_nii = nib.load(str(mask_path))
                mask_data = mask_nii.get_fdata()
                
                # Handle 4D masks (take first channel)
                if mask_data.ndim == 4:
                    print(f"  4D mask detected - using first channel")
                    mask_data = mask_data[..., 0]
                
                mask = sitk.GetImageFromArray(mask_data.transpose(2, 1, 0).astype(np.uint8))
                mask.SetSpacing(volume.GetSpacing())
                break
            except Exception as e:
                print(f"  Warning: Failed to load mask: {e}")
    
    # Second check: BraTS-style labelsTr folder
    if mask is None and 'imagesTr' in str(file_path):
        labels_path = Path(str(file_path).replace('imagesTr', 'labelsTr'))
        if labels_path.exists():
            print(f"  Found BraTS-style label: {labels_path.name}")
            try:
                mask_nii = nib.load(str(labels_path))
                mask_data = mask_nii.get_fdata()
                
                # Handle 4D masks
                if mask_data.ndim == 4:
                    print(f"  4D mask detected - using first channel")
                    mask_data = mask_data[..., 0]
                
                mask = sitk.GetImageFromArray(mask_data.transpose(2, 1, 0).astype(np.uint8))
                mask.SetSpacing(volume.GetSpacing())
            except Exception as e:
                print(f"  Warning: Failed to load BraTS label: {e}")
    
    return volume, mask


def load_matlab_volume(file_path: Path) -> Tuple[sitk.Image, Optional[sitk.Image]]:
    """
    Load MATLAB .mat file containing 3D brain volume.
    Supports both old format (scipy.io.loadmat) and v7.3 HDF5 format (h5py).
    
    Expected structures:
    - Single 3D array (variable name: 'volume', 'data', 'img', 'brain', etc.)
    - Struct with fields: volume, mask, spacing
    
    Returns: (volume_image, mask_image or None)
    """
    print(f"Loading MATLAB .mat: {file_path}")
    
    # Try loading with scipy.io first (older MATLAB formats)
    mat_data = None
    try:
        mat_data = loadmat(str(file_path))
        print("  Loaded with scipy.io.loadmat (MATLAB < v7.3)")
    except NotImplementedError:
        # MATLAB v7.3 uses HDF5 format
        print("  Trying h5py for MATLAB v7.3 format...")
        try:
            mat_data = {}
            with h5py.File(str(file_path), 'r') as f:
                # Recursively extract all datasets from HDF5 groups
                def extract_datasets(group, prefix=''):
                    for key in group.keys():
                        item = group[key]
                        full_key = f"{prefix}/{key}" if prefix else key
                        if isinstance(item, h5py.Dataset):
                            mat_data[full_key] = np.array(item)
                        elif isinstance(item, h5py.Group):
                            # Recursively explore groups (MATLAB structs)
                            extract_datasets(item, full_key)
                
                extract_datasets(f)
            print(f"  Loaded with h5py (MATLAB v7.3) - found {len(mat_data)} datasets")
        except Exception as e:
            raise FileFormatError(f"Failed to load .mat file with h5py: {e}")
    except Exception as e:
        raise FileFormatError(f"Failed to load .mat file: {e}")
    
    # Filter out MATLAB metadata
    arrays = {k: v for k, v in mat_data.items() if not k.startswith('__') and not k.startswith('#')}
    
    if not arrays:
        raise FileFormatError("No data arrays found in .mat file")
    
    print(f"  Found variables: {list(arrays.keys())[:10]}...")  # Show first 10
    
    # Try to find volume array
    volume_data = None
    mask_data = None
    spacing = None
    
    # Check for common variable names (including nested paths)
    for vol_name in ['volume', 'data', 'img', 'image', 'brain', 'mri', 'cjdata/image', 'cjdata/data']:
        if vol_name in arrays:
            volume_data = arrays[vol_name]
            print(f"  Found volume at: '{vol_name}'")
            break
    
    # If not found, search for any 3D array
    if volume_data is None:
        for name, data in arrays.items():
            if isinstance(data, np.ndarray) and data.ndim == 3 and data.size > 1000:  # Must have reasonable size
                volume_data = data
                print(f"  Using array '{name}' as volume (shape: {data.shape})")
                break
    
    # If still not found, look inside the first variable for nested data
    if volume_data is None and len(arrays) > 0:
        first_var_name = list(arrays.keys())[0]
        first_var = arrays[first_var_name]
        print(f"  Examining '{first_var_name}': type={type(first_var)}, shape={getattr(first_var, 'shape', 'N/A')}")
    
    if volume_data is None:
        available_shapes = {k: v.shape for k, v in arrays.items() if isinstance(v, np.ndarray)}
        
        # Provide helpful error message
        error_msg = f"❌ No 3D volume array found in .mat file.\n\n"
        error_msg += f"Available arrays:\n"
        for name, shape in available_shapes.items():
            dims = len(shape)
            if dims == 1:
                error_msg += f"  • '{name}': {shape} (1D - not a volume)\n"
            elif dims == 2:
                error_msg += f"  • '{name}': {shape} (2D - not a 3D volume)\n"
            else:
                error_msg += f"  • '{name}': {shape} ({dims}D)\n"
        
        error_msg += f"\n💡 Expected format:\n"
        error_msg += f"  • MATLAB file should contain a 3D array (e.g., 155×512×512 for brain MRI)\n"
        error_msg += f"  • Variable names like: 'volume', 'data', 'img', 'image', 'brain', 'mri'\n"
        error_msg += f"  • ZIP files with multiple .mat files (one per slice) are supported\n"
        error_msg += f"\n📁 Supported formats:\n"
        error_msg += f"  • DICOM series (.dcm files or ZIP)\n"
        error_msg += f"  • NIfTI volumes (.nii or .nii.gz)\n"
        error_msg += f"  • MATLAB 3D arrays (.mat)\n"
        error_msg += f"  • ZIP with numbered .mat slice files (2299.mat, 2300.mat, ...)\n"
        
        raise FileFormatError(error_msg)
    
    # Check for mask
    for mask_name in ['mask', 'seg', 'segmentation', 'label']:
        if mask_name in arrays:
            mask_data = arrays[mask_name]
            print(f"  Found mask: '{mask_name}'")
            break
    
    # Check for spacing
    for spacing_name in ['spacing', 'voxel_size', 'pixdim']:
        if spacing_name in arrays:
            spacing = arrays[spacing_name].flatten()[:3]
            print(f"  Found spacing: {spacing}")
            break
    
    # Validate volume shape
    if volume_data.ndim != 3:
        raise FileFormatError(f"Volume must be 3D, got {volume_data.ndim}D array")
    
    print(f"  Volume shape: {volume_data.shape}")
    print(f"  Value range: [{volume_data.min():.2f}, {volume_data.max():.2f}]")
    
    # Convert to SimpleITK (MATLAB is typically (X,Y,Z), we need (Z,Y,X))
    volume = sitk.GetImageFromArray(volume_data.transpose(2, 1, 0))
    
    if spacing is not None:
        volume.SetSpacing(tuple(spacing))
    else:
        print("  Warning: No spacing info, using default 1mm isotropic")
        volume.SetSpacing((1.0, 1.0, 1.0))
    
    # Convert mask if present
    mask = None
    if mask_data is not None:
        if mask_data.shape == volume_data.shape:
            mask = sitk.GetImageFromArray(mask_data.transpose(2, 1, 0))
            mask.SetSpacing(volume.GetSpacing())
        else:
            print(f"  Warning: Mask shape {mask_data.shape} doesn't match volume {volume_data.shape}")
    
    return volume, mask


def load_matlab_slices_to_volume(mat_files: List[Path]) -> Tuple[sitk.Image, Optional[sitk.Image]]:
    """
    Load multiple 2D .mat files and stack them into a 3D volume.
    
    Common format: Each .mat contains cjdata/image (2D slice) and cjdata/tumorMask (2D mask)
    
    Returns: (volume_image, mask_image or None)
    """
    print(f"Stacking {len(mat_files)} .mat slices into 3D volume...")
    
    # Sort files by number in filename (e.g., 2299.mat, 2300.mat, ...)
    sorted_files = sorted(mat_files, key=lambda f: int(''.join(filter(str.isdigit, f.stem)) or 0))
    
    slices = []
    mask_slices = []
    has_masks = False
    
    for i, mat_file in enumerate(sorted_files):
        try:
            # Load with h5py (MATLAB v7.3)
            with h5py.File(str(mat_file), 'r') as f:
                # Try common paths for image data
                image_data = None
                for path in ['cjdata/image', 'image', 'data', 'slice']:
                    if path in f or path.split('/')[-1] in f:
                        try:
                            if '/' in path:
                                parts = path.split('/')
                                image_data = np.array(f[parts[0]][parts[1]])
                            else:
                                image_data = np.array(f[path])
                            break
                        except:
                            continue
                
                if image_data is None:
                    # Fallback: find first 2D dataset
                    for key in f.keys():
                        item = f[key]
                        if isinstance(item, h5py.Group):
                            for subkey in item.keys():
                                data = np.array(item[subkey])
                                if data.ndim == 2:
                                    image_data = data
                                    break
                        elif isinstance(item, h5py.Dataset):
                            data = np.array(item)
                            if data.ndim == 2:
                                image_data = data
                                break
                
                if image_data is None or image_data.ndim != 2:
                    print(f"  Warning: Skipping {mat_file.name} - no 2D image found")
                    continue
                
                slices.append(image_data)
                
                # Try to load mask
                mask_data = None
                for path in ['cjdata/tumorMask', 'cjdata/label', 'mask', 'label', 'seg']:
                    try:
                        if '/' in path:
                            parts = path.split('/')
                            mask_data = np.array(f[parts[0]][parts[1]])
                        else:
                            mask_data = np.array(f[path])
                        if mask_data.ndim == 2:
                            has_masks = True
                            mask_slices.append(mask_data)
                            break
                    except:
                        continue
                
                if mask_data is None and has_masks:
                    # Add empty mask to maintain alignment
                    mask_slices.append(np.zeros_like(image_data))
                
        except Exception as e:
            print(f"  Warning: Failed to load {mat_file.name}: {e}")
            continue
        
        if (i + 1) % 100 == 0:
            print(f"  Loaded {i + 1}/{len(sorted_files)} slices...")
    
    if not slices:
        raise FileFormatError("No valid 2D slices found in .mat files")
    
    print(f"  Successfully loaded {len(slices)} slices")
    print(f"  Slice shape: {slices[0].shape}")
    print(f"  Value range: [{np.min(slices):.2f}, {np.max(slices):.2f}]")
    
    # Stack into 3D volume
    volume_array = np.stack(slices, axis=0)  # Shape: (Z, Y, X)
    print(f"  3D Volume shape: {volume_array.shape}")
    
    # Convert to SimpleITK
    volume = sitk.GetImageFromArray(volume_array)
    volume.SetSpacing((1.0, 1.0, 1.0))  # Default 1mm isotropic
    
    # Stack masks if available
    mask = None
    if has_masks and len(mask_slices) == len(slices):
        mask_array = np.stack(mask_slices, axis=0)
        mask = sitk.GetImageFromArray(mask_array.astype(np.uint8))
        mask.SetSpacing((1.0, 1.0, 1.0))
        print(f"  Tumor mask shape: {mask_array.shape}, labels: {np.unique(mask_array)}")
    
    return volume, mask


def extract_zip_and_detect(zip_path: Path, extract_dir: Path) -> Dict[str, any]:
    """
    Extract ZIP archive and detect contents.
    Automatically removes macOS metadata folders (__MACOSX).
    
    Returns dict with:
        - type: 'dicom', 'nifti', 'matlab', 'mixed'
        - files: list of extracted file paths
        - primary_file: main file to process
    """
    print(f"Extracting ZIP: {zip_path}")
    
    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(extract_dir)
    except Exception as e:
        raise FileFormatError(f"Failed to extract ZIP: {e}")
    
    # Remove macOS metadata folders
    macosx_dir = extract_dir / "__MACOSX"
    if macosx_dir.exists():
        shutil.rmtree(macosx_dir)
        print(f"  Removed __MACOSX metadata folder")
    
    # Scan extracted files
    nifti_files = []
    mat_files = []
    dicom_files = []
    
    # Skip list for file scanning
    skip_folders = {'__MACOSX', '.DS_Store', 'Thumbs.db', '.AppleDouble'}
    
    for root, dirs, files in os.walk(extract_dir):
        # Skip metadata folders
        dirs[:] = [d for d in dirs if d not in skip_folders]
        
        # Skip if in metadata folder
        if any(skip_name in root for skip_name in skip_folders):
            continue
        
        for file in files:
            # Skip hidden/metadata files
            if file.startswith('.') or file.startswith('._'):
                continue
            file_path = Path(root) / file
            file_type = detect_file_type(file_path)
            
            if file_type == 'nifti':
                nifti_files.append(file_path)
            elif file_type == 'matlab':
                mat_files.append(file_path)
            elif file_type == 'dicom':
                dicom_files.append(file_path)
    
    print(f"  Found: {len(nifti_files)} NIfTI, {len(mat_files)} .mat, {len(dicom_files)} DICOM files")
    
    # Determine primary type
    if nifti_files:
        # Prefer volume files over mask files
        volume_files = [f for f in nifti_files if not any(x in f.name.lower() for x in ['seg', 'mask', 'label'])]
        primary_file = volume_files[0] if volume_files else nifti_files[0]
        return {'type': 'nifti', 'files': nifti_files, 'primary_file': primary_file}
    
    elif mat_files:
        return {'type': 'matlab', 'files': mat_files, 'primary_file': mat_files[0]}
    
    elif dicom_files:
        return {'type': 'dicom', 'files': dicom_files, 'primary_file': extract_dir}
    
    else:
        raise FileFormatError("No recognized medical imaging files found in ZIP")


def extract_tar_and_detect(tar_path: Path, extract_dir: Path) -> Dict[str, any]:
    """
    Extract TAR archive and detect contents.
    Automatically removes macOS metadata folders (__MACOSX).
    
    Returns dict with:
        - type: 'dicom', 'nifti', 'matlab', 'mixed'
        - files: list of extracted file paths
        - primary_file: main file to process
    """
    print(f"Extracting TAR: {tar_path}")
    
    try:
        with tarfile.open(tar_path, 'r:*') as tar_ref:
            tar_ref.extractall(extract_dir)
    except Exception as e:
        raise FileFormatError(f"Failed to extract TAR: {e}")
    
    # Remove macOS metadata folders
    macosx_dir = extract_dir / "__MACOSX"
    if macosx_dir.exists():
        shutil.rmtree(macosx_dir)
        print(f"  Removed __MACOSX metadata folder")
    
    # Scan extracted files (same logic as ZIP)
    nifti_files = []
    mat_files = []
    dicom_files = []
    
    skip_folders = {'__MACOSX', '.DS_Store', 'Thumbs.db', '.AppleDouble'}
    
    for root, dirs, files in os.walk(extract_dir):
        dirs[:] = [d for d in dirs if d not in skip_folders]
        if any(skip_name in root for skip_name in skip_folders):
            continue
        
        for file in files:
            if file.startswith('.') or file.startswith('._'):
                continue
            file_path = Path(root) / file
            file_type = detect_file_type(file_path)
            
            if file_type == 'nifti':
                nifti_files.append(file_path)
            elif file_type == 'matlab':
                mat_files.append(file_path)
            elif file_type == 'dicom':
                dicom_files.append(file_path)
    
    print(f"  Found: {len(nifti_files)} NIfTI, {len(mat_files)} .mat, {len(dicom_files)} DICOM files")
    
    # Determine primary type
    if nifti_files:
        volume_files = [f for f in nifti_files if not any(x in f.name.lower() for x in ['seg', 'mask', 'label'])]
        primary_file = volume_files[0] if volume_files else nifti_files[0]
        return {'type': 'nifti', 'files': nifti_files, 'primary_file': primary_file}
    
    elif mat_files:
        return {'type': 'matlab', 'files': mat_files, 'primary_file': mat_files[0]}
    
    elif dicom_files:
        return {'type': 'dicom', 'files': dicom_files, 'primary_file': extract_dir}
    
    else:
        raise FileFormatError("No recognized medical imaging files found in TAR")


def load_volume_from_file(file_path: Path, extract_dir: Optional[Path] = None) -> Tuple[sitk.Image, Optional[sitk.Image], Dict]:
    """
    Universal loader for medical imaging files.
    
    Handles: DICOM folders, NIfTI files, .mat files, ZIP archives, TAR archives
    
    Returns: (volume_image, mask_image or None, metadata dict)
    
    Validates:
    - File exists and is readable
    - Contains full 3D brain volume (not mask-only or partial)
    - Proper shape and spacing
    """
    if not file_path.exists():
        raise FileFormatError(f"File not found: {file_path}")
    
    file_type = detect_file_type(file_path)
    print(f"\n=== Loading {file_type.upper()} file: {file_path.name} ===")
    
    volume = None
    mask = None
    metadata = {'source_type': file_type}
    
    try:
        if file_type == 'zip':
            # Extract and recursively process
            if extract_dir is None:
                extract_dir = Path(tempfile.mkdtemp())
            
            zip_info = extract_zip_and_detect(file_path, extract_dir)
            metadata['zip_contents'] = zip_info['type']
            
            # Process extracted content
            if zip_info['type'] == 'nifti':
                volume, mask = load_nifti_volume(zip_info['primary_file'])
            elif zip_info['type'] == 'matlab':
                # Check if multiple .mat files (slice stack) or single file
                if len(zip_info['files']) > 1:
                    print(f"Detected {len(zip_info['files'])} .mat files - treating as slice stack")
                    volume, mask = load_matlab_slices_to_volume(zip_info['files'])
                    metadata['mat_slice_count'] = len(zip_info['files'])
                else:
                    volume, mask = load_matlab_volume(zip_info['primary_file'])
            elif zip_info['type'] == 'dicom':
                # Use existing DICOM loader
                from app.services.dicom_io import collect_series, read_volume_from_series_dir
                series_map = collect_series(zip_info['primary_file'])
                if series_map:
                    largest_series = max(series_map.values(), key=len)
                    volume = read_volume_from_series_dir(largest_series)
                    metadata['dicom_series_count'] = len(series_map)
                    metadata['dicom_files'] = len(largest_series)
        
        elif file_type == 'tar':
            # Extract and recursively process TAR
            if extract_dir is None:
                extract_dir = Path(tempfile.mkdtemp())
            
            tar_info = extract_tar_and_detect(file_path, extract_dir)
            metadata['tar_contents'] = tar_info['type']
            
            # Process extracted content (same as ZIP)
            if tar_info['type'] == 'nifti':
                volume, mask = load_nifti_volume(tar_info['primary_file'])
            elif tar_info['type'] == 'matlab':
                if len(tar_info['files']) > 1:
                    print(f"Detected {len(tar_info['files'])} .mat files - treating as slice stack")
                    volume, mask = load_matlab_slices_to_volume(tar_info['files'])
                    metadata['mat_slice_count'] = len(tar_info['files'])
                else:
                    volume, mask = load_matlab_volume(tar_info['primary_file'])
            elif tar_info['type'] == 'dicom':
                from app.services.dicom_io import collect_series, read_volume_from_series_dir
                series_map = collect_series(tar_info['primary_file'])
                if series_map:
                    largest_series = max(series_map.values(), key=len)
                    volume = read_volume_from_series_dir(largest_series)
                    metadata['dicom_series_count'] = len(series_map)
                    metadata['dicom_files'] = len(largest_series)
        
        elif file_type == 'nifti':
            volume, mask = load_nifti_volume(file_path)
        
        elif file_type == 'matlab':
            volume, mask = load_matlab_volume(file_path)
        
        elif file_type == 'dicom':
            # Single DICOM file - try to find series in parent directory
            from app.services.dicom_io import collect_series, read_volume_from_series_dir
            series_map = collect_series(file_path.parent)
            if series_map:
                largest_series = max(series_map.values(), key=len)
                volume = read_volume_from_series_dir(largest_series)
                metadata['dicom_series_count'] = len(series_map)
                metadata['dicom_files'] = len(largest_series)
        
        else:
            raise FileFormatError(f"Unsupported file type: {file_type}")
        
        if volume is None:
            raise FileFormatError("Failed to extract volume from file")
        
        # Validate volume
        print("\n=== Validating Volume ===")
        validation = validate_brain_volume(volume)
        
        metadata['validation'] = validation
        metadata['shape'] = validation['shape']
        metadata['spacing'] = validation['spacing']
        
        print(f"Type: {validation['type']}")
        print(f"Shape: {validation['shape']}")
        print(f"Coverage: {validation['coverage']:.1f}%")
        
        if validation['warnings']:
            print("Warnings:")
            for w in validation['warnings']:
                print(f"  ⚠️  {w}")
        
        if not validation['is_valid']:
            error_msg = f"Volume validation failed: {validation['type']}"
            if 'mask-only' in validation['type']:
                error_msg += "\n❌ This appears to be a segmentation mask, not anatomical MRI data."
                error_msg += "\n   Please upload the original MRI volume (T1/T2/FLAIR images)."
            elif 'partial' in validation['type']:
                error_msg += "\n❌ This appears to be a partial scan or ROI crop."
                error_msg += "\n   Please upload a complete full-brain MRI volume."
            
            raise FileFormatError(error_msg)
        
        print("✅ Valid full-brain volume\n")
        
        return volume, mask, metadata
    
    except FileFormatError:
        raise
    except Exception as e:
        raise FileFormatError(f"Failed to load file: {str(e)}")
