from app.services.reconstruct import ensure_mesh

study_id = '09d7799b-3d8a-493e-9fa5-28b6dadf51be'
print('Generating brain mesh...')
try:
    brain_path = ensure_mesh(study_id, 'brain')
    print(f'✅ Success: {brain_path}')
except Exception as e:
    print(f'❌ Error: {e}')
    import traceback
    traceback.print_exc()
