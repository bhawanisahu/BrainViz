"""Complete recreation of main.py with proper mesh endpoint"""

MAIN_PY_CONTENT = '''import os
import io
import uuid
import shutil
import zipfile
from typing import List
from fastapi import FastAPI, File, UploadFile, HTTPException, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from app.core.config import settings
from app.models.schemas import UploadResponse, HealthResponse, StudyStatus
from app.services import dicom_io, preprocess, segment, overlay, reconstruct
from app.utils.fs import (
    ensure_storage, 
    dicom_dir, 
    derivatives_dir, 
    remove_study,
    get_free_space_bytes
)

app = FastAPI(title="Medical Imaging API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    return {"status": "ok"}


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
    import logging
    import traceback
    logger = logging.getLogger("uvicorn.error")
    
    # Maximum file size: 5GB per file
    MAX_FILE_SIZE = 5 * 1024 * 1024 * 1024

    # Generate study ID early so it's available in exception handlers
    sid = str(uuid.uuid4())
    logger.info(f"Upload started for study {sid}")

    try:
        # Quick low-space guard before creating anything
        if get_free_space_bytes(settings.STORAGE_ROOT) < 100 * 1024 * 1024:  # 100MB
            raise HTTPException(status_code=507, detail="Insufficient storage space.")

        os.makedirs(dicom_dir(sid), exist_ok=True)
        logger.info(f"Created study directory: {dicom_dir(sid)}")

        # Accept DICOM files or a ZIP
        extracted_any = False
        for f in files:
            name = f.filename or ""
            logger.info(f"Processing file: {name}, content_type={f.content_type}")

            # Read file in chunks to handle large files
            file_data = bytearray()
            chunk_size = 8 * 1024 * 1024  # 8MB chunks
            bytes_read = 0
            
            while True:
                chunk = await f.read(chunk_size)
                if not chunk:
                    break
                bytes_read += len(chunk)
                if bytes_read > MAX_FILE_SIZE:
                    remove_study(sid)
                    raise HTTPException(status_code=413, detail=f"File {name} exceeds 5GB limit")
                file_data.extend(chunk)
            
            logger.info(f"Read {bytes_read} bytes from {name}")

            # If it's a .zip, extract it
            if name.lower().endswith(".zip"):
                logger.info(f"Extracting ZIP archive: {name}")
                zip_bytes = io.BytesIO(file_data)
                try:
                    with zipfile.ZipFile(zip_bytes, "r") as zf:
                        members = zf.namelist()
                        logger.info(f"ZIP contains {len(members)} files")
                        
                        # Extract only valid files, skip system files
                        extracted_count = 0
                        for member in members:
                            # Skip directory entries
                            if member.endswith('/'):
                                continue
                            # Skip macOS metadata and hidden files
                            if any(part.startswith('.') or part == '__MACOSX' for part in member.split('/')):
                                continue
                            
                            # Extract to DICOM directory
                            try:
                                zf.extract(member, dicom_dir(sid))
                                extracted_count += 1
                            except Exception as e:
                                logger.warning(f"Failed to extract {member}: {e}")
                        
                        logger.info(f"Successfully extracted {extracted_count} files from ZIP")
                        extracted_any = True
                except zipfile.BadZipFile:
                    remove_study(sid)
                    raise HTTPException(status_code=400, detail=f"{name} is not a valid ZIP archive")
            else:
                # Assume raw DICOM file
                dcm_path = os.path.join(dicom_dir(sid), name)
                logger.info(f"Writing DICOM file to: {dcm_path}")
                os.makedirs(os.path.dirname(dcm_path), exist_ok=True)
                with open(dcm_path, "wb") as out:
                    out.write(file_data)
                extracted_any = True

        if not extracted_any:
            remove_study(sid)
            raise HTTPException(status_code=400, detail="No valid files uploaded")

        # Optionally anonymize
        if anonymize:
            logger.info("Anonymizing DICOM files")
            dicom_io.anonymize_dir(dicom_dir(sid))

        # Validate that we have valid DICOM series
        series_list = dicom_io.collect_series(dicom_dir(sid))
        logger.info(f"Found {len(series_list)} DICOM series in study {sid}")
        
        if not series_list:
            remove_study(sid)
            raise HTTPException(status_code=400, detail="No valid DICOM series found in uploaded files")

        return UploadResponse(study_id=sid, series_count=len(series_list))

    except HTTPException:
        raise
    except OSError as e:
        logger.error(f"OS error during upload: {e}")
        logger.error(traceback.format_exc())
        remove_study(sid)
        if e.errno == 28:  # No space left on device
            raise HTTPException(status_code=507, detail="Server storage full")
        raise HTTPException(status_code=500, detail=f"Storage error: {str(e)}")
    except Exception as e:
        logger.error(f"Unexpected error during upload: {e}")
        logger.error(traceback.format_exc())
        remove_study(sid)
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@app.post("/studies/{study_id}/preprocess")
async def run_preprocess(study_id: str):
    try:
        preprocess.run(study_id)
        return {"status": "complete"}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/studies/{study_id}/segment")
async def run_segment(study_id: str):
    try:
        segment.run(study_id)
        return {"status": "complete"}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/studies/{study_id}/slices")
async def get_slice(
    study_id: str,
    plane: str = "axial",
    index: int = 50,
    overlay: bool = True,
    window: str = "auto",
    level: str = "auto"
):
    overlay_mask = overlay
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
    }
    return s
'''

# Write the file
with open('app/main.py', 'w', encoding='utf-8', newline='\n') as f:
    f.write(MAIN_PY_CONTENT)

print("✅ Successfully recreated main.py")
print(f"File size: {len(MAIN_PY_CONTENT)} bytes")
print(f"Lines: {len(MAIN_PY_CONTENT.splitlines())}")
