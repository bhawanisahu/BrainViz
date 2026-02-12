#!/usr/bin/env python3
"""Recreate the main.py file"""

MAIN_PY_CONTENT = '''from fastapi import FastAPI, UploadFile, File, Form, HTTPException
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
import logging
import traceback

from app.core.config import settings
from app.utils.fs import (
    ensure_storage,
    study_dir,
    dicom_dir,
    derivatives_dir,
    save_upload_to_dir,
    extract_zip_safely,
    get_free_space_bytes,
    remove_study,
)
from app.services import dicom_io, preprocess, segment, reconstruct, overlay


def _count_files_under(path: str) -> int:
    try:
        return sum(len(files) for _, _, files in os.walk(path))
    except Exception:
        return 0


def _count_probable_dicom(path: str, sample: int = 50) -> int:
    """Best-effort count of files that look like DICOM (by trying to read the header).
    Samples up to `sample` files for speed.
    """
    import pydicom
    checked = 0
    ok = 0
    try:
        for root, _, files in os.walk(path):
            for name in files:
                if checked >= sample:
                    return ok
                fp = os.path.join(root, name)
                try:
                    ds = pydicom.dcmread(fp, stop_before_pixels=True, force=True)
                    # Require minimal identifiers
                    if getattr(ds, 'SOPClassUID', None) is not None:
                        ok += 1
                except Exception:
                    pass
                finally:
                    checked += 1
    except Exception:
        pass
    return ok


def _zip_total_uncompressed_size(data: bytes) -> int:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return sum((zi.file_size for zi in zf.infolist()))
    except Exception:
        return 0


def _is_zip_bytes(data: bytes) -> bool:
    # ZIP local file header signature: 50 4B 03 04
    return len(data) >= 4 and data[0:4] == b"PK\\x03\\x04"

app = FastAPI(title="Brain MRI 3D Reconstruction & Tumor Highlighting", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class UploadResponse(BaseModel):
    study_id: str
    message: str


@app.on_event("startup")
async def _startup():
    ensure_storage()
    # Log resolved storage root for debugging
    try:
        print(f"[startup] STORAGE_ROOT= {settings.STORAGE_ROOT}")
    except Exception:
        pass


@app.get("/health/storage")
async def health_storage():
    ensure_storage()
    try:
        usage = shutil.disk_usage(settings.STORAGE_ROOT)
        return {
            "storage_root": settings.STORAGE_ROOT,
            "total_bytes": int(usage.total),
            "used_bytes": int(usage.used),
            "free_bytes": int(usage.free),
        }
    except Exception as e:
        # If path invalid or not accessible
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/upload", response_model=UploadResponse)
async def upload(files: List[UploadFile] = File(...), anonymize: bool = Form(default=True)):
    logger = logging.getLogger("uvicorn.error")
    
    # Maximum file size: 2GB per file
    MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024
    
    # Generate study ID early so it's available in exception handlers
    sid = str(uuid.uuid4())
    
    try:
        logger.info(f"Upload request received: {len(files)} files")
        
        sdir = study_dir(sid)
        
        # Quick low-space guard before creating anything
        if get_free_space_bytes(settings.STORAGE_ROOT) < 100 * 1024 * 1024:
            raise HTTPException(status_code=507, detail="Insufficient storage space.")
        os.makedirs(dicom_dir(sid), exist_ok=True)
        logger.info(f"Created study directory: {dicom_dir(sid)}")

        # Accept DICOM files or a ZIP
        extracted_any = False
        for f in files:
            name = f.filename or ""
            low = name.lower()
            
            logger.info(f"Processing file: {name}")
            
            if low.endswith(".zip"):
                logger.info(f"Reading ZIP file in chunks: {name}")
                # Read file in chunks to avoid memory issues
                chunks = []
                total_size = 0
                while True:
                    chunk = await f.read(8192 * 1024)  # 8MB chunks
                    if not chunk:
                        break
                    total_size += len(chunk)
                    if total_size > MAX_FILE_SIZE:
                        raise HTTPException(status_code=413, detail=f"File {name} exceeds maximum size of 2GB")
                    chunks.append(chunk)
                data = b''.join(chunks)
                logger.info(f"Read ZIP file: {len(data)} bytes")
                total_uncompressed = _zip_total_uncompressed_size(data) or (len(data) * 3)
                free_bytes = get_free_space_bytes(settings.STORAGE_ROOT)
                safety_margin = int(50 * 1024 * 1024)
                if free_bytes < total_uncompressed + safety_margin:
                    raise HTTPException(status_code=507, detail="Insufficient storage space to extract ZIP.")
                extract_zip_safely(data, dicom_dir(sid))
                extracted_any = True
            elif low.endswith(".mat"):
                logger.info(f"Processing .mat file: {name}")
                # Read file in chunks to avoid memory issues
                chunks = []
                total_size = 0
                while True:
                    chunk = await f.read(8192 * 1024)
                    if not chunk:
                        break
                    total_size += len(chunk)
                    if total_size > MAX_FILE_SIZE:
                        raise HTTPException(status_code=413, detail=f"File {name} exceeds maximum size of 2GB")
                    chunks.append(chunk)
                data = b''.join(chunks)
                logger.info(f"Read .mat file: {len(data)} bytes")
                # Some users provide .mat that are actually ZIP archives
                if _is_zip_bytes(data):
                    logger.info(".mat file is actually a ZIP archive")
                    total_uncompressed = _zip_total_uncompressed_size(data) or (len(data) * 3)
                    free_bytes = get_free_space_bytes(settings.STORAGE_ROOT)
                    safety_margin = int(50 * 1024 * 1024)
                    if free_bytes < total_uncompressed + safety_margin:
                        raise HTTPException(status_code=507, detail="Insufficient storage space to extract MAT-as-ZIP.")
                    extract_zip_safely(data, dicom_dir(sid))
                    extracted_any = True
                else:
                    logger.warning(f".mat file is not a ZIP archive, rejecting")
                    raise HTTPException(status_code=400, detail=".mat files are supported only when they are ZIP archives containing DICOM files.")
            else:
                logger.info(f"Saving regular file: {name}")
                await save_upload_to_dir(f, dicom_dir(sid))
                logger.info(f"Saved file: {name}")

        # Validate series and optionally anonymize
        logger.info("File upload complete, starting DICOM validation")
        base = dicom_dir(sid)
        total_files = _count_files_under(base)
        logger.info(f"Total files in study directory: {total_files}")
        
        series_paths = dicom_io.collect_series(base)
        logger.info(f"Found {len(series_paths)} DICOM series")
        
        if not series_paths:
            probable = _count_probable_dicom(base)
            hint = (
                f"No valid DICOM series found. Extracted files: {total_files}, "
                f"probable DICOM headers (sampled): {probable}. "
                "If uploading a ZIP, ensure it contains one study/series (not screenshots or viewer exports)."
            )
            raise HTTPException(status_code=400, detail=hint)

        if anonymize:
            dicom_io.anonymize_dir(dicom_dir(sid))

        return UploadResponse(study_id=sid, message=f"Uploaded {len(files)} file(s){' (zip extracted)' if extracted_any else ''}.")
    except HTTPException:
        logger.error(f"HTTP exception during upload for study {sid}")
        remove_study(sid)
        raise
    except OSError as e:
        logger.error(f"OS error during upload for study {sid}: {e}")
        logger.error(traceback.format_exc())
        remove_study(sid)
        en = getattr(e, 'errno', None)
        wen = getattr(e, 'winerror', None)
        msg = str(e).lower()
        if en == errno.ENOSPC or wen == 112 or 'not enough space' in msg:
            raise HTTPException(status_code=507, detail="Insufficient storage space during upload.")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error during upload for study {sid}: {e}")
        logger.error(traceback.format_exc())
        remove_study(sid)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ingest-folder", response_model=UploadResponse)
async def ingest_folder(path: str = Form(...), anonymize: bool = Form(default=True)):
    if not os.path.isdir(path):
        raise HTTPException(status_code=400, detail="Path is not a directory")
    sid = str(uuid.uuid4())
    os.makedirs(dicom_dir(sid), exist_ok=True)
    dicom_io.copy_dicom_series(path, dicom_dir(sid))
    if anonymize:
        dicom_io.anonymize_dir(dicom_dir(sid))
    return UploadResponse(study_id=sid, message="Folder ingested.")


@app.post("/studies/{study_id}/preprocess")
async def run_preprocess(study_id: str):
    sdir = study_dir(study_id)
    if not os.path.isdir(dicom_dir(study_id)):
        raise HTTPException(status_code=404, detail="Study not found")
    meta = preprocess.build_volume(study_id)
    return JSONResponse(meta)


@app.post("/studies/{study_id}/segment")
async def run_segment(study_id: str):
    if not os.path.isfile(os.path.join(derivatives_dir(study_id), "volume.nii.gz")):
        raise HTTPException(status_code=400, detail="Run preprocessing first")
    info = segment.run(study_id)
    return JSONResponse(info)


@app.get("/studies/{study_id}/slices")
async def get_slice(
    study_id: str,
    plane: str = "axial",
    index: Optional[int] = None,
    overlay_mask: bool = True,
    window: Optional[float] = None,
    level: Optional[float] = None,
):
    if plane not in {"axial", "coronal", "sagittal"}:
        raise HTTPException(status_code=400, detail="Invalid plane")
    img = overlay.render_slice_png(study_id, plane=plane, index=index, overlay_mask=overlay_mask, window=window, level=level)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/png")


@app.get("/studies/{study_id}/mesh")
async def get_mesh(study_id: str, label: str = "tumor"):
    mesh_path = reconstruct.ensure_mesh(study_id, label=label)
    if not os.path.isfile(mesh_path):
        raise HTTPException(status_code=404, detail="Mesh not found")
    return FileResponse(mesh_path, media_type="text/plain", filename=os.path.basename(mesh_path))


@app.get("/studies/{study_id}")
async def study_status(study_id: str):
    s = {
        "study_id": study_id,
        "has_dicom": os.path.isdir(dicom_dir(study_id)),
        "has_volume": os.path.isfile(os.path.join(derivatives_dir(study_id), "volume.nii.gz")),
        "has_mask": os.path.isfile(os.path.join(derivatives_dir(study_id), "mask.nii.gz")),
        "has_mesh": os.path.isfile(os.path.join(derivatives_dir(study_id), "tumor.obj")),
    }
    return JSONResponse(s)
'''

import os

# Write the file
output_path = os.path.join("app", "main.py")
with open(output_path, "w", encoding="utf-8") as f:
    f.write(MAIN_PY_CONTENT)

print(f"✓ Created {output_path}")
print(f"  File size: {os.path.getsize(output_path)} bytes")
print(f"  Line count: {len(MAIN_PY_CONTENT.splitlines())}")
