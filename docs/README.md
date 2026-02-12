# 3D Volumetric Brain MRI Reconstruction & Tumor Highlighting

An end-to-end prototype for uploading DICOM brain MRI series, preprocessing into a normalized 3D volume, running segmentation (fallback classical pipeline), and visualizing slices and 3D mesh in a web UI.

This repo includes:
- Backend: FastAPI service for ingest, preprocess, segmentation, slice rendering with overlays, and mesh export (OBJ)
- Frontend: React + Vite app with slice viewer and Three.js-based 3D mesh viewer
- Privacy: Basic DICOM de-identification

> Note: Deep learning (MONAI/PyTorch) integration is pluggable but disabled by default. A classical Otsu+morphology fallback is provided to keep the demo runnable without a GPU or trained weights.

## Quickstart (Windows, PowerShell)

### Backend

1. Create a virtual environment and install dependencies:

```powershell
cd backend
python -m venv .venv; . .venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Optional: install torch CPU
# pip install torch==2.4.0+cpu torchvision==0.19.0+cpu --index-url https://download.pytorch.org/whl/cpu
```

2. Run the API:

```powershell
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs to view OpenAPI.

### Frontend

```powershell
cd ../frontend
npm install
npm run dev
```

Open http://localhost:5173 and use the UI to upload your DICOM files or a .zip of a series.

## Workflow

1. Upload: DICOM files(.dcm) or a .zip containing a single series
2. Preprocess: Resample to 1mm isotropic, z-score normalize; saved as `volume.nii.gz`
3. Segment: Fallback classical segmentation produces `mask.nii.gz`
4. View slices: `GET /studies/{id}/slices?plane=axial&index=...&overlay_mask=true`
5. 3D mesh: Extract surface from mask and preview in 3D; download OBJ via `/studies/{id}/mesh`

## Privacy & Compliance

- Basic de-identification removes common PHI tags at ingest (pydicom)
- All data stored under `storage/studies/{id}`; configure with `STORAGE_ROOT`
- For production/HIPAA, enable encryption at rest, access controls, and audited deletion policies

## Model Integration (MONAI/nnU-Net)

- Set `MODEL_PATH` in environment or `.env` to point to weights, then implement your model inference inside `app/services/segment.py`
- Example hooks are annotated in code; return a binary segmentation mask aligned with `volume.nii.gz`

## Exports

- Slices: PNG via API
- Volume & Mask: NIfTI (`volume.nii.gz`, `mask.nii.gz`)
- Mesh: OBJ (`tumor.obj`) for surgical planning / 3D printing

## Optional: Docker

CPU-only backend:

```powershell
cd backend
docker build -t brain-mri-backend:cpu -f Dockerfile .
# Run with storage mounted
# docker run --rm -p 8000:8000 -v ${PWD}/../storage:/data brain-mri-backend:cpu
```

GPU backend requires NVIDIA Container Toolkit and CUDA-compatible host.

## Next Steps

- Integrate an OHIF Viewer route (DICOMweb or local file import) for clinical-style viewing
- Swap classical segmentation with MONAI model (UNet/SegResNet) + post-processing
- Add multi-planar reformat (MPR) slice stacks and W/L presets
- PACS/DICOMweb export of segmentation (DICOM-SEG)
- Add authentication and secure storage for PHI compliance
