# Medical Imaging Analysis Platform - Complete Documentation

## Project Overview

A full-stack web application for medical imaging analysis with advanced 3D visualization, automated segmentation, and anatomical brain mesh generation. Built for processing MRI scans with a focus on brain tumor analysis and high-quality neuroanatomical surface rendering.

**Tech Stack:**
- **Backend:** Python (FastAPI, SimpleITK, scikit-image, nibabel)
- **Frontend:** React + TypeScript + Vite + Three.js
- **Deployment:** Docker-ready with GPU support options

---

## Architecture

### Backend (Python/FastAPI)

#### Core Services

**File Handlers (`app/services/file_handlers.py`)**
- Universal medical imaging loader supporting:
  - DICOM files and series
  - NIfTI volumes (.nii, .nii.gz)
  - MATLAB files (.mat) - single 3D volumes or slice stacks
  - ZIP archives
  - TAR archives (.tar, .tar.gz, .tgz, .tar.bz2)
- Automatic format detection and extraction
- 4D volume handling (multi-channel MRI: T1, T1ce, T2, FLAIR)
- BraTS dataset support (imagesTr/labelsTr folder structure)
- Automatic mask detection and loading

**Preprocessing (`app/services/preprocess.py`)**
- Multi-format volume ingestion
- Intensity normalization (0-3 range for visualization)
- Spatial resampling to 1mm isotropic spacing
- Volume validation (full-brain vs mask-only detection)
- DICOM series analysis and selection
- Automatic T1/T2 anatomical series detection

**Segmentation (`app/services/segment.py`)**
- Automatic Otsu-based thresholding for tumor detection
- Morphological cleanup (small object removal, dilation)
- Ground truth mask support from uploads
- 3D volume validation before processing
- Safe fallback when morphology operations fail

**Brain Reconstruction (`app/services/reconstruct.py`)**
- **Anatomical Brain Surface Generation:**
  - Conservative skull stripping (preserves cortex)
  - Intensity-based mesh extraction (not binary mask)
  - Multi-pass Gaussian smoothing (σ=1.0, σ=1.5)
  - Marching cubes isosurface at 30th percentile (gray matter)
  - High-resolution output (150k-200k vertices)
  - Atlas-quality surfaces (neuroanatomy.ca standard)
- **Tumor Mesh Generation:**
  - Binary mask-based extraction
  - Marching cubes with morphological smoothing
  - Typical output: 20k-50k vertices
- **Quality Control:**
  - Vertex count validation (min 50k, max 2M)
  - Bounding box extent checks
  - Aspect ratio validation
  - QC results saved as `.qc.json` sidecars
  - 422 HTTP errors for failed QC (clear user feedback)

**Overlay Rendering (`app/services/overlay.py`)**
- 2D slice extraction (axial, coronal, sagittal)
- Tumor mask overlay with transparency
- Window/level controls (auto, brain, bone presets)
- Mask type detection (brain vs tumor classification)
- Overlay suppression for brain extraction masks (prevents red blanket effect)

**Mesh Quality Control (`app/services/mesh_qc.py`)**
- Vertex count thresholds
- Bounding box extent validation
- Aspect ratio checks
- QC gating to prevent degenerate mesh delivery
- JSON report generation

**Skull Stripping (`app/services/skull_stripping.py`)**
- Conservative thresholding (Otsu × 0.7 fallback)
- Gentle morphological cleanup
- Largest connected component extraction
- Cortical surface preservation
- Binary closing for smooth boundaries

**DICOM Series Selection (`app/services/dicom_series_selector.py`)**
- Anatomical series detection (T1, T2, MPRAGE, SPGR, FSPGR, BRAVO, CUBE, SPACE)
- FLAIR rejection (too bright for skull stripping)
- Mask detection and rejection
- Slice count and coverage validation
- Confidence-based ranking

**Validation (`app/services/validation.py`)**
- Full-brain volume validation
- Coverage percentage analysis
- Intensity range checks
- Shape and dimension validation
- Mask-only detection

#### Configuration (`app/core/config.py`)

```python
STORAGE_ROOT: Path to study storage (default: ./storage)
MAX_UPLOAD_GB: Upload size limit (default: 20 GB, configurable via env)
REFERENCE_BRAIN_OBJ: Optional reference mesh for QA (startup validation)
REFERENCE_BRAIN_NII: Optional reference volume for validation
```

**Environment Variables (.env):**
```bash
STORAGE_ROOT=E:\gowri-storage
MAX_UPLOAD_GB=10
REFERENCE_BRAIN_OBJ=/path/to/reference/brain.obj  # Optional
REFERENCE_BRAIN_NII=/path/to/reference/brain.nii.gz  # Optional
```

#### API Endpoints

**Upload & Study Management**
- `POST /upload` - Multi-format file upload (ZIP/TAR/DICOM/NIfTI/MAT)
- `GET /studies/{study_id}` - Study status and metadata
- `GET /studies/{study_id}/series` - DICOM series analysis

**Processing Pipeline**
- `POST /studies/{study_id}/preprocess` - Extract volume, normalize, validate
- `POST /studies/{study_id}/segment` - Tumor segmentation (auto or ground truth)

**Visualization**
- `GET /studies/{study_id}/slices` - 2D slice rendering with overlay
  - Query params: `plane`, `index`, `overlay_mask`, `window`, `level`
- `GET /studies/{study_id}/mesh?label={brain|tumor}` - 3D mesh (OBJ format)

**Quality Assurance**
- `GET /studies/{study_id}/overlay-status` - Mask type detection
- `GET /health/storage` - Disk space and storage status
- `GET /health/brain-qa` - Reference mesh QA status (if configured)

**Error Handling:**
- `404` - Study/file not found
- `413` - File exceeds upload limit
- `422` - QC failed, empty mesh, or invalid input data
- `500` - Processing errors with detailed traceback logs

---

### Frontend (React + TypeScript)

#### Components

**Upload Page (`pages/Upload.tsx`)**
- Drag-and-drop file upload
- Multi-format support indication
- Real-time upload progress
- Study ID generation and display

**Study View (`pages/Study.tsx`)**
- Processing pipeline controls (Preprocess, Segment)
- Multi-plane 2D slice viewer (axial, coronal, sagittal)
- Slice navigation controls
- Overlay toggle
- Status indicators

**3D Viewer (`pages/Viewer3D.tsx`)**
- Three.js-based mesh rendering
- Dual-mesh support (brain + tumor)
- Orbit controls (rotation, zoom, pan)
- Mesh loading states
- WebGL-optimized rendering

**API Client (`api/client.ts`)**
- Centralized Axios instance
- Typed request/response interfaces
- Error handling wrappers
- Base URL configuration (http://localhost:8000)

#### Routing
```
/ - Upload page
/study/:studyId - Study processing and 2D viewing
/study/:studyId/3d - 3D mesh viewer
```

---

## Data Flow

### Upload to Visualization Pipeline

1. **Upload:**
   - User uploads ZIP/TAR/DICOM/NIfTI/MAT file
   - File saved as `upload.*` in study directory
   - Processing deferred until Preprocess button clicked

2. **Preprocessing:**
   - Universal loader detects file type
   - Archives extracted (ZIP/TAR)
   - 4D volumes converted to 3D (first channel)
   - BraTS masks auto-detected from `labelsTr` folder
   - Volume normalized and saved as `volume.nii.gz`
   - Optional mask saved as `mask.nii.gz`

3. **Segmentation:**
   - If ground truth mask exists → skip automatic segmentation
   - Otherwise → Otsu thresholding + morphological cleanup
   - Result saved as `mask.nii.gz`

4. **2D Visualization:**
   - Slices extracted on-the-fly from `volume.nii.gz`
   - Optional overlay from `mask.nii.gz` (red transparent)
   - Overlay suppressed if mask is brain extraction (not tumor)
   - Window/level adjustments for contrast

5. **3D Mesh Generation:**
   - **Brain mesh:** Intensity-based cortical surface
     - Skull stripping with cortex preservation
     - Gaussian smoothing passes
     - Isosurface at gray matter intensity
     - QC validation
     - Saved as `brain.obj` + `brain.qc.json`
   - **Tumor mesh:** Binary mask isosurface
     - Marching cubes on segmentation
     - Morphological smoothing
     - Saved as `tumor.obj`

6. **3D Visualization:**
   - OBJ files loaded into Three.js
   - Brain rendered in gray (MeshStandardMaterial)
   - Tumor rendered in red (semi-transparent)
   - Interactive camera controls

---

## Storage Structure

```
STORAGE_ROOT/
└── studies/
    └── {study-uuid}/
        ├── upload.*              # Original uploaded file (ZIP/TAR/NIfTI/MAT)
        ├── dicom/                # Extracted DICOM series or TAR contents
        │   └── ...
        └── derivatives/
            ├── volume.nii.gz     # Preprocessed volume (normalized, 3D)
            ├── mask.nii.gz       # Tumor segmentation mask
            ├── brain.obj         # Anatomical brain surface mesh
            ├── brain.qc.json     # Brain mesh QC report
            └── tumor.obj         # Tumor mesh
```

**Typical Study Sizes:**
- Upload file: 4-10 GB (ZIP/TAR of NIfTI or DICOM)
- Extracted data: 1-3 GB (uncompressed DICOM/NIfTI)
- Preprocessed volume: 50-200 MB
- Meshes: 10-50 MB each

---

## Key Features

### Advanced File Format Support

**Multi-Format Ingestion:**
- DICOM series (ZIP or folder)
- NIfTI volumes (.nii, .nii.gz) with optional masks
- MATLAB .mat files (3D volumes or 2D slice stacks)
- ZIP archives containing any of the above
- TAR archives (.tar, .tar.gz, .tgz, .tar.bz2)
- 4D NIfTI volumes (multi-channel MRI) → auto-converted to 3D

**BraTS Dataset Support:**
- Automatic detection of `imagesTr`/`labelsTr` folder structure
- Multi-channel volume handling (T1, T1ce, T2, FLAIR)
- Ground truth mask loading from `labelsTr`
- Multi-label segmentation support

### Intelligent DICOM Processing

**Series Selection:**
- Automatic T1/T2 anatomical series detection
- Keyword matching: MPRAGE, SPGR, FSPGR, BRAVO, CUBE, SPACE, TSE, FSE
- FLAIR rejection (incompatible with skull stripping)
- Mask series rejection (binary data)
- Coverage validation (minimum slice count thresholds)
- Confidence-based ranking for multi-series studies

**Metadata Extraction:**
- Series description, modality, slice count
- SOP class identification
- Anatomical vs functional classification

### Atlas-Quality Brain Mesh Generation

**Cortical Surface Extraction:**
- **Not** a simple binary mask extrusion
- Intensity-based extraction preserving anatomical detail
- Multi-pass smoothing (σ=1.0, σ=1.5) for gyri/sulci
- Isosurface at 30th percentile (gray matter threshold)
- Conservative skull stripping to preserve cortex
- High vertex count (150k-200k) for anatomical detail

**Quality Control:**
- Vertex count validation (50k minimum, 2M maximum)
- Bounding box extent checks (minimum 80mm in each dimension)
- Aspect ratio validation (prevents pancake artifacts)
- QC failures return HTTP 422 with clear error messages
- QC results saved as JSON sidecars for debugging

**Reference QA (Optional):**
- Startup validation against known-good reference mesh
- Health endpoint reports QC status
- Useful for pipeline regression testing

### Overlay Classification

**Brain vs Tumor Mask Detection:**
- Coverage-based classification (>10% = brain mask)
- Automatic overlay suppression for brain masks
- Prevents "red blanket" effect when overlaying brain extraction results
- Dedicated endpoint: `GET /studies/{id}/overlay-status`

### Large File Handling

**Upload Limits:**
- Configurable via `MAX_UPLOAD_GB` environment variable
- Default: 20 GB (suitable for large DICOM studies)
- Streaming validation during upload (no memory buffering)
- Clean error messages when limit exceeded (HTTP 413)

**Disk Space Management:**
- Health endpoint reports free space
- Graceful error handling when disk full
- Archive extraction monitors available space

---

## Development Setup

### Prerequisites

**Backend:**
```bash
Python 3.10+
Virtual environment (venv/conda)
```

**Frontend:**
```bash
Node.js 18+
npm or yarn
```

### Backend Installation

```bash
cd backend

# Create virtual environment
python -m venv .venv

# Activate (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Create .env file
echo "STORAGE_ROOT=E:\gowri-storage" > .env
echo "MAX_UPLOAD_GB=10" >> .env
```

**requirements.txt:**
```
fastapi==0.114.0
uvicorn[standard]==0.30.6
pydicom==2.4.4
SimpleITK==2.4.0
nibabel==5.2.1
numpy==2.2.6
scipy==1.14.1
scikit-image==0.24.0
pillow==10.3.0
h5py==3.11.0
monai==1.3.2
vtk==9.3.0
opencv-python-headless==4.10.0.84
python-multipart==0.0.9
pydantic==2.9.2
pydantic-settings==2.6.1
pytest==8.3.3
```

### Frontend Installation

```bash
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
```

**package.json:**
```json
{
  "dependencies": {
    "react": "^18.x",
    "react-dom": "^18.x",
    "react-router-dom": "^6.x",
    "three": "^0.160.x",
    "@react-three/fiber": "^8.x",
    "@react-three/drei": "^9.x",
    "axios": "^1.x"
  }
}
```

### Running the Application

**Terminal 1 - Backend:**
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --port 8000
```

**Terminal 2 - Frontend:**
```powershell
cd frontend
npm run dev
```

**Access:**
- Frontend UI: http://localhost:5173
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/docs

---

## VS Code Tasks

**Configured tasks (`.vscode/tasks.json`):**

**Run Backend:**
```json
{
  "label": "Run Backend (uvicorn)",
  "type": "shell",
  "command": "powershell",
  "args": [
    "-NoProfile", "-Command",
    "cd backend; if (!(Test-Path .venv)) { python -m venv .venv }; . .venv/Scripts/Activate.ps1; if (!(Test-Path .env)) { \"STORAGE_ROOT=E:\\gowri-storage\" | Out-File -FilePath .env -Encoding ascii -Force }; python -m pip install -r requirements.txt; python -m uvicorn app.main:app --reload --port 8000"
  ],
  "isBackground": true
}
```

**Run Frontend:**
```json
{
  "label": "Run Frontend (vite)",
  "type": "shell",
  "command": "powershell",
  "args": [
    "-NoProfile", "-Command",
    "cd frontend; if (!(Test-Path node_modules)) { npm install }; npm run dev"
  ],
  "isBackground": true
}
```

**Usage:**
- `Ctrl+Shift+P` → "Tasks: Run Task" → Select task

---

## Docker Deployment

### CPU Version

**Dockerfile:**
```dockerfile
FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

ENV STORAGE_ROOT=/data/storage
ENV MAX_UPLOAD_GB=20

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Build & Run:**
```bash
docker build -t medical-imaging-api .
docker run -p 8000:8000 -v /path/to/storage:/data/storage medical-imaging-api
```

### GPU Version (for MONAI/PyTorch models)

**Dockerfile.gpu:**
```dockerfile
FROM nvidia/cuda:11.8.0-runtime-ubuntu22.04

RUN apt-get update && apt-get install -y python3.10 python3-pip
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt torch torchvision

COPY app ./app

ENV STORAGE_ROOT=/data/storage
ENV MAX_UPLOAD_GB=20

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Build & Run:**
```bash
docker build -f Dockerfile.gpu -t medical-imaging-api-gpu .
docker run --gpus all -p 8000:8000 -v /path/to/storage:/data/storage medical-imaging-api-gpu
```

---

## Testing

### Backend Tests

```bash
cd backend
.\.venv\Scripts\Activate.ps1
pytest app/tests/
```

**Test Coverage:**
- `test_smoke.py` - Basic sanity checks
- Add integration tests for:
  - File format loading
  - Preprocessing pipeline
  - Mesh generation QC
  - API endpoints

### Frontend Tests

```bash
cd frontend
npm test
```

---

## Troubleshooting

### Common Issues

**1. Port 8000 Already in Use**
```powershell
# Find process
netstat -ano | findstr :8000

# Kill process
taskkill /F /PID <process_id>
```

**2. Disk Space Full**
- Check `/health/storage` endpoint
- Delete old studies from storage directory
- Increase `MAX_UPLOAD_GB` if needed (not recommended above 20GB)

**3. 4D Volume Processing Errors**
- System auto-selects first channel (usually T1)
- Check logs for "4D volume detected" message
- Verify volume shape in preprocessing output

**4. Mesh QC Failures (HTTP 422)**
- Check `.qc.json` file in derivatives folder
- Common causes:
  - Input volume is mask-only (not full brain)
  - Volume too small (partial scan)
  - Intensity range incompatible with skull stripping
- Review vertex count and bounding box extent in QC report

**5. Overlay Shows Entire Brain Red**
- System should auto-detect brain masks and suppress overlay
- Check `GET /studies/{id}/overlay-status` endpoint
- If coverage >10%, mask classified as brain (not tumor)

**6. DICOM Series Not Detected**
- Ensure files have `.dcm` extension or valid DICOM headers
- Check series description matches anatomical keywords
- Verify minimum slice count (typically 50+ slices)
- Review `/studies/{id}/series` endpoint for analysis

**7. TAR/ZIP Extraction Fails**
- Check available disk space
- Verify archive isn't corrupted
- Check logs for detailed error message
- Ensure nested folder structure isn't too deep

---

## Performance Optimization

### Backend

**Mesh Generation:**
- Marching cubes is CPU-intensive (can take 30-60s for high-res)
- Consider decimation for web delivery (target ~100k vertices)
- Cache generated meshes (no need to regenerate on every request)

**DICOM Loading:**
- Lazy loading: only read metadata until series selected
- Use `pydicom.dcmread(..., stop_before_pixels=True)` for speed

**Preprocessing:**
- Spatial resampling is memory-intensive
- Process volumes in chunks for very large datasets
- Consider downsampling for preview purposes

### Frontend

**3D Rendering:**
- Use BufferGeometry for large meshes
- Implement level-of-detail (LOD) for complex scenes
- Lazy-load meshes (don't fetch until 3D view opened)
- Consider mesh compression (Draco encoding)

**2D Slicing:**
- Implement slice caching on backend
- Use image CDN for frequently accessed slices
- Consider pre-rendering common slice ranges

---

## Roadmap

### Planned Features

**Backend Enhancements:**
- [ ] HD-BET integration for skull stripping (toggle via config)
- [ ] FreeSurfer integration for cortical parcellation
- [ ] Mesh decimation endpoint (high-res → web-optimized)
- [ ] Expose mesh QC results via API (`GET /studies/{id}/mesh-qc`)
- [ ] MONAI model integration for segmentation
- [ ] Multi-label segmentation support (edema, necrosis, enhancing tumor)
- [ ] Batch processing API
- [ ] Study sharing and collaboration features

**Frontend Enhancements:**
- [ ] Window/level presets UI (brain, bone, soft tissue)
- [ ] Measurement tools (distance, area, volume)
- [ ] Annotation support for 2D slices
- [ ] Side-by-side comparison view
- [ ] Time-series support for longitudinal studies
- [ ] Export capabilities (screenshots, mesh downloads, reports)
- [ ] Mobile-responsive design
- [ ] Dark mode

**Quality & Testing:**
- [ ] Comprehensive integration tests
- [ ] Performance benchmarking suite
- [ ] Reference dataset validation
- [ ] Automated QA regression tests
- [ ] Error recovery and retry logic
- [ ] Better progress indicators for long operations

**DevOps:**
- [ ] CI/CD pipeline (GitHub Actions)
- [ ] Kubernetes deployment manifests
- [ ] Production logging and monitoring
- [ ] Automated backups
- [ ] Multi-user authentication and authorization

---

## API Reference Summary

### Upload
- `POST /upload` - Multi-format file upload

### Processing
- `POST /studies/{id}/preprocess` - Volume extraction and normalization
- `POST /studies/{id}/segment` - Tumor segmentation

### Data Access
- `GET /studies/{id}` - Study metadata and status
- `GET /studies/{id}/series` - DICOM series analysis
- `GET /studies/{id}/slices` - 2D slice rendering
- `GET /studies/{id}/mesh?label={brain|tumor}` - 3D mesh (OBJ)
- `GET /studies/{id}/overlay-status` - Mask classification

### Health & QA
- `GET /health/storage` - Disk space status
- `GET /health/brain-qa` - Reference mesh QA (if configured)

---

## Contributing

### Code Style
- Backend: Black formatter, type hints (Pylance strict mode)
- Frontend: ESLint + Prettier, TypeScript strict mode

### Commit Guidelines
```
feat: Add support for TAR archives
fix: Correct 4D volume handling in NIfTI loader
docs: Update API reference for overlay-status endpoint
refactor: Extract skull stripping to separate module
test: Add integration tests for mesh QC
```

---

## License

(Specify your license here - MIT, Apache 2.0, proprietary, etc.)

---

## Acknowledgments

**Libraries & Frameworks:**
- FastAPI - Modern Python web framework
- SimpleITK - Medical image processing
- scikit-image - Marching cubes and morphology
- Three.js - 3D rendering
- React - UI framework

**Datasets & Standards:**
- BraTS (Brain Tumor Segmentation Challenge)
- DICOM standard
- NIfTI format specification

**Inspiration:**
- neuroanatomy.ca - Atlas-quality brain rendering
- BrainFacts.org - Neuroanatomy visualization standards

---

## Contact & Support

(Add your contact information, issue tracker URL, documentation site, etc.)

---

**Last Updated:** October 27, 2025  
**Version:** 1.0.0  
**Status:** Production-ready with active development
