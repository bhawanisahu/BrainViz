"""
Test the new multi-format file upload system.
Demonstrates loading DICOM, NIfTI, and .mat files with validation.
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from app.services.file_handlers import load_volume_from_file, detect_file_type, FileFormatError

def test_file(file_path):
    """Test loading a medical imaging file."""
    path = Path(file_path)
    
    if not path.exists():
        print(f"❌ File not found: {path}")
        return False
    
    print(f"\n{'='*60}")
    print(f"Testing: {path.name}")
    print('='*60)
    
    # Detect type
    file_type = detect_file_type(path)
    print(f"Detected type: {file_type.upper()}")
    
    # Try to load
    try:
        volume, mask, metadata = load_volume_from_file(path)
        
        print(f"\n✅ Successfully loaded!")
        print(f"   Volume shape: {metadata['shape']}")
        print(f"   Spacing: {metadata['spacing']}")
        print(f"   Validation: {metadata['validation']['type']}")
        print(f"   Mask: {'Yes' if mask else 'No'}")
        
        return True
        
    except FileFormatError as e:
        print(f"\n❌ Validation failed:")
        print(f"   {str(e)}")
        return False
    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    print("\n" + "="*60)
    print("MULTI-FORMAT MEDICAL IMAGING FILE LOADER TEST")
    print("="*60)
    
    # Test with existing study data
    test_path = Path("E:/gowri-storage/studies/1840d216-c974-41e3-8605-39b7db26284e/derivatives/volume.nii.gz")
    
    if test_path.exists():
        test_file(test_path)
    else:
        print(f"\n⚠️  Test file not found: {test_path}")
        print("Please provide a file path to test:")
        print("\nUsage: python test_multi_format.py <path_to_file>")
        
        if len(sys.argv) > 1:
            test_file(sys.argv[1])
    
    print("\n" + "="*60)
    print("Test complete!")
    print("="*60 + "\n")
