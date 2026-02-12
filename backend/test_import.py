import traceback
import sys

try:
    print("Attempting to import app.main...")
    import app.main
    print("Import successful!")
    print("Module attributes:", dir(app.main))
    print("Has 'app' attribute:", hasattr(app.main, 'app'))
    if hasattr(app.main, 'app'):
        print("app type:", type(app.main.app))
    else:
        print("ERROR: 'app' attribute not found in module!")
except Exception as e:
    print(f"Error importing: {e}")
    traceback.print_exc()
    sys.exit(1)
