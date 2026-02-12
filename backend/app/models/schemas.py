from pydantic import BaseModel
from typing import Optional

class StudyInfo(BaseModel):
    study_id: str
    has_dicom: bool
    has_volume: bool
    has_mask: bool
    has_mesh: bool
    note: Optional[str] = None

class UploadResponse(BaseModel):
    study_id: str
    message: str

class HealthResponse(BaseModel):
    status: str
    storage_root: str
    free_space_gb: float

class StudyStatus(BaseModel):
    study_id: str
    has_dicom: bool
    has_volume: bool
    has_mask: bool
    has_mesh: bool
    dicom_series_count: Optional[int] = None
    volume_shape: Optional[tuple] = None
    note: Optional[str] = None
