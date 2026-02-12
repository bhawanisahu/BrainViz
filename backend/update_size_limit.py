#!/usr/bin/env python3
"""Update the file size limit from 2GB to 5GB"""

import re

# Read the file
with open("app/main.py", "r", encoding="utf-8") as f:
    content = f.read()

# Replace 2GB with 5GB in the MAX_FILE_SIZE line
original = content
content = re.sub(
    r'MAX_FILE_SIZE = 2 \* 1024 \* 1024 \* 1024',
    'MAX_FILE_SIZE = 5 * 1024 * 1024 * 1024',
    content
)

# Also update the comment
content = re.sub(
    r'# Maximum file size: 2GB per file',
    '# Maximum file size: 5GB per file',
    content
)

# Update error messages
content = re.sub(
    r'exceeds maximum size of 2GB',
    'exceeds maximum size of 5GB',
    content
)

if content != original:
    with open("app/main.py", "w", encoding="utf-8") as f:
        f.write(content)
    print("✓ Updated file size limit from 2GB to 5GB")
    print("  Changed lines:")
    print("  - MAX_FILE_SIZE = 5 * 1024 * 1024 * 1024")
    print("  - Comment and error messages updated")
else:
    print("⚠ No changes made - pattern not found or already updated")
