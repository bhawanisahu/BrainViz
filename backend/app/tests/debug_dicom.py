"""
Debug utility to analyze DICOM series and regenerate brain meshes
Run this to diagnose series selection and test mesh generation
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from app.services.dicom_series_selector import analyze_dicom_directory, print_series_analysis_report
from app.services.reconstruct import ensure_mesh
from app.utils.fs import dicom_dir, derivatives_dir
import argparse


def analyze_study(study_id: str):
    """Analyze DICOM series in a study and print detailed report."""
    print(f"\n{'='*80}")
    print(f"ANALYZING STUDY: {study_id}")
    print(f"{'='*80}\n")
    
    dcm_path = Path(dicom_dir(study_id))
    
    if not dcm_path.exists():
        print(f"❌ DICOM directory not found: {dcm_path}")
        return
    
    # Analyze all series
    series_analysis = analyze_dicom_directory(dcm_path)
    
    if not series_analysis:
        print(f"❌ No DICOM files found in: {dcm_path}")
        return
    
    # Print detailed report
    print_series_analysis_report(series_analysis)
    
    # Show which series would be auto-selected
    from app.services.dicom_series_selector import select_best_anatomical_series, validate_anatomical_series
    
    selected = select_best_anatomical_series(series_analysis)
    
    if selected:
        series_uid, series_info = selected
        print(f"\n{'='*80}")
        print(f"AUTO-SELECTED SERIES")
        print(f"{'='*80}")
        print(f"UID: {series_uid}")
        print(f"Description: {series_info['description']}")
        print(f"Modality: {series_info['modality']}")
        print(f"Slices: {series_info['num_slices']}")
        print(f"Series Number: {series_info['series_number']}")
        
        is_valid, messages = validate_anatomical_series(series_info)
        
        if messages:
            print(f"\nValidation Messages:")
            for msg in messages:
                print(f"  {msg}")
        
        if is_valid:
            print(f"\n✅ Series is valid for anatomical visualization")
        else:
            print(f"\n❌ Series failed validation - may not produce good 3D brain")
        
        print(f"{'='*80}\n")
    else:
        print(f"\n❌ No suitable anatomical series found!")
        print(f"   Upload contains only masks, non-images, or incomplete data.\n")


def regenerate_brain_mesh(study_id: str, force: bool = False):
    """Regenerate brain mesh for a study using new pipeline."""
    print(f"\n{'='*80}")
    print(f"REGENERATING BRAIN MESH: {study_id}")
    print(f"{'='*80}\n")
    
    deriv_path = Path(derivatives_dir(study_id))
    brain_mesh = deriv_path / "brain.obj"
    
    if brain_mesh.exists() and not force:
        print(f"⚠️  Brain mesh already exists: {brain_mesh}")
        print(f"   Use --force to regenerate\n")
        return
    
    if brain_mesh.exists():
        print(f"🗑️  Removing old brain mesh: {brain_mesh}")
        brain_mesh.unlink()
    
    try:
        print(f"🔧 Generating new brain mesh with enhanced pipeline...\n")
        mesh_path = ensure_mesh(study_id, label="brain")
        print(f"\n✅ Brain mesh generated: {mesh_path}")
        
        # Show file size
        size_mb = Path(mesh_path).stat().st_size / (1024 * 1024)
        print(f"   Size: {size_mb:.1f} MB\n")
        
    except Exception as e:
        print(f"\n❌ Failed to generate brain mesh: {e}\n")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Debug DICOM series and regenerate brain meshes")
    parser.add_argument("study_id", help="Study ID to analyze")
    parser.add_argument("--regenerate", action="store_true", help="Regenerate brain mesh")
    parser.add_argument("--force", action="store_true", help="Force regeneration even if mesh exists")
    
    args = parser.parse_args()
    
    # Analyze series
    analyze_study(args.study_id)
    
    # Optionally regenerate mesh
    if args.regenerate:
        regenerate_brain_mesh(args.study_id, force=args.force)
    else:
        print(f"\n💡 TIP: Add --regenerate to generate brain mesh with new pipeline")
        print(f"   Example: python -m app.tests.debug_dicom {args.study_id} --regenerate\n")
