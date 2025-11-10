import requests
import hashlib

filename = 'fires.mp4'
savename = 'fires1.mp4'

# 1. Upload
with open(filename, 'rb') as f:
    resp = requests.post(
        'http://localhost:8000/upload',
        files={'file': f},
        data={'expiry': '1d', 'max_downloads': 3},  # Test with limit of 3
        timeout=300
    )
print("Upload:", resp.json())
file_id = resp.json()['id']

# 2. Check status
status = requests.get(f'http://localhost:8000/status/{file_id}').json()
print(f"Status: {status['file_size_mb']}MB, Checksum: {status['checksum']}")

# 3. Download with progress
download = requests.get(f'http://localhost:8000/d/{file_id}', stream=True)
content_length = int(download.headers['Content-Length'])
downloaded = 0

with open(savename, 'wb') as f:
    for chunk in download.iter_content(chunk_size=1024*1024):
        f.write(chunk)
        downloaded += len(chunk)
        print(f"Progress: {downloaded}/{content_length} ({100*downloaded//content_length}%)", end='\r')

print(f"\nDownload complete: {downloaded} bytes")

# 4. Verify checksum locally
sha256 = hashlib.sha256()
with open(savename, 'rb') as f:
    while chunk := f.read(1024*1024):
        sha256.update(chunk)
local_checksum = sha256.hexdigest()

print(f"Expected: {status['checksum']}")
print(f"Got:      {local_checksum}")
print(f"Match: {local_checksum == status['checksum']}")

# 5. Verify server-side
verify = requests.get(f'http://localhost:8000/verify/{file_id}').json()
print(f"Server verification: {verify}")