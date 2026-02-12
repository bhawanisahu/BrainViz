"""
DICOM Series Diagnostic Script

Usage:
    python scripts/diagnose_dicom.py <path_to_dicom_folder>

Validates DICOM series for slice analysis suitability.
"""

import sys
import os
from pathlib import Path
from collections import Counter

def diagnose_dicom_folder(dicom_folder: str):
    """
    Scan DICOM folder and report on series suitability for slice analysis.
    
    Args:
        dicom_folder: Path to folder containing DICOM files
    """
    try:
        import pydicom
    except ImportError:
        print("ERROR: pydicom not installed. Run: pip install pydicom")
        return
    
    folder = Path(dicom_folder)
    if not folder.exists():
        print(f"ERROR: Folder not found: {dicom_folder}")
        return
    
    print(f"📁 Scanning: {dicom_folder}\n")
    
    # Collect all DICOM files
    dcm_list = []
    file_count = 0
    
    for root, _, files in os.walk(folder):
        for f in files:
            file_path = os.path.join(root, f)
            try:
                dcm = pydicom.dcmread(file_path, stop_before_pixels=True, force=True)
                if hasattr(dcm, 'SeriesInstanceUID') and hasattr(dcm, 'InstanceNumber'):
                    dcm_list.append({
                        'series_uid': dcm.SeriesInstanceUID,
                        'series_desc': getattr(dcm, 'SeriesDescription', 'Unknown'),
                        'series_num': getattr(dcm, 'SeriesNumber', 0),
                        'instance_num': dcm.InstanceNumber,
                        'modality': getattr(dcm, 'Modality', 'Unknown'),
                        'image_type': list(getattr(dcm, 'ImageType', [])),
                        'rows': getattr(dcm, 'Rows', 0),
                        'cols': getattr(dcm, 'Columns', 0),
                    })
                    file_count += 1
            except Exception as e:
                # Silently skip non-DICOM files
                continue
    
    if not dcm_list:
        print("❌ No valid DICOM files found in folder")
        return
    
    print(f"✅ Found {file_count} valid DICOM files\n")
    
    # Group by series
    series_groups = {}
    for dcm_info in dcm_list:
        uid = dcm_info['series_uid']
        if uid not in series_groups:
            series_groups[uid] = []
        series_groups[uid].append(dcm_info)
    
    print(f"📊 Found {len(series_groups)} series:\n")
    
    # Analyze each series
    for i, (uid, slices) in enumerate(series_groups.items(), 1):
        first = slices[0]
        
        # Count slices per series
        slice_count = len(slices)
        
        # Check if anatomical
        is_derived = 'DERIVED' in first['image_type']
        is_original = 'ORIGINAL' in first['image_type']
        
        # Sort by instance number
        sorted_slices = sorted(slices, key=lambda x: x['instance_num'])
        instance_nums = [s['instance_num'] for s in sorted_slices]
        
        # Check for gaps
        gaps = []
        for j in range(len(instance_nums) - 1):
            gap = instance_nums[j + 1] - instance_nums[j]
            if gap > 1:
                gaps.append(f"  Gap after #{instance_nums[j]}: {gap - 1} missing")
        
        # Determine suitability
        suitable = True
        warnings = []
        
        if slice_count < 20:
            suitable = False
            warnings.append(f"❌ Too few slices ({slice_count} < 20 minimum)")
        elif slice_count < 30:
            warnings.append(f"⚠️  Limited slices ({slice_count} < 30 recommended)")
        else:
            warnings.append(f"✅ Good slice count ({slice_count} slices)")
        
        if is_derived:
            suitable = False
            warnings.append("❌ Derived series (not original anatomical)")
        elif is_original:
            warnings.append("✅ Original anatomical series")
        
        if gaps:
            warnings.append(f"⚠️  {len(gaps)} gaps in instance numbers")
        else:
            warnings.append("✅ Contiguous instance numbers")
        
        # Print series info
        status = "✅ SUITABLE" if suitable else "❌ NOT SUITABLE"
        print(f"Series {i}/{len(series_groups)}: {status}")
        print(f"  UID: {uid[:24]}...")
        print(f"  Description: {first['series_desc']}")
        print(f"  Series #: {first['series_num']}")
        print(f"  Modality: {first['modality']}")
        print(f"  Dimensions: {first['rows']}×{first['cols']}")
        print(f"  Image Type: {', '.join(first['image_type'])}")
        print(f"  Slice Count: {slice_count}")
        
        for warning in warnings:
            print(f"  {warning}")
        
        if gaps[:3]:  # Show first 3 gaps
            print(f"  Instance Number Gaps:")
            for gap in gaps[:3]:
                print(f"    {gap}")
            if len(gaps) > 3:
                print(f"    ... and {len(gaps) - 3} more gaps")
        
        print()
    
    # Summary recommendation
    suitable_series = [
        (uid, slices) for uid, slices in series_groups.items()
        if len(slices) >= 20 and 'ORIGINAL' in slices[0]['image_type'] and 'DERIVED' not in slices[0]['image_type']
    ]
    
    print("=" * 70)
    if suitable_series:
        # Sort by slice count
        suitable_series.sort(key=lambda x: len(x[1]), reverse=True)
        best_uid, best_slices = suitable_series[0]
        best_desc = best_slices[0]['series_desc']
        
        print(f"✅ RECOMMENDATION: Use series '{best_desc}'")
        print(f"   Series UID: {best_uid}")
        print(f"   Slice count: {len(best_slices)}")
        print(f"   This series is suitable for slice analysis.")
    else:
        print("❌ NO SUITABLE SERIES FOUND")
        print("   Slice analysis not possible with this DICOM upload.")
        print("   Please select or upload a series with:")
        print("   - At least 20 contiguous slices")
        print("   - Original anatomical MRI (not derived/processed)")
        print("   - Volumetric brain scan (T1, T2, FLAIR, etc.)")
    print("=" * 70)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/diagnose_dicom.py <path_to_dicom_folder>")
        print()
        print("Example:")
        print("  python scripts/diagnose_dicom.py E:\\gowri-storage\\studies\\abc123\\dicom")
        sys.exit(1)
    
    diagnose_dicom_folder(sys.argv[1])
