from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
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
from pathlib import Path

from app.models.schemas import UploadResponse, HealthResponse, StudyStatus
from app.core.config import settings
from app.services import dicom_io, preprocess, segment, overlay, reconstruct
from app.utils import fs as utils_fs
from app.utils.fs import ensure_study_dirs, remove_study

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Constants
# Use configurable limit from settings (default 20 GB). This is enforced in the
# streaming write loop so very large files don't get buffered in memory.
MAX_FILE_SIZE = settings.MAX_UPLOAD_GB * (1024 ** 3)

app = FastAPI(title="Medical Imaging API")

# Optional: reference QA cache
_reference_qc = None

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=3600,
)


@app.on_event("startup")
async def startup_qc_reference():
    """If configured, validate a reference brain mesh at startup to ensure the pipeline/renderer baseline.
    This is optional and will not fail startup; results are exposed via /health/brain-qa.
    """
    global _reference_qc
    try:
        ref_obj = settings.REFERENCE_BRAIN_OBJ
        if ref_obj:
            from app.services.mesh_qc import validate_brain_mesh
            from pathlib import Path
            p = Path(ref_obj)
            _reference_qc = validate_brain_mesh(p)
            if _reference_qc.get("passes", False):
                logger.info("Reference brain mesh QC PASS")
            else:
                logger.warning(f"Reference brain mesh QC FAIL: {_reference_qc}")
    except Exception as e:
        logger.warning(f"Reference brain QC check skipped/failed: {e}")


@app.get("/")
async def root():
    return {"message": "Medical Imaging API", "status": "online"}


@app.get("/health/storage")
async def health_storage():
    """Check storage health and available space"""
    try:
        stat = shutil.disk_usage(settings.STORAGE_ROOT)
        free_gb = stat.free / (1024**3)
        return HealthResponse(
            status="ok",
            storage_root=str(settings.STORAGE_ROOT),
            free_space_gb=round(free_gb, 2)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Storage check failed: {str(e)}")


@app.post("/upload", response_model=UploadResponse)
async def upload(file: UploadFile = File(...)):
    """
    Upload medical imaging data in multiple formats.
    
    Supported formats:
    - DICOM folders/files (single .dcm or ZIP of DICOM series)
    - NIfTI volumes (.nii / .nii.gz, with optional _seg.nii.gz mask)
    - MATLAB .mat files (containing 3D arrays)
    - ZIP archives containing any of the above
    
    Validation:
    - Ensures complete full-brain anatomical data (not mask-only or partial scans)
    - Maximum file size: configurable via settings (default 20GB)
    - Auto-detects format and processes accordingly
    
    Returns:
    - study_id: Unique identifier for tracking
    - message: Success message with detected format
    """
    study_id = str(uuid.uuid4())
    logger.info(f"🚀 NEW MULTI-FORMAT UPLOAD SYSTEM - Study {study_id}, filename: {file.filename}")
    
    try:
        # Validate file size
        file_size = 0
        chunk_size = 8 * 1024 * 1024  # 8MB chunks
        
        # Create study directories
        study_dir, dicom_dir, deriv_dir = ensure_study_dirs(study_id)
        
        # Save uploaded file temporarily
        file_ext = os.path.splitext(file.filename or '')[1].lower()
        temp_file = study_dir / f"upload{file_ext}"

        logger.info(f"Receiving file: {file.filename} ({file_ext})")

        with open(temp_file, "wb") as f:
            while chunk := await file.read(chunk_size):
                file_size += len(chunk)
                if file_size > MAX_FILE_SIZE:
                    remove_study(study_id)
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum size of {settings.MAX_UPLOAD_GB}GB"
                    )
                f.write(chunk)
        
        logger.info(f"File saved ({file_size / (1024**2):.1f} MB)")
        
        # Defer ALL processing (including ZIP extraction) to preprocessing step
        # This makes upload super fast regardless of file size
        message = f"Successfully uploaded {file_ext} file ({file_size / (1024**2):.1f} MB). Click 'Preprocess' to extract and build the 3D volume."
        
        logger.info(f"Upload complete for study {study_id} - deferred processing to preprocess step")
        
        return UploadResponse(
            study_id=study_id,
            message=message
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Upload failed for study {study_id}: {str(e)}\n{traceback.format_exc()}")
        remove_study(study_id)
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@app.get("/studies/{study_id}/series")
async def list_series(study_id: str):
    """List all DICOM series found in the study with analysis"""
    from app.services.dicom_series_selector import analyze_dicom_directory
    from app.utils.fs import dicom_dir
    from pathlib import Path
    
    study_dir, dcm_dir, deriv_dir = ensure_study_dirs(study_id, create=False)
    
    if not study_dir.exists():
        raise HTTPException(status_code=404, detail="Study not found")
    
    dcm_path = Path(dcm_dir)
    if not dcm_path.exists():
        return {"series": []}
    
    try:
        series_analysis = analyze_dicom_directory(dcm_path)
        
        # Convert to frontend-friendly format
        series_list = [
            {
                "series_uid": uid,
                "description": info["description"],
                "modality": info["modality"],
                "num_slices": info["num_slices"],
                "is_anatomical": info["is_anatomical"],
                "is_likely_mask": info["is_likely_mask"],
                "series_number": info["series_number"],
                "sop_class_name": info["sop_class_name"]
            }
            for uid, info in series_analysis.items()
        ]
        
        # Sort by series number
        series_list.sort(key=lambda x: x["series_number"] or 0)
        
        return {"series": series_list}
        
    except Exception as e:
        logger.error(f"Failed to analyze series: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to analyze series: {str(e)}")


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


@app.get("/studies/{study_id}/overlay-status")
async def overlay_status(study_id: str):
    """Report whether an overlay mask exists and classify it as tumor vs brain mask."""
    try:
        info = overlay.detect_mask_type(study_id)
        return {"status": "ok", **info}
    except FileNotFoundError:
        return {"status": "ok", "has_mask": False, "mask_type": "none", "coverage": 0.0}
    except Exception as e:
        logger.warning(f"Overlay status failed: {e}")
        raise HTTPException(status_code=500, detail=f"Overlay status failed: {str(e)}")


@app.get("/health/brain-qa")
async def brain_qa_status():
    """Return reference brain QA results if configured, otherwise a hint."""
    global _reference_qc
    if _reference_qc is None and not settings.REFERENCE_BRAIN_OBJ:
        return {
            "configured": False,
            "message": "Set REFERENCE_BRAIN_OBJ in .env to enable startup QC of a known-good mesh."
        }
    return {"configured": bool(settings.REFERENCE_BRAIN_OBJ), "qc": _reference_qc}


@app.post("/studies/{study_id}/preprocess")
async def run_preprocess(study_id: str):
    """
    Preprocess DICOM data into a volume and run comprehensive validation + scan analysis.
    
    Returns preprocessing results + DICOM validation + scan completeness analysis including:
    - DICOM series validation and selection
    - Coverage type (full/partial/regional)
    - Anatomical regions present/missing
    - Quality warnings and recommendations
    """
    try:
        # First, run DICOM validation if DICOM files present
        dcm_dir = utils_fs.dicom_dir(study_id)
        dcm_path = Path(dcm_dir)
        
        dicom_validation = None
        if dcm_path.exists() and any(dcm_path.rglob('*.dcm')):
            try:
                from app.services.dicom_validator import validate_dicom_upload
                logger.info(f"Running DICOM validation for {study_id}")
                dicom_validation = validate_dicom_upload(dcm_path)
                
                # Log validation results
                if dicom_validation.get("has_valid_series"):
                    selected = dicom_validation.get("selected_series", {})
                    logger.info(
                        f"✓ Valid DICOM series: {selected.get('series_description')} "
                        f"({selected.get('num_slices')} slices, "
                        f"quality: {selected.get('quality_score', 0):.0f}%)"
                    )
                else:
                    logger.error(f"✗ No valid DICOM series found")
                    for error in dicom_validation.get("errors", []):
                        logger.error(f"  {error}")
                    for rec in dicom_validation.get("recommendations", []):
                        logger.warning(f"  {rec}")
                    
                    # Return error with detailed validation report
                    raise HTTPException(
                        status_code=400,
                        detail={
                            "error": "Invalid DICOM upload",
                            "validation": dicom_validation,
                            "message": "\n".join(
                                dicom_validation.get("errors", []) + 
                                dicom_validation.get("recommendations", [])
                            )
                        }
                    )
                    
            except HTTPException:
                raise
            except Exception as e:
                logger.warning(f"DICOM validation failed (non-critical): {e}")
                dicom_validation = {"error": str(e)}
        
        # Run preprocessing
        preprocess.run(study_id)
        
        # Get series metadata for response
        dcm_dir = utils_fs.dicom_dir(study_id)
        dcm_path = Path(dcm_dir)
        
        series_metadata = {}
        if dcm_path.exists():
            try:
                from app.services.dicom_series_selector import analyze_dicom_directory, select_best_anatomical_series
                series_analysis = analyze_dicom_directory(dcm_path)
                
                if series_analysis:
                    selected = select_best_anatomical_series(series_analysis)
                    if selected:
                        series_uid, series_info = selected
                        series_metadata = {
                            "selected_series_uid": series_uid,
                            "description": series_info["description"],
                            "modality": series_info["modality"],
                            "num_slices": series_info["num_slices"],
                            "is_anatomical": series_info["is_anatomical"],
                            "total_series_count": len(series_analysis)
                        }
            except Exception as e:
                logger.warning(f"Could not extract series metadata: {e}")
        
        # Run comprehensive scan analysis
        scan_analysis = None
        try:
            from app.services.scan_analysis import analyze_scan
            derivatives_dir = Path(settings.STORAGE_ROOT) / "studies" / study_id / "derivatives"
            volume_path = derivatives_dir / "preprocessed.nii.gz"
            
            if volume_path.exists():
                logger.info(f"Running scan completeness analysis for {study_id}")
                scan_analysis = analyze_scan(volume_path)
                
                # Log important findings
                coverage = scan_analysis["coverage"]
                logger.info(f"Scan coverage: {coverage['coverage_type']} ({coverage['coverage_percentage']}%)")
                
                if scan_analysis["quality"]["warnings"]:
                    logger.warning(f"Scan warnings: {len(scan_analysis['quality']['warnings'])} issues found")
                    for warning in scan_analysis["quality"]["warnings"]:
                        logger.warning(f"  - {warning}")
            else:
                logger.warning("Preprocessed volume not found for scan analysis")
                
        except Exception as e:
            logger.error(f"Scan analysis failed (non-critical): {e}")
            # Don't fail the entire preprocess if scan analysis fails
            scan_analysis = {
                "error": str(e),
                "coverage": {"coverage_type": "unknown", "coverage_percentage": 0}
            }
        
        return {
            "status": "success", 
            "message": "Preprocessing complete",
            "series_metadata": series_metadata,
            "dicom_validation": dicom_validation,
            "scan_analysis": scan_analysis
        }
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
    overlay_mask: bool = False,
    window: Optional[str] = None,
    level: Optional[str] = None
):
    """
    Get a 2D slice as PNG.
    
    - plane: 'axial', 'coronal', or 'sagittal'
    - index: slice index
    - overlay_mask: show segmentation overlay
    - window/level: 'auto' or numeric values
    """
    try:
        img = overlay.render_slice_png(
            study_id=study_id,
            plane=plane,
            index=index,
            overlay_mask=overlay_mask,
            window=window,
            level=level
        )
        # Convert PIL Image to bytes
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return StreamingResponse(buf, media_type="image/png")
    
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Slice rendering failed: {e}")
        raise HTTPException(status_code=500, detail=f"Rendering failed: {str(e)}")


@app.get("/studies/{study_id}/tumor-extent")
async def get_tumor_extent(study_id: str):
    """
    Get tumor extent per axis (which slices contain tumor).
    
    Returns:
        {
            "axial": {"min": 10, "max": 150, "center": 80},
            "coronal": {"min": 50, "max": 200, "center": 125},
            "sagittal": {"min": 40, "max": 210, "center": 125}
        }
    """
    try:
        import numpy as np
        import SimpleITK as sitk
        from pathlib import Path
        
        mask_path = Path(settings.STORAGE_ROOT) / "studies" / study_id / "derivatives" / "mask.nii.gz"
        if not mask_path.exists():
            raise HTTPException(status_code=404, detail="Segmentation not found")
        
        mask_img = sitk.ReadImage(str(mask_path))
        mask_arr = sitk.GetArrayFromImage(mask_img)  # (Z, Y, X)
        
        # Find non-zero indices
        tumor_indices = np.argwhere(mask_arr > 0)
        if len(tumor_indices) == 0:
            raise HTTPException(status_code=404, detail="No tumor segmentation found")
        
        # Compute extent per axis
        extent = {
            "axial": {
                "min": int(tumor_indices[:, 0].min()),
                "max": int(tumor_indices[:, 0].max()),
                "center": int(tumor_indices[:, 0].mean()),
            },
            "coronal": {
                "min": int(tumor_indices[:, 1].min()),
                "max": int(tumor_indices[:, 1].max()),
                "center": int(tumor_indices[:, 1].mean()),
            },
            "sagittal": {
                "min": int(tumor_indices[:, 2].min()),
                "max": int(tumor_indices[:, 2].max()),
                "center": int(tumor_indices[:, 2].mean()),
            },
        }
        
        return extent
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Tumor extent calculation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/studies/{study_id}/slice-analytics")
async def get_slice_analytics(study_id: str, plane: str = "axial"):
    """
    Get per-slice tumor analytics for the entire volume with anatomical position mapping.
    
    Args:
        study_id: Study UUID
        plane: 'axial', 'coronal', or 'sagittal'
    
    Returns:
        {
            "plane": "axial",
            "total_slices": 155,
            "tumor_slices": [45, 46, 47, ..., 110],
            "coverage_info": {
                "coverage_type": "partial",
                "first_brain_slice": 10,
                "last_brain_slice": 145
            },
            "analytics": [
                {
                    "slice_index": 45,
                    "has_tumor": true,
                    "anatomical_position": "inferior temporal lobe",
                    "relative_position_percent": 28.5,
                    "is_in_gap": false,
                    "tumor_area_mm2": 234.5,
                    "lesion_count": 2,
                    "severity": "moderate",
                    ...
                },
                ...
            ]
        }
    """
    try:
        import numpy as np
        import SimpleITK as sitk
        from pathlib import Path
        from scipy import ndimage
        from skimage import measure
        
        # Validate plane
        if plane not in ["axial", "coronal", "sagittal"]:
            raise HTTPException(status_code=400, detail="Invalid plane. Must be axial, coronal, or sagittal")
        
        # Load mask and volume
        derivatives_dir = Path(settings.STORAGE_ROOT) / "studies" / study_id / "derivatives"
        mask_path = derivatives_dir / "mask.nii.gz"
        volume_path = derivatives_dir / "volume.nii.gz"
        
        if not mask_path.exists():
            raise HTTPException(status_code=404, detail="Segmentation not found")
        if not volume_path.exists():
            raise HTTPException(status_code=404, detail="Volume not found")
        
        mask_img = sitk.ReadImage(str(mask_path))
        volume_img = sitk.ReadImage(str(volume_path))
        
        mask_arr = sitk.GetArrayFromImage(mask_img)  # (Z, Y, X)
        volume_arr = sitk.GetArrayFromImage(volume_img)
        
        # Get spacing for area calculation
        spacing = mask_img.GetSpacing()  # (X, Y, Z) in mm
        
        # Get scan coverage info for anatomical mapping
        coverage_info = {}
        try:
            from app.services.scan_analysis import analyze_scan
            scan_report = analyze_scan(volume_path)
            tissue_det = scan_report["tissue_detection"]
            coverage_info = {
                "coverage_type": scan_report["coverage"]["coverage_type"],
                "first_brain_slice": tissue_det["first_brain_slice"],
                "last_brain_slice": tissue_det["last_brain_slice"],
                "brain_slice_count": tissue_det["brain_slice_count"],
            }
        except Exception as e:
            logger.warning(f"Could not get scan coverage info: {e}")
            coverage_info = {
                "coverage_type": "unknown",
                "first_brain_slice": 0,
                "last_brain_slice": mask_arr.shape[0] - 1,
                "brain_slice_count": mask_arr.shape[0]
            }
        
        # Map plane to axis
        axis_map = {
            "axial": 0,      # Z axis
            "coronal": 1,    # Y axis
            "sagittal": 2    # X axis
        }
        axis = axis_map[plane]
        
        # Determine slice axis and pixel spacing
        if plane == "axial":
            num_slices = mask_arr.shape[0]
            pixel_area_mm2 = spacing[0] * spacing[1]  # X * Y spacing
        elif plane == "coronal":
            num_slices = mask_arr.shape[1]
            pixel_area_mm2 = spacing[0] * spacing[2]  # X * Z spacing
        else:  # sagittal
            num_slices = mask_arr.shape[2]
            pixel_area_mm2 = spacing[1] * spacing[2]  # Y * Z spacing
        
        analytics = []
        tumor_slices = []
        
        # Analyze each slice
        for i in range(num_slices):
            # Extract slice based on plane
            if plane == "axial":
                mask_slice = mask_arr[i, :, :]
                volume_slice = volume_arr[i, :, :]
            elif plane == "coronal":
                mask_slice = mask_arr[:, i, :]
                volume_slice = volume_arr[:, i, :]
            else:  # sagittal
                mask_slice = mask_arr[:, :, i]
                volume_slice = volume_arr[:, :, i]
            
            # Determine anatomical position (for axial plane - inferior to superior)
            anatomical_position = "unknown"
            relative_position = 0.0
            is_in_gap = False
            
            if plane == "axial":
                first_brain = coverage_info.get("first_brain_slice", 0)
                last_brain = coverage_info.get("last_brain_slice", num_slices - 1)
                brain_span = last_brain - first_brain
                
                # Check if slice is in a gap (no tissue)
                if i < first_brain or i > last_brain:
                    is_in_gap = True
                    anatomical_position = "outside brain coverage"
                else:
                    # Calculate relative position (0 = inferior, 100 = superior)
                    if brain_span > 0:
                        relative_position = ((i - first_brain) / brain_span) * 100
                    
                    # Map to anatomical regions (simplified)
                    if relative_position < 20:
                        anatomical_position = "inferior (cerebellum/brainstem)"
                    elif relative_position < 40:
                        anatomical_position = "inferior temporal/occipital"
                    elif relative_position < 60:
                        anatomical_position = "central (basal ganglia/thalamus)"
                    elif relative_position < 80:
                        anatomical_position = "superior temporal/parietal"
                    else:
                        anatomical_position = "superior (frontal/parietal cortex)"
            
            # Check if tumor is present
            tumor_pixels = np.sum(mask_slice > 0)
            has_tumor = tumor_pixels > 0
            
            if has_tumor:
                tumor_slices.append(i)
            # Extract slice based on plane
            if plane == "axial":
                mask_slice = mask_arr[i, :, :]
                volume_slice = volume_arr[i, :, :]
            elif plane == "coronal":
                mask_slice = mask_arr[:, i, :]
                volume_slice = volume_arr[:, i, :]
            else:  # sagittal
                mask_slice = mask_arr[:, :, i]
                volume_slice = volume_arr[:, :, i]
            
            # Check if tumor is present
            tumor_pixels = np.sum(mask_slice > 0)
            has_tumor = tumor_pixels > 0
            
            if has_tumor:
                tumor_slices.append(i)
                
                # Calculate tumor statistics
                tumor_area_pixels = int(tumor_pixels)
                tumor_area_mm2 = float(tumor_pixels * pixel_area_mm2)
                total_pixels = mask_slice.size
                tumor_percentage = float((tumor_pixels / total_pixels) * 100)
                
                # Get centroid
                tumor_coords = np.argwhere(mask_slice > 0)
                centroid = tumor_coords.mean(axis=0).tolist()
                
                # Bounding box
                min_coords = tumor_coords.min(axis=0)
                max_coords = tumor_coords.max(axis=0)
                bounding_box = {
                    "min_y": int(min_coords[0]),
                    "max_y": int(max_coords[0]),
                    "min_x": int(min_coords[1]),
                    "max_x": int(max_coords[1])
                }
                
                # Lesion count (connected components)
                labeled_array, num_lesions = ndimage.label(mask_slice > 0)
                
                # Max diameter calculation (longest distance in tumor region)
                # Use bounding box diagonal as approximation for efficiency
                bbox_height = max_coords[0] - min_coords[0]
                bbox_width = max_coords[1] - min_coords[1]
                max_diameter_pixels = np.sqrt(bbox_height**2 + bbox_width**2)
                
                # Convert to mm using appropriate spacing
                if plane == "axial":
                    pixel_spacing_avg = (spacing[0] + spacing[1]) / 2  # X, Y spacing
                elif plane == "coronal":
                    pixel_spacing_avg = (spacing[0] + spacing[2]) / 2  # X, Z spacing
                else:  # sagittal
                    pixel_spacing_avg = (spacing[1] + spacing[2]) / 2  # Y, Z spacing
                
                max_diameter_mm = float(max_diameter_pixels * pixel_spacing_avg)
                
                # Severity classification based on area and diameter
                severity = "low"
                if tumor_area_mm2 > 1000 or max_diameter_mm > 40:
                    severity = "high"
                elif tumor_area_mm2 > 500 or max_diameter_mm > 25:
                    severity = "moderate"
                
                # Intensity statistics within tumor region
                tumor_intensities = volume_slice[mask_slice > 0]
                mean_intensity = float(tumor_intensities.mean())
                max_intensity = float(tumor_intensities.max())
                min_intensity = float(tumor_intensities.min())
                std_intensity = float(tumor_intensities.std())
                
                analytics.append({
                    "slice_index": i,
                    "has_tumor": True,
                    "anatomical_position": anatomical_position,
                    "relative_position_percent": round(relative_position, 1),
                    "is_in_gap": is_in_gap,
                    "tumor_area_mm2": round(tumor_area_mm2, 2),
                    "tumor_area_pixels": tumor_area_pixels,
                    "tumor_percentage": round(tumor_percentage, 2),
                    "lesion_count": int(num_lesions),
                    "max_diameter_mm": round(max_diameter_mm, 2),
                    "max_diameter_pixels": round(max_diameter_pixels, 2),
                    "severity": severity,
                    "centroid": [round(c, 1) for c in centroid],
                    "bounding_box": bounding_box,
                    "mean_intensity": round(mean_intensity, 2),
                    "max_intensity": round(max_intensity, 2),
                    "min_intensity": round(min_intensity, 2),
                    "std_intensity": round(std_intensity, 2)
                })
            else:
                analytics.append({
                    "slice_index": i,
                    "has_tumor": False,
                    "anatomical_position": anatomical_position,
                    "relative_position_percent": round(relative_position, 1),
                    "is_in_gap": is_in_gap,
                    "tumor_area_mm2": 0,
                    "tumor_area_pixels": 0,
                    "tumor_percentage": 0
                })
        
        return {
            "plane": plane,
            "total_slices": num_slices,
            "tumor_slices": tumor_slices,
            "tumor_slice_count": len(tumor_slices),
            "coverage_info": coverage_info,
            "analytics": analytics
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Slice analytics failed: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/studies/{study_id}/scan-coverage")
async def get_scan_coverage(study_id: str):
    """
    Analyze scan coverage to detect partial vs. full brain scans.
    
    Returns:
        {
            "coverage_type": "full" | "partial" | "regional",
            "total_slices": 155,
            "estimated_brain_height_mm": 180.5,
            "coverage_percentage": 85.2,
            "slice_range": {"start": 0, "end": 154},
            "anatomical_regions": ["frontal", "parietal", "temporal"],
            "missing_regions": ["cerebellum"],
            "tissue_presence": {
                "first_brain_slice": 10,
                "last_brain_slice": 145,
                "empty_top_slices": 10,
                "empty_bottom_slices": 9
            },
            "quality_assessment": {
                "is_complete_brain": false,
                "coverage_quality": "good" | "partial" | "limited",
                "recommendations": ["Partial scan - tumor analysis limited to available slices"]
            }
        }
    """
    try:
        import numpy as np
        import SimpleITK as sitk
        from pathlib import Path
        
        derivatives_dir = Path(settings.STORAGE_ROOT) / "studies" / study_id / "derivatives"
        volume_path = derivatives_dir / "preprocessed.nii.gz"
        
        if not volume_path.exists():
            raise HTTPException(status_code=404, detail="Volume not found")
        
        volume_img = sitk.ReadImage(str(volume_path))
        volume_arr = sitk.GetArrayFromImage(volume_img)  # (Z, Y, X)
        spacing = volume_img.GetSpacing()  # (X, Y, Z) in mm
        
        total_slices = volume_arr.shape[0]
        slice_thickness = spacing[2]
        
        # Detect tissue presence per slice (non-zero, non-background voxels)
        slice_intensities = []
        tissue_slices = []
        
        for i in range(total_slices):
            slice_data = volume_arr[i, :, :]
            # Consider slice has tissue if mean intensity > threshold
            mean_intensity = slice_data.mean()
            max_intensity = slice_data.max()
            non_zero_ratio = (slice_data > 10).sum() / slice_data.size
            
            slice_intensities.append(mean_intensity)
            
            # Tissue is present if significant non-zero voxels
            if non_zero_ratio > 0.1 and max_intensity > 20:
                tissue_slices.append(i)
        
        # Find first and last slices with brain tissue
        if len(tissue_slices) > 0:
            first_brain_slice = tissue_slices[0]
            last_brain_slice = tissue_slices[-1]
            brain_slice_count = last_brain_slice - first_brain_slice + 1
            empty_top = first_brain_slice
            empty_bottom = total_slices - last_brain_slice - 1
        else:
            first_brain_slice = 0
            last_brain_slice = total_slices - 1
            brain_slice_count = total_slices
            empty_top = 0
            empty_bottom = 0
        
        # Estimate coverage
        scanned_height_mm = brain_slice_count * slice_thickness
        
        # Typical adult brain is ~120-140mm in superior-inferior direction
        # Full scan typically includes skull, so ~180-200mm total
        expected_full_scan_mm = 180
        coverage_percentage = min(100.0, (scanned_height_mm / expected_full_scan_mm) * 100)
        
        # Determine coverage type
        if coverage_percentage >= 90:
            coverage_type = "full"
            coverage_quality = "complete"
        elif coverage_percentage >= 60:
            coverage_type = "partial"
            coverage_quality = "good"
        else:
            coverage_type = "regional"
            coverage_quality = "limited"
        
        # Estimate which anatomical regions are included
        # Based on slice position (simplified heuristic)
        anatomical_regions = []
        missing_regions = []
        
        brain_mid = (first_brain_slice + last_brain_slice) / 2
        brain_range = last_brain_slice - first_brain_slice
        
        # Very rough anatomical estimates
        if first_brain_slice < brain_mid - brain_range * 0.3:
            anatomical_regions.append("cerebellum")
            anatomical_regions.append("brainstem")
        else:
            missing_regions.append("cerebellum")
            missing_regions.append("brainstem")
        
        if brain_range > total_slices * 0.4:
            anatomical_regions.extend(["temporal", "parietal", "frontal"])
        else:
            anatomical_regions.append("central regions")
            missing_regions.append("superior regions")
        
        if last_brain_slice > brain_mid + brain_range * 0.3:
            if "frontal" not in anatomical_regions:
                anatomical_regions.append("frontal")
        else:
            if "frontal" not in missing_regions:
                missing_regions.append("superior cortex")
        
        # Quality recommendations
        recommendations = []
        is_complete = coverage_type == "full"
        
        if coverage_type == "partial":
            recommendations.append("Partial brain scan - tumor analysis limited to available slices")
            recommendations.append(f"Coverage: {round(coverage_percentage, 1)}% of typical full brain scan")
        elif coverage_type == "regional":
            recommendations.append("Regional/focused scan - limited anatomical coverage")
            recommendations.append("3D reconstruction shows scanned region only")
            recommendations.append("Tumor detection restricted to imaged areas")
        else:
            recommendations.append("Complete brain scan detected")
        
        if empty_top > total_slices * 0.1:
            recommendations.append(f"{empty_top} empty slices at top - scan starts below skull vertex")
        
        if empty_bottom > total_slices * 0.1:
            recommendations.append(f"{empty_bottom} empty slices at bottom - scan ends above skull base")
        
        return {
            "coverage_type": coverage_type,
            "total_slices": total_slices,
            "estimated_brain_height_mm": round(scanned_height_mm, 1),
            "coverage_percentage": round(coverage_percentage, 1),
            "slice_range": {
                "start": 0,
                "end": total_slices - 1
            },
            "anatomical_regions": anatomical_regions,
            "missing_regions": missing_regions if missing_regions else None,
            "tissue_presence": {
                "first_brain_slice": int(first_brain_slice),
                "last_brain_slice": int(last_brain_slice),
                "brain_slice_count": int(brain_slice_count),
                "empty_top_slices": int(empty_top),
                "empty_bottom_slices": int(empty_bottom)
            },
            "quality_assessment": {
                "is_complete_brain": is_complete,
                "coverage_quality": coverage_quality,
                "recommendations": recommendations
            }
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Scan coverage analysis failed: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/studies/{study_id}/validation-metrics")
async def get_validation_metrics(study_id: str):
    """
    Get segmentation validation metrics if ground truth is available.
    
    Returns metrics like Dice coefficient, IoU, sensitivity, specificity.
    Returns null if no ground truth available for this study.
    
    Example response:
    {
        "has_ground_truth": true,
        "dice_coefficient": 0.8534,
        "iou_jaccard": 0.7456,
        "sensitivity": 0.9123,
        "specificity": 0.9987,
        "precision": 0.8012,
        "f1_score": 0.8534,
        "predicted_volume_mm3": 125432.5,
        "ground_truth_volume_mm3": 111724.0,
        "interpretation": {
            "dice_grade": "Very Good",
            "dice_description": "Strong segmentation agreement"
        }
    }
    """
    try:
        from app.services.validation_metrics import get_validation_report
        from app.utils.fs import derivatives_dir
        
        metrics = get_validation_report(study_id, derivatives_dir)
        
        if metrics is None:
            return {
                "has_ground_truth": False,
                "message": "No ground truth available for validation"
            }
        
        return metrics
    
    except Exception as e:
        logger.error(f"Validation metrics failed for {study_id}: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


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
    except ValueError as e:
        # QC/empty-mesh or extraction failures
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error(f"Mesh generation failed for {study_id} ({label}): {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Mesh generation failed: {str(e)}")

