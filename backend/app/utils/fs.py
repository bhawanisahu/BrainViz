import os
from fastapi import UploadFile
from app.core.config import settings
import shutil
import io
import zipfile
import errno
from pathlib import Path
from typing import Tuple


def ensure_storage():
    os.makedirs(settings.STORAGE_ROOT, exist_ok=True)
    os.makedirs(os.path.join(settings.STORAGE_ROOT, "studies"), exist_ok=True)


def study_dir(study_id: str) -> str:
    return os.path.join(settings.STORAGE_ROOT, "studies", study_id)


def dicom_dir(study_id: str) -> str:
    return os.path.join(study_dir(study_id), "dicom")


def derivatives_dir(study_id: str) -> str:
    dd = os.path.join(study_dir(study_id), "derivatives")
    os.makedirs(dd, exist_ok=True)
    return dd


def ensure_study_dirs(study_id: str, create: bool = True) -> Tuple[Path, Path, Path]:
    """
    Get study directory paths and optionally create them.
    
    Returns:
        Tuple of (study_dir, dicom_dir, derivatives_dir)
    """
    study_path = Path(settings.STORAGE_ROOT) / "studies" / study_id
    dicom_path = study_path / "dicom"
    deriv_path = study_path / "derivatives"
    
    if create:
        ensure_storage()
        study_path.mkdir(parents=True, exist_ok=True)
        dicom_path.mkdir(exist_ok=True)
        deriv_path.mkdir(exist_ok=True)
    
    return study_path, dicom_path, deriv_path


async def save_upload_to_dir(f: UploadFile, dest_dir: str):
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, f.filename)
    with open(dest, "wb") as out:
        while True:
            chunk = await f.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)


def copy_dicom_tree(src: str, dst: str):
    os.makedirs(dst, exist_ok=True)
    for root, _, files in os.walk(src):
        for name in files:
            if name.lower().endswith((".dcm", ".dicom")):
                s = os.path.join(root, name)
                d = os.path.join(dst, name)
                shutil.copy2(s, d)


def get_free_space_bytes(path: str) -> int:
    """Return free bytes on the drive that contains path."""
    try:
        usage = shutil.disk_usage(path)
        return int(usage.free)
    except Exception:
        return 0


def remove_study(study_id: str):
    """Best-effort cleanup of a study directory."""
    try:
        shutil.rmtree(study_dir(study_id), ignore_errors=True)
    except Exception:
        pass


def _is_safe_member(dest_root: str, member_path: str) -> bool:
    # prevent zip-slip; normalize and ensure within dest_root
    abs_dest = os.path.abspath(dest_root)
    target = os.path.abspath(os.path.join(dest_root, member_path))
    return target.startswith(abs_dest + os.sep)


def extract_zip_safely(zip_bytes: bytes, dest_dir: str):
    """Extract zip into dest_dir, skipping macOS metadata and ensuring directories exist.
    Protects against path traversal and ensures parent dirs are created. Skips files that
    would lead outside dest_dir or are metadata (e.g., __MACOSX/, '._' resource forks).
    """
    os.makedirs(dest_dir, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for zi in zf.infolist():
            name = zi.filename
            if not name or name.endswith('/'):
                # directory entry; ensure it exists
                if _is_safe_member(dest_dir, name):
                    try:
                        os.makedirs(os.path.join(dest_dir, name), exist_ok=True)
                    except OSError as e:
                        if e.errno == errno.ENOSPC:
                            raise
                        # Ignore other dir creation errors and continue
                        continue
                continue
            # Skip macOS metadata and resource forks
            parts = name.split('/')
            if any(p == '__MACOSX' for p in parts):
                continue
            if os.path.basename(name).startswith('._'):
                continue
            if not _is_safe_member(dest_dir, name):
                continue
            target_path = os.path.join(dest_dir, name)
            try:
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
            except OSError as e:
                if e.errno == errno.ENOSPC:
                    raise
                continue
            try:
                with zf.open(zi, 'r') as src, open(target_path, 'wb') as dst:
                    shutil.copyfileobj(src, dst)
            except Exception:
                # Skip problematic file entries but continue extraction
                continue
