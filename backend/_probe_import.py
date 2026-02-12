import importlib, traceback
try:
    m = importlib.import_module('app.services.dicom_io')
    print('Loaded module:', m)
    print('Has read_volume_from_series_dir:', hasattr(m, 'read_volume_from_series_dir'))
    print('Dir subset:', [n for n in dir(m) if n.startswith('read_') or n.startswith('collect')])
    try:
        import pathlib
        p = pathlib.Path(m.__file__)
        print('Module file path:', p)
        print('--- File head ---')
        print('\n'.join(p.read_text(encoding='utf-8', errors='ignore').splitlines()[:80]))
        print('--- File tail ---')
        print('\n'.join(p.read_text(encoding='utf-8', errors='ignore').splitlines()[-80:]))
    except Exception as ee:
        print('Direct file read failed:', ee)
    try:
        import inspect
        import app.services.dicom_io as d
        src = inspect.getsource(d)
        print('--- Module source snippet start ---')
        print('\n'.join(src.splitlines()[:50]))
        print('...')
        print('\n'.join(src.splitlines()[-50:]))
        print('--- Module source snippet end ---')
    except Exception as ee:
        print('Could not read source via inspect:', ee)
except Exception as e:
    print('Import failed with:', type(e).__name__, str(e))
    traceback.print_exc()
