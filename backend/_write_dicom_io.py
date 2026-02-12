with open(r'c:\Users\USER\Downloads\gowri-project\backend\app\services\dicom_io.py', 'w', encoding='utf-8') as f:
    f.write('''import os
import shutil
from typing import List, Set, Tuple, Dict, Optional

import pydicom
import SimpleITK as sitk

from app.utils.fs import copy_dicom_tree


def collect_series(path: str) -> List[List[str]]:
    """Recursively collect DICOM series across nested folders under path.

    Returns a list of file lists per discovered series.
    """
    series: List[List[str]] = []
    seen: Set[Tuple[str, str]] = set()  # (root, series_id)
    for root, dirs, files in os.walk(path):
        # Skip macOS metadata directories if any slipped through
        if os.path.basename(root) == '__MACOSX':
            continue
        reader = sitk.ImageSeriesReader()
        try:
            sids = reader.GetGDCMSeriesIDs(root)
        except Exception:
            continue
        for sid in sids or []:
            key = (root, sid)
            if key in seen:
                continue
            try:
                fnames = reader.GetGDCMSeriesFileNames(root, sid)
            except Exception:
                continue
            if fnames:
                seen.add(key)
                series.append(fnames)
    return series


def _pydicom_group_series(path: str, max_files: int = 5000) -> List[List[str]]:
    """Fallback series grouping using pydicom when GDCM/SimpleITK fails to discover series.

    Walks files under path, attempts to read minimal headers, groups by SeriesInstanceUID,
    and returns a list of file lists for each discovered series. Within each series, files
    are roughly ordered by InstanceNumber when available.
    """
    groups: Dict[str, List[Tuple[int, str]]] = {}
    count = 0
    for root, _, files in os.walk(path):
        for name in files:
            if count >= max_files:
                break
            fp = os.path.join(root, name)
            try:
                ds = pydicom.dcmread(fp, stop_before_pixels=True, force=True)
                suid: Optional[str] = getattr(ds, 'SeriesInstanceUID', None)
                if not suid:
                    continue
                inst_no = getattr(ds, 'InstanceNumber', None)
                try:
                    inst_no_int = int(inst_no) if inst_no is not None else 0
                except Exception:
                    inst_no_int = 0
                groups.setdefault(suid, []).append((inst_no_int, fp))
                count += 1
            except Exception:
                continue
    ordered: List[List[str]] = []
    for suid, items in groups.items():
        items.sort(key=lambda t: t[0])
        ordered.append([fp for _, fp in items])
    # Sort series by descending number of slices (pick largest first)
    ordered.sort(key=lambda lst: len(lst), reverse=True)
    return ordered


def anonymize_dir(path: str):
    for root, _, files in os.walk(path):
        for f in files:
            if not f.lower().endswith((".dcm", ".dicom")):
                continue
            fp = os.path.join(root, f)
            try:
                ds = pydicom.dcmread(fp, force=True)
                # Basic de-identification: remove common PHI tags
                for tag in [
                    (0x0010, 0x0010),  # PatientName
                    (0x0010, 0x0020),  # PatientID
                    (0x0010, 0x0030),  # PatientBirthDate
                    (0x0010, 0x0040),  # PatientSex
                    (0x0008, 0x0080),  # InstitutionName
                    (0x0008, 0x0081),  # InstitutionAddress
                    (0x0008, 0x0090),  # Referring Physician's Name
                    (0x0010, 0x1000),  # OtherPatientIDs
                    (0x0010, 0x1001),  # OtherPatientNames
                    (0x0010, 0x2160),  # EthnicGroup
                    (0x0010, 0x4000),  # PatientComments
                ]:
                    if tag in ds:
                        del ds[tag]
                ds.save_as(fp)
            except Exception:
                # Skip problematic files silently
                pass


def copy_dicom_series(src: str, dst: str):
    copy_dicom_tree(src, dst)


def read_volume_from_series_dir(path: str) -> sitk.Image:
    """Read a volume from the first DICOM series found under path (recursively).

    Uses SimpleITK/GDCM discovery first; if that fails, falls back to pydicom grouping by SeriesInstanceUID.
    """
    series = collect_series(path)
    if not series:
        # Fallback to pydicom-based grouping
        series = _pydicom_group_series(path)
    if not series:
        raise RuntimeError("No DICOM series found")
    files = series[0]
    reader = sitk.ImageSeriesReader()
    reader.SetFileNames(files)
    image = reader.Execute()
    # Reorient to RAI or keep as is; keep for simplicity
    return image
''')
print('dicom_io.py written successfully')
