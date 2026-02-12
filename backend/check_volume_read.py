from pathlib import Path
import SimpleITK as sitk
from app.services.dicom_io import collect_series
from app.utils.fs import dicom_dir

study_id = '1840d216-c974-41e3-8605-39b7db26284e'
dcm = Path(dicom_dir(study_id))
series = collect_series(dcm)

# Get largest series
largest_sid, largest_files = max(series.items(), key=lambda x: len(x[1]))

print(f"=== Reading Volume from {len(largest_files)} DICOM files ===\n")
print(f"Series ID: {largest_sid}")
print(f"File count: {len(largest_files)}")

# Read with SimpleITK
reader = sitk.ImageSeriesReader()
reader.SetFileNames(largest_files)

print("\nReading volume...")
vol = reader.Execute()

print(f"\n=== Volume Info ===")
print(f"Size (X,Y,Z): {vol.GetSize()}")
print(f"Spacing (X,Y,Z): {vol.GetSpacing()}")
print(f"Origin: {vol.GetOrigin()}")
print(f"Direction: {vol.GetDirection()}")

import numpy as np
arr = sitk.GetArrayFromImage(vol)
print(f"\nArray shape (Z,Y,X): {arr.shape}")
print(f"Value range: [{arr.min():.2f}, {arr.max():.2f}]")
print(f"Mean: {arr.mean():.2f}")
print(f"Non-zero voxels: {np.count_nonzero(arr):,}")

# Check if this matches what preprocessing gives us
print("\n=== Comparing to preprocessed volume ===")
preprocessed = sitk.ReadImage(f'E:/gowri-storage/studies/{study_id}/derivatives/volume.nii.gz')
print(f"Preprocessed size: {preprocessed.GetSize()}")
print(f"Preprocessed spacing: {preprocessed.GetSpacing()}")

prep_arr = sitk.GetArrayFromImage(preprocessed)
print(f"Preprocessed shape: {prep_arr.shape}")
