from pathlib import Path
from app.services.dicom_io import collect_series
from app.utils.fs import dicom_dir
import pydicom

study_id = '1840d216-c974-41e3-8605-39b7db26284e'
dcm = Path(dicom_dir(study_id))
series = collect_series(dcm)

print(f"=== DICOM Analysis for {study_id} ===\n")
print(f"Total series found: {len(series)}\n")

for i, (sid, files) in enumerate(list(series.items())[:5]):
    print(f"Series {i+1} (ID: {sid}):")
    print(f"  Files: {len(files)}")
    
    # Read first file to get metadata
    if files:
        ds = pydicom.dcmread(files[0], stop_before_pixels=True)
        print(f"  Description: {getattr(ds, 'SeriesDescription', 'N/A')}")
        print(f"  Modality: {getattr(ds, 'Modality', 'N/A')}")
        if hasattr(ds, 'SliceThickness'):
            print(f"  Slice Thickness: {ds.SliceThickness}mm")
        if hasattr(ds, 'PixelSpacing'):
            print(f"  Pixel Spacing: {ds.PixelSpacing}")
    print()

# Check largest series
largest_sid, largest_files = max(series.items(), key=lambda x: len(x[1]))
print(f"\n=== Largest Series (will be used for reconstruction) ===")
print(f"Series ID: {largest_sid}")
print(f"Number of files: {len(largest_files)}")
print(f"Files: {[Path(f).name for f in largest_files[:5]]}...")
