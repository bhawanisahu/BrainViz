import sys
import os

# Test upload with actual DICOM file
test_file = r"C:\Users\USER\Downloads\gowri-project\storage\studies\3c8c7bc2-62d5-45fc-8e63-c58045d5fdff\dicom\040173D\19000101\AX_T1_FL3D\1.2.840.113654.2.70.1.10093129956928424863372886113\1-001.dcm"

if not os.path.exists(test_file):
    print(f"File not found: {test_file}")
    sys.exit(1)

# Simulate multipart upload
import http.client
import mimetypes
from io import BytesIO

def encode_multipart_formdata(files):
    boundary = '----WebKitFormBoundary7MA4YWxkTrZu0gW'
    body = BytesIO()
    
    for field_name, file_info in files.items():
        filename, file_content = file_info
        body.write(f'--{boundary}\r\n'.encode())
        body.write(f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode())
        body.write(b'Content-Type: application/dicom\r\n\r\n')
        body.write(file_content)
        body.write(b'\r\n')
    
    body.write(f'--{boundary}--\r\n'.encode())
    content_type = f'multipart/form-data; boundary={boundary}'
    
    return content_type, body.getvalue()

try:
    with open(test_file, 'rb') as f:
        file_content = f.read()
    
    files = {
        'files': ('test.dcm', file_content)
    }
    
    content_type, body = encode_multipart_formdata(files)
    
    conn = http.client.HTTPConnection('127.0.0.1', 8000, timeout=30)
    headers = {'Content-Type': content_type}
    
    print("Sending upload request...")
    conn.request('POST', '/upload', body, headers)
    
    response = conn.getresponse()
    resp_body = response.read().decode()
    
    print(f"Status: {response.status}")
    print(f"Response: {resp_body}")
    
    conn.close()
    
except FileNotFoundError:
    print(f"Test file not found: {test_file}")
except Exception as e:
    print(f"Error: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()
