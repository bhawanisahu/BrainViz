"""
DICOM Quality Assurance & Debugging Tool

This script helps diagnose why DICOM uploads may not produce realistic 3D brain meshes.
Run this on any study to get detailed analysis of DICOM data quality and processing pipeline.

Usage:
    python -m app.tests.dicom_qa <STUDY_ID>
    python -m app.tests.dicom_qa <STUDY_ID> --regenerate  # Force regenerate brain mesh
"""

import sys
import argparse
from pathlib import Path
import SimpleITK as sitk
import numpy as np
from typing import Dict, List

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from app.utils.fs import dicom_dir, derivatives_dir
from app.services.dicom_series_selector import (
    analyze_dicom_directory,
    select_best_anatomical_series,
    validate_anatomical_series,
    sort_series_by_position
)
from app.services.validation import validate_brain_volume


def print_header(title: str):
    """Print formatted section header"""
    print("\n" + "="*80)
    print(f"  {title}")
    print("="*80)


def analyze_dicom_quality(study_id: str) -> Dict:
    """
    Comprehensive DICOM quality analysis for brain imaging.
    
    Checks:
    1. Series detection and classification
    2. Selected series validation (T1/T2 vs FLAIR/mask)
    3. Slice sorting and continuity
    4. Volume coverage and resolution
    5. Intensity distribution (anatomical vs mask)
    6. Skull stripping results
    7. Mesh quality metrics
    """
    print_header("DICOM QUALITY ASSURANCE REPORT")
    print(f"Study ID: {study_id}\n")
    
    results = {
        'study_id': study_id,
        'series_analysis': None,
        'selected_series': None,
        'volume_quality': None,
        'mesh_quality': None,
        'issues': [],
        'recommendations': []
    }
    
    # Step 1: Analyze all DICOM series
    print_header("STEP 1: DICOM SERIES ANALYSIS")
    
    dcm_path = Path(dicom_dir(study_id))
    if not dcm_path.exists():
        results['issues'].append("❌ CRITICAL: DICOM directory not found")
        return results
    
    series_analysis = analyze_dicom_directory(dcm_path)
    results['series_analysis'] = series_analysis
    
    if not series_analysis:
        results['issues'].append("❌ CRITICAL: No DICOM files found in directory")
        results['recommendations'].append("→ Check if ZIP extraction succeeded")
        results['recommendations'].append("→ Verify uploaded files are valid DICOM (.dcm)")
        return results
    
    print(f"✅ Found {len(series_analysis)} DICOM series\n")
    
    # Classify series types
    anatomical_series = [uid for uid, info in series_analysis.items() if info['is_anatomical']]
    mask_series = [uid for uid, info in series_analysis.items() if info['is_likely_mask']]
    other_series = [uid for uid, info in series_analysis.items() 
                    if not info['is_anatomical'] and not info['is_likely_mask']]
    
    print(f"Series Classification:")
    print(f"  ✅ Anatomical (T1/T2/CT): {len(anatomical_series)}")
    print(f"  ⚠️  Masks/Segmentation: {len(mask_series)}")
    print(f"  ❓ Other/Unknown: {len(other_series)}")
    
    # List all series with details
    print(f"\nDetailed Series List:")
    for i, (uid, info) in enumerate(series_analysis.items(), 1):
        status = "✅" if info['is_anatomical'] else "⚠️" if info['is_likely_mask'] else "❓"
        print(f"\n{status} Series {i}: {info['description']}")
        print(f"    Modality: {info['modality']}")
        print(f"    Slices: {info['num_slices']}")
        print(f"    SOPClass: {info['sop_class_name']}")
        print(f"    Series#: {info['series_number']}")
    
    # Step 2: Validate selected series
    print_header("STEP 2: SERIES SELECTION VALIDATION")
    
    selected = select_best_anatomical_series(series_analysis)
    
    if not selected:
        results['issues'].append("❌ CRITICAL: No anatomical series could be selected")
        
        if mask_series and not anatomical_series:
            results['issues'].append("→ Only masks/segmentation found - NO anatomical MRI")
            results['recommendations'].append("⚠️  UPLOAD ISSUE: You uploaded segmentation masks, not the anatomical brain scan")
            results['recommendations'].append("→ Upload the T1/T2 MRI sequence (.dcm files or ZIP)")
        elif other_series:
            results['issues'].append("→ Found series but none are standard MR/CT Image Storage")
            results['recommendations'].append("→ Check DICOM modality - ensure it's MR or CT")
        else:
            results['issues'].append("→ Series found but all have <20 slices")
            results['recommendations'].append("→ INCOMPLETE DATA: Upload requires full brain coverage (100+ slices typical)")
        
        return results
    
    series_uid, series_info = selected
    results['selected_series'] = series_info
    
    print(f"✅ AUTO-SELECTED SERIES:")
    print(f"    Description: {series_info['description']}")
    print(f"    Modality: {series_info['modality']}")
    print(f"    Slices: {series_info['num_slices']}")
    print(f"    Series Number: {series_info['series_number']}")
    print(f"    UID: {series_uid[:60]}...")
    
    # Validate the selected series
    is_valid, messages = validate_anatomical_series(series_info)
    
    if messages:
        print(f"\n📋 Validation Messages:")
        for msg in messages:
            print(f"    {msg}")
            if "❌" in msg:
                results['issues'].append(msg)
            elif "⚠️" in msg:
                results['recommendations'].append(msg)
    
    if not is_valid:
        results['issues'].append("❌ Selected series failed validation checks")
        return results
    
    # Step 3: Check slice sorting and continuity
    print_header("STEP 3: SLICE ORDERING & CONTINUITY")
    
    print(f"Analyzing slice positions...")
    sorted_files = sort_series_by_position(series_info['files'])
    
    # Check for position data
    import pydicom
    has_position = False
    positions = []
    
    for i, dcm_file in enumerate(sorted_files[:min(10, len(sorted_files))]):
        try:
            ds = pydicom.dcmread(str(dcm_file), stop_before_pixels=True)
            if hasattr(ds, 'ImagePositionPatient'):
                has_position = True
                positions.append(float(ds.ImagePositionPatient[2]))
        except:
            pass
    
    if has_position:
        print(f"✅ ImagePositionPatient found - slices sorted by anatomical position")
        
        if len(positions) > 1:
            # Check for uniform spacing
            diffs = [abs(positions[i+1] - positions[i]) for i in range(len(positions)-1)]
            avg_spacing = np.mean(diffs)
            max_gap = np.max(diffs)
            
            print(f"    Average slice spacing: {avg_spacing:.2f}mm")
            print(f"    Maximum gap: {max_gap:.2f}mm")
            
            if max_gap > avg_spacing * 2:
                results['issues'].append(f"⚠️  WARNING: Large gap detected ({max_gap:.2f}mm) - possible missing slices")
                results['recommendations'].append("→ Check for incomplete upload or corrupted DICOM files")
    else:
        results['issues'].append("⚠️  WARNING: No ImagePositionPatient - sorting by InstanceNumber")
        results['recommendations'].append("→ Slice order may not be anatomically correct")
    
    # Step 4: Analyze processed volume
    print_header("STEP 4: VOLUME QUALITY ANALYSIS")
    
    deriv_path = Path(derivatives_dir(study_id))
    volume_path = deriv_path / "volume.nii.gz"
    
    if not volume_path.exists():
        results['issues'].append("⚠️  Volume not yet generated - run preprocessing first")
        return results
    
    volume = sitk.ReadImage(str(volume_path))
    vol_array = sitk.GetArrayFromImage(volume)
    
    print(f"Volume Properties:")
    print(f"    Shape: {vol_array.shape}")
    print(f"    Spacing: {volume.GetSpacing()} mm")
    print(f"    Data type: {vol_array.dtype}")
    print(f"    Value range: [{vol_array.min():.2f}, {vol_array.max():.2f}]")
    
    # Validate brain volume
    validation = validate_brain_volume(volume)
    results['volume_quality'] = validation
    
    print(f"\nBrain Volume Validation:")
    print(f"    Type: {validation['type']}")
    print(f"    Coverage: {validation['coverage']:.1f}%")
    print(f"    Valid: {'✅ YES' if validation['is_valid'] else '❌ NO'}")
    
    if validation['warnings']:
        print(f"\n⚠️  Warnings:")
        for w in validation['warnings']:
            print(f"    {w}")
            results['issues'].append(w)
    
    # Check for binary mask vs continuous intensity
    unique_values = len(np.unique(vol_array))
    is_likely_mask = unique_values < 20
    
    print(f"\nIntensity Analysis:")
    print(f"    Unique values: {unique_values}")
    print(f"    Type: {'❌ BINARY MASK' if is_likely_mask else '✅ Continuous intensity'}")
    
    if is_likely_mask:
        results['issues'].append("❌ CRITICAL: Volume appears to be a binary mask, not anatomical MRI!")
        results['recommendations'].append("→ The wrong series was selected - looks like segmentation instead of MRI")
        results['recommendations'].append("→ Check series description - should be T1/T2/MPRAGE, not 'mask' or 'seg'")
    
    # Step 5: Check mesh quality
    print_header("STEP 5: MESH QUALITY ANALYSIS")
    
    brain_mesh_path = deriv_path / "brain.obj"
    
    if not brain_mesh_path.exists():
        results['issues'].append("⚠️  Brain mesh not yet generated")
        return results
    
    # Analyze mesh file
    with open(brain_mesh_path, 'r') as f:
        lines = f.readlines()
    
    vertices = [l for l in lines if l.startswith('v ')]
    faces = [l for l in lines if l.startswith('f ')]
    
    vertex_count = len(vertices)
    face_count = len(faces)
    file_size_mb = brain_mesh_path.stat().st_size / (1024 * 1024)
    
    print(f"Brain Mesh Properties:")
    print(f"    Vertices: {vertex_count:,}")
    print(f"    Faces: {face_count:,}")
    print(f"    File size: {file_size_mb:.2f} MB")
    
    # Quality metrics
    mesh_quality = "unknown"
    
    if vertex_count < 10000:
        mesh_quality = "❌ LOW (too few vertices)"
        results['issues'].append(f"Mesh has only {vertex_count:,} vertices - may appear blocky")
        results['recommendations'].append("→ Check skull stripping parameters")
        results['recommendations'].append("→ Verify input volume has good brain segmentation")
    elif vertex_count < 50000:
        mesh_quality = "⚠️  MODERATE (acceptable but could be smoother)"
    elif vertex_count < 150000:
        mesh_quality = "✅ GOOD (smooth anatomical detail)"
    else:
        mesh_quality = "✅ EXCELLENT (high resolution)"
    
    print(f"    Quality: {mesh_quality}")
    
    results['mesh_quality'] = {
        'vertices': vertex_count,
        'faces': face_count,
        'size_mb': file_size_mb,
        'quality': mesh_quality
    }
    
    # Step 6: Final recommendations
    print_header("SUMMARY & RECOMMENDATIONS")
    
    if not results['issues']:
        print("✅ NO CRITICAL ISSUES FOUND")
        print("\nYour DICOM data appears to be:")
        print("  ✅ Proper anatomical MRI series (T1/T2)")
        print("  ✅ Complete whole-brain coverage")
        print("  ✅ Correctly sorted slices")
        print("  ✅ Good mesh quality")
        print("\nIf 3D rendering still looks wrong:")
        print("  → Check frontend viewer settings (opacity, wireframe)")
        print("  → Verify browser has loaded latest mesh file")
        print("  → Try camera presets (Front/Top/Side) to see different angles")
    else:
        print(f"⚠️  FOUND {len(results['issues'])} ISSUES:\n")
        for issue in results['issues']:
            print(f"  {issue}")
        
        if results['recommendations']:
            print(f"\n💡 RECOMMENDED ACTIONS:\n")
            for rec in results['recommendations']:
                print(f"  {rec}")
    
    print("\n" + "="*80 + "\n")
    
    return results


def compare_with_reference():
    """
    Guide for comparing your mesh with reference brain atlases.
    """
    print_header("REFERENCE COMPARISON GUIDE")
    
    print("""
To validate your brain mesh is anatomically correct, compare with reference atlases:

1. **Download Reference Brain Mesh (OBJ format)**:
   
   FreeSurfer Sample:
   → https://surfer.nmr.mgh.harvard.edu/
   → Download: fsaverage brain surface (pial.obj)
   
   MNI152 Template:
   → http://www.bic.mni.mcgill.ca/ServicesAtlases/ICBM152NLin2009
   → Download: Brain mesh derived from template
   
   BrainFacts.org Examples:
   → https://www.brainfacts.org/3d-brain
   → Reference for expected visual quality

2. **Visual Comparison Checklist**:
   
   Your mesh should show:
   ✅ Both hemispheres (left & right)
   ✅ Visible gyri (ridges) and sulci (grooves)
   ✅ Smooth cortical surface (not blocky)
   ✅ Cerebellum at back-bottom
   ✅ Complete coverage (no missing chunks)
   ✅ Realistic brain shape (not cube/sphere/disc)
   
   Red flags:
   ❌ Only half a brain (one hemisphere missing)
   ❌ Flat/disc-like shape (2D slices not stacked)
   ❌ Rectangular/cubic (wrong segmentation)
   ❌ Tiny fragment (ROI crop instead of whole brain)
   ❌ Smooth sphere (over-smoothed, lost all detail)

3. **Load Both in Your Viewer**:
   
   Option A: Side-by-side comparison
   - Load your study in left viewer
   - Load reference OBJ in right viewer (if supported)
   
   Option B: Overlay comparison
   - Load reference brain.obj into study folder
   - Render both with transparency
   - Check anatomical alignment

4. **Vertex Count Comparison**:
   
   Reference ranges (1mm resolution):
   - Low quality: 10K-30K vertices (fast, blocky)
   - Good quality: 50K-100K vertices (smooth, detailed)
   - High quality: 100K-300K vertices (very smooth)
   
   Your mesh: Check with QA tool above
   If <10K: Problem with skull stripping or segmentation
   If >500K: Over-tessellated, can decimate mesh

5. **Test with Public Brain Dataset**:
   
   Download known-good DICOM:
   → The Cancer Imaging Archive (TCIA)
   → Brain Tumor Segmentation (BraTS)
   → Alzheimer's Disease Neuroimaging Initiative (ADNI)
   
   Process through your pipeline:
   - Should produce realistic brain mesh
   - If reference data fails → pipeline bug
   - If only your data fails → upload issue
""")


def main():
    parser = argparse.ArgumentParser(
        description="DICOM Quality Assurance & Debugging Tool",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("study_id", help="Study ID to analyze")
    parser.add_argument("--regenerate", action="store_true", 
                       help="Force regenerate brain mesh after analysis")
    parser.add_argument("--reference-guide", action="store_true",
                       help="Show guide for comparing with reference brain meshes")
    
    args = parser.parse_args()
    
    if args.reference_guide:
        compare_with_reference()
        return
    
    # Run QA analysis
    results = analyze_dicom_quality(args.study_id)
    
    # Check if analysis succeeded
    if results is None:
        print("\n❌ QA analysis failed. Cannot proceed with regeneration.")
        return
    
    # Regenerate mesh if requested
    if args.regenerate and results.get('volume_quality', {}).get('is_valid'):
        print_header("REGENERATING BRAIN MESH")
        
        try:
            from app.services.reconstruct import ensure_mesh
            deriv_path = Path(derivatives_dir(args.study_id))
            
            # Delete old mesh
            brain_mesh = deriv_path / "brain.obj"
            if brain_mesh.exists():
                brain_mesh.unlink()
                print("Deleted old brain.obj")
            
            # Generate new mesh
            print("\nGenerating new mesh with current pipeline...")
            mesh_path = ensure_mesh(args.study_id, label="brain")
            print(f"✅ New mesh generated: {mesh_path}")
            
        except Exception as e:
            print(f"❌ Mesh generation failed: {e}")
            import traceback
            print(traceback.format_exc())


if __name__ == "__main__":
    main()
