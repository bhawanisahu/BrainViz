import traceback
import sys
import warnings
warnings.simplefilter('always')

# Patch to catch all exceptions
original_excepthook = sys.excepthook
def custom_excepthook(exc_type, exc_value, exc_traceback):
    print(f"\n!!! EXCEPTION DURING IMPORT: {exc_type.__name__}: {exc_value}")
    traceback.print_exception(exc_type, exc_value, exc_traceback)
    original_excepthook(exc_type, exc_value, exc_traceback)

sys.excepthook = custom_excepthook

print("=" * 60)
print("Starting import of app.main...")
print("=" * 60)

try:
    # Import each dependency first
    print("\n1. Importing FastAPI...")
    from fastapi import FastAPI
    print("   ✓ FastAPI imported")
    
    print("\n2. Importing app.core.config...")
    from app.core import config
    print(f"   ✓ config imported, STORAGE_ROOT = {config.settings.STORAGE_ROOT}")
    
    print("\n3. Importing app.utils.fs...")
    from app.utils import fs
    print("   ✓ fs imported")
    
    print("\n4. Importing app.services...")
    from app.services import dicom_io, preprocess, segment, reconstruct, overlay
    print("   ✓ services imported")
    
    print("\n5. Now importing app.main...")
    import app.main
    
    print("\n" + "=" * 60)
    print("Import completed!")
    print("=" * 60)
    print(f"\nModule __name__: {app.main.__name__}")
    print(f"Module __file__: {app.main.__file__}")
    print(f"\nAll attributes in app.main:")
    for attr in sorted(dir(app.main)):
        if not attr.startswith('_'):
            obj = getattr(app.main, attr)
            print(f"  - {attr}: {type(obj).__name__}")
    
    print(f"\nHas 'app' attribute: {hasattr(app.main, 'app')}")
    if not hasattr(app.main, 'app'):
        print("\n!!! ERROR: The 'app' object was not created !!!")
        print("This suggests FastAPI() constructor failed silently")
        sys.exit(1)
    else:
        print(f"✓ app exists and is: {type(app.main.app)}")

except Exception as e:
    print(f"\n!!! ERROR during import: {e}")
    traceback.print_exc()
    sys.exit(1)
