import os
import shutil
from typing import List, Set, Tuple, Dict, Optional
import pydicom
import SimpleITK as sitk
from pathlib import Path


def collect_series(dicom_dir: Path) -> Dict[str, List[str]]:
    """
    Collect DICOM series from a directory tree.
    Skips system/metadata folders like __MACOSX, .DS_Store, etc.
    """
    series_map = {}
    
    # Folders to skip (macOS/Windows metadata)
    skip_folders = {'__MACOSX', '.DS_Store', 'Thumbs.db', '.AppleDouble', '.git'}
    
    for root, dirs, files in os.walk(dicom_dir):
        # Skip metadata folders
        dirs[:] = [d for d in dirs if d not in skip_folders]
        
        # Skip if current folder is in skip list
        if any(skip_name in root for skip_name in skip_folders):
            continue
        
        for file in files:
            # Skip hidden files and known non-DICOM files
            if file.startswith('.') or file.startswith('._'):
                continue
            
            if file.lower().endswith(('.dcm', '.dicom')) or not '.' in file:
                file_path = os.path.join(root, file)
                try:
                    ds = pydicom.dcmread(file_path, stop_before_pixels=True, force=True)
                    series_uid = getattr(ds, 'SeriesInstanceUID', 'unknown')
                    
                    if series_uid not in series_map:
                        series_map[series_uid] = []
                    series_map[series_uid].append(file_path)
                except Exception:
                    # Skip files that can't be read as DICOM
                    continue
    
    try:
        reader = sitk.ImageSeriesReader()
        series_ids = reader.GetGDCMSeriesIDs(str(dicom_dir))
        
        for series_id in series_ids:
            if series_id not in series_map:
                file_names = reader.GetGDCMSeriesFileNames(str(dicom_dir), series_id)
                if file_names:
                    series_map[series_id] = list(file_names)
    except Exception:
        pass
    
    return series_map


def read_volume_from_series_dir(series_files: List[str]) -> sitk.Image:
    """Read a 3D volume from a list of DICOM files."""
    reader = sitk.ImageSeriesReader()
    reader.SetFileNames(series_files)
    reader.MetaDataDictionaryArrayUpdateOn()
    reader.LoadPrivateTagsOn()
    
    image = reader.Execute()
    return image


def anonymize_dir(dicom_dir: Path) -> None:
    """Basic anonymization of DICOM files."""
    for root, dirs, files in os.walk(dicom_dir):
        for file in files:
            if file.lower().endswith(('.dcm', '.dicom')):
                file_path = os.path.join(root, file)
                try:
                    ds = pydicom.dcmread(file_path)
                    
                    if hasattr(ds, 'PatientName'):
                        ds.PatientName = 'ANONYMIZED'
                    if hasattr(ds, 'PatientID'):
                        ds.PatientID = 'ANON'
                    if hasattr(ds, 'PatientBirthDate'):
                        del ds.PatientBirthDate
                    
                    ds.save_as(file_path)
                except Exception:
                    continue
