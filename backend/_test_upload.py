import requests
import io

# Create a minimal fake DICOM file for testing
fake_dicom = b'DICM' + b'\x00' * 128  # Simplified; real DICOM is more complex

# Test upload endpoint
url = 'http://127.0.0.1:8000/upload'
files = {'files': ('test.dcm', io.BytesIO(fake_dicom), 'application/dicom')}

try:
    response = requests.post(url, files=files)
    print(f"Status: {response.status_code}")
    print(f"Response: {response.text}")
except Exception as e:
    print(f"Error: {e}")
