"""Fix corrupted mesh endpoint in main.py"""

# Read the corrupted file
with open('app/main.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Split into lines
lines = content.split('\n')

# Find and fix the mesh endpoint
new_lines = []
i = 0
skip_mode = False

while i < len(lines):
    line = lines[i]
    
    # Detect corrupted mesh endpoint (has both decorator and other code on same line)
    if '@app.get("/studies/{study_id}/mesh")' in line and len(line) > 50:
        # Found corrupted section - insert clean version
        new_lines.append('@app.get("/studies/{study_id}/mesh")')
        new_lines.append('async def get_mesh(study_id: str, label: str = "tumor"):')
        new_lines.append('    mesh_path = reconstruct.ensure_mesh(study_id, label=label)')
        new_lines.append('    if not os.path.isfile(mesh_path):')
        new_lines.append('        raise HTTPException(status_code=404, detail="Mesh not found")')
        new_lines.append('    return FileResponse(mesh_path, media_type="text/plain", filename=os.path.basename(mesh_path))')
        new_lines.append('')
        
        # Skip corrupted lines until we find next clean @app decorator
        i += 1
        while i < len(lines):
            if lines[i].strip().startswith('@app.') and len(lines[i]) < 100:
                # Found next clean endpoint
                break
            i += 1
        continue
    
    new_lines.append(line)
    i += 1

# Write the fixed content
with open('app/main.py', 'w', encoding='utf-8') as f:
    f.write('\n'.join(new_lines))

print("✅ Fixed mesh endpoint in main.py")
print(f"Total lines: {len(new_lines)}")
