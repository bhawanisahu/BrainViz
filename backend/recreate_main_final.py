#!/usr/bin/env python3
"""Final complete recreation of main.py with proper formatting"""

content = '''from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from pydantic import BaseModel
from typing import List, Optional
import io
import os
import zipfile
import uuid
import errno
import shutil
import traceback
import logging

from app.models.schemas import UploadResponse, HealthResponse, StudyStatus
from app.core.config import STORAGE_ROOT
from app.services import dicom_io, preprocess, segment, overlay, reconstruct
from app.utils.fs import ensure_study_dirs, remove_study

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Medical Imaging API")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Constants
MAX_FILE_SIZE = 5 * 1024 * 1024 * 1024  # 5GB


@app.get("/")
async def root():
    return {"message": "Medical Imaging API", "status": "online"}


@app.get("/health/storage")
async def health_storage():
    """Check storage health and available space"""
    try:
        stat = shutil.disk_usage(STORAGE_ROOT)
        free_gb = stat.free / (1024**3)
        return HealthResponse(
            status="ok",
            storage_root=str(STORAGE_ROOT),
            free_space_gb=round(free_gb, 2)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Storage check failed: {str(e)}")


@app.post("/upload", response_model=UploadResponse)
async def upload(file: UploadFile = File(...)):
    """
    Upload DICOM files or ZIP archives containing DICOM data.
    
    - Accepts single DICOM files or ZIP archives
    - Maximum file size: 5GB
    - Returns study_id for tracking
    """
    study_id = str(uuid.uuid4())
    logger.info(f"Starting upload for study {study_id}, filename: {file.filename}")
    
    try:
        # Validate file size
        file_size = 0
        chunk_size = 8 * 1024 * 1024  # 8MB chunks
        
        # Create study directories
        study_dir, dicom_dir, deriv_dir = ensure_study_dirs(study_id)
        
        # Determine if ZIP or single DICOM
        is_zip = file.filename and file.filename.lower().endswith('.zip')
        
        if is_zip:
            # Save ZIP file
            zip_path = study_dir / "upload.zip"
            logger.info(f"Receiving ZIP file to {zip_path}")
            
            with open(zip_path, "wb") as f:
                while chunk := await file.read(chunk_size):
                    file_size += len(chunk)
                    if file_size > MAX_FILE_SIZE:
                        remove_study(study_id)
                        raise HTTPException(
                            status_code=413,
                            detail=f"File exceeds maximum size of {MAX_FILE_SIZE / (1024**3):.1f}GB"
                        )
                    f.write(chunk)
            
            logger.info(f"ZIP file saved ({file_size / (1024**2):.1f} MB), extracting...")
            
            # Extract ZIP
            try:
                with zipfile.ZipFile(zip_path, 'r') as zf:
                    # Security: validate paths
                    for info in zf.infolist():
                        if info.filename.startswith('/') or '..' in info.filename:
                            continue
                        # Skip macOS metadata
                        if '__MACOSX' in info.filename or info.filename.startswith('.'):
                            continue
                        zf.extract(info, dicom_dir)
                    
                logger.info(f"Extraction complete to {dicom_dir}")
                os.remove(zip_path)  # Clean up ZIP after extraction
                
            except zipfile.BadZipFile:
                remove_study(study_id)
                raise HTTPException(status_code=400, detail="Invalid ZIP file")
        
        else:
            # Single DICOM file
            save_path = dicom_dir / (file.filename or "image.dcm")
            logger.info(f"Receiving single DICOM file to {save_path}")
            
            with open(save_path, "wb") as f:
                while chunk := await file.read(chunk_size):
                    file_size += len(chunk)
                    if file_size > MAX_FILE_SIZE:
                        remove_study(study_id)
                        raise HTTPException(
                            status_code=413,
                            detail=f"File exceeds maximum size of {MAX_FILE_SIZE / (1024**3):.1f}GB"
                        )
                    f.write(chunk)
        
        # Validate DICOM data
        logger.info(f"Validating DICOM data for study {study_id}")
        series_map = dicom_io.collect_series(dicom_dir)
        
        if not series_map:
            remove_study(study_id)
            raise HTTPException(
                status_code=400,
                detail="No valid DICOM series found in uploaded data"
            )
        
        logger.info(f"Found {len(series_map)} DICOM series for study {study_id}")
        
        return UploadResponse(
            study_id=study_id,
            message=f"Upload successful. Found {len(series_map)} DICOM series."
        )
    
    except HTTPException:
        raise
    except OSError as e:
        if e.errno == errno.ENOSPC:
            remove_study(study_id)
            raise HTTPException(status_code=507, detail="Insufficient storage space")
        logger.error(f"OSError during upload: {e}")
        remove_study(study_id)
        raise HTTPException(status_code=500, detail=f"Storage error: {str(e)}")
    except Exception as e:
        logger.error(f"Unexpected error during upload for study {study_id}: {e}")
        logger.error(traceback.format_exc())
        remove_study(study_id)
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@app.get("/studies/{study_id}", response_model=StudyStatus)
async def get_study(study_id: str):
    """Get study processing status and metadata"""
    study_dir, dicom_dir, deriv_dir = ensure_study_dirs(study_id, create=False)
    
    if not study_dir.exists():
        raise HTTPException(status_code=404, detail="Study not found")
    
    # Check what exists
    has_dicom = dicom_dir.exists() and any(dicom_dir.rglob("*.dcm"))
    volume_path = deriv_dir / "volume.nii.gz"
    mask_path = deriv_dir / "mask.nii.gz"
    mesh_path = deriv_dir / "tumor.obj"
    
    # Count series
    series_count = None
    volume_shape = None
    
    if has_dicom:
        try:
            series_map = dicom_io.collect_series(dicom_dir)
            series_count = len(series_map)
        except Exception:
            pass
    
    if volume_path.exists():
        try:
            import SimpleITK as sitk
            img = sitk.ReadImage(str(volume_path))
            volume_shape = img.GetSize()[::-1]  # ITK to numpy order
        except Exception:
            pass
    
    return StudyStatus(
        study_id=study_id,
        has_dicom=has_dicom,
        has_volume=volume_path.exists(),
        has_mask=mask_path.exists(),
        has_mesh=mesh_path.exists(),
        dicom_series_count=series_count,
        volume_shape=volume_shape
    )


@app.post("/studies/{study_id}/preprocess")
async def run_preprocess(study_id: str):
    """Preprocess DICOM data into a volume"""
    try:
        preprocess.run(study_id)
        return {"status": "success", "message": "Preprocessing complete"}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Preprocessing failed for {study_id}: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Preprocessing failed: {str(e)}")


@app.post("/studies/{study_id}/segment")
async def run_segment(study_id: str):
    """Segment the preprocessed volume"""
    try:
        segment.run(study_id)
        return {"status": "success", "message": "Segmentation complete"}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Segmentation failed for {study_id}: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Segmentation failed: {str(e)}")


@app.get("/studies/{study_id}/slices")
async def get_slice(
    study_id: str,
    plane: str = "axial",
    index: int = 0,
    overlay: bool = False,
    window: Optional[str] = None,
    level: Optional[str] = None
):
    """
    Get a 2D slice as PNG.
    
    - plane: 'axial', 'coronal', or 'sagittal'
    - index: slice index
    - overlay: show segmentation overlay
    - window/level: 'auto' or numeric values
    """
    try:
        png_bytes = overlay.render_slice_png(
            study_id=study_id,
            plane=plane,
            index=index,
            overlay=overlay,
            window=window,
            level=level
        )
        return StreamingResponse(io.BytesIO(png_bytes), media_type="image/png")
    
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Slice rendering failed: {e}")
        raise HTTPException(status_code=500, detail=f"Rendering failed: {str(e)}")


@app.get("/studies/{study_id}/mesh")
async def get_mesh(study_id: str, label: str = "tumor"):
    """
    Get 3D mesh as OBJ file.
    
    - label: 'tumor' for segmentation mesh, 'brain' for brain surface
    """
    try:
        obj_path = reconstruct.ensure_mesh(study_id, label=label)
        return FileResponse(
            path=str(obj_path),
            media_type="text/plain",
            filename=f"{label}.obj"
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Mesh generation failed for {study_id} ({label}): {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Mesh generation failed: {str(e)}")
'''

# Write the file
output_path = r"C:\Users\USER\Downloads\gowri-project\backend\app\main.py"
with open(output_path, "w", encoding="utf-8") as f:
    f.write(content)

print(f"✓ Successfully wrote {len(content)} bytes to {output_path}")
print(f"✓ File has {len(content.splitlines())} lines")
