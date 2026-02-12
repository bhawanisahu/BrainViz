"""
DICOM Series Selection and Validation
Ensures we load anatomical MRI volumes, not masks/overlays/fragments
"""

import pydicom
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from collections import defaultdict
import logging

logger = logging.getLogger(__name__)


def analyze_dicom_directory(dicom_dir: Path) -> Dict[str, Dict]:
    """
    Analyze a DICOM directory and return detailed information about all series.
    
    Returns:
        Dict mapping SeriesInstanceUID to series metadata:
        {
            'series_uid': {
                'description': str,
                'modality': str,
                'num_slices': int,
                'sop_class_uid': str,
                'sop_class_name': str,
                'files': List[Path],
                'is_anatomical': bool,
                'is_image': bool,
                'patient_position': Optional[str],
                'series_number': Optional[int]
            }
        }
    """
    series_map = defaultdict(lambda: {
        'files': [],
        'modality': None,
        'description': None,
        'sop_class_uid': None,
        'series_number': None,
        'patient_position': None
    })
    
    # Known SOPClassUIDs for MR Image Storage
    MR_IMAGE_STORAGE = '1.2.840.10008.5.1.4.1.1.4'
    CT_IMAGE_STORAGE = '1.2.840.10008.5.1.4.1.1.2'
    ANATOMICAL_SOP_CLASSES = {MR_IMAGE_STORAGE, CT_IMAGE_STORAGE}
    
    # Scan all DICOM files
    dcm_files = list(dicom_dir.rglob("*.dcm")) + list(dicom_dir.rglob("*.DCM"))
    
    logger.info(f"Analyzing {len(dcm_files)} DICOM files in {dicom_dir}")
    
    for dcm_file in dcm_files:
        try:
            ds = pydicom.dcmread(str(dcm_file), stop_before_pixels=True)
            
            series_uid = getattr(ds, 'SeriesInstanceUID', None)
            if not series_uid:
                continue
            
            series_info = series_map[series_uid]
            series_info['files'].append(dcm_file)
            
            # Collect metadata (only once per series)
            if series_info['modality'] is None:
                series_info['modality'] = getattr(ds, 'Modality', 'Unknown')
                series_info['description'] = getattr(ds, 'SeriesDescription', 'No Description')
                series_info['sop_class_uid'] = getattr(ds, 'SOPClassUID', None)
                series_info['series_number'] = getattr(ds, 'SeriesNumber', None)
                series_info['patient_position'] = getattr(ds, 'PatientPosition', None)
                
        except Exception as e:
            logger.warning(f"Failed to read {dcm_file}: {e}")
            continue
    
    # Build result with analysis
    result = {}
    for series_uid, info in series_map.items():
        num_slices = len(info['files'])
        sop_class = info['sop_class_uid']
        
        # Determine if this is an anatomical image series
        is_image = sop_class in ANATOMICAL_SOP_CLASSES
        description_lower = (info['description'] or '').lower()
        
        # STRICT: Reject FLAIR, masks, segmentations, ROIs
        is_likely_mask = any(keyword in description_lower for keyword in [
            'mask', 'seg', 'roi', 'contour', 'label', 'overlay'
        ])
        
        is_flair = 'flair' in description_lower
        
        # Prefer T1/T2 anatomical sequences (REJECT FLAIR for anatomical mesh)
        is_t1_or_t2 = any(keyword in description_lower for keyword in [
            't1', 't2', 'mprage', 'spgr', 'fspgr', 'bravo', 'cube', 'space', 'tse', 'fse'
        ])
        
        # Full brain coverage: require 50+ slices minimum (100+ ideal for T1 3D)
        # Anatomical T1 3D sequences typically have 150-250 slices
        has_full_coverage = num_slices >= 50
        
        is_anatomical = (
            is_image and 
            has_full_coverage and
            info['modality'] in ['MR', 'CT'] and
            not is_likely_mask and
            not is_flair  # REJECT FLAIR for mesh extraction
        )
        
        # Boost score for T1/T2 keywords
        anatomical_confidence = 'high' if is_t1_or_t2 else 'medium' if is_anatomical else 'low'
        
        sop_class_names = {
            MR_IMAGE_STORAGE: 'MR Image Storage',
            CT_IMAGE_STORAGE: 'CT Image Storage',
        }
        
        result[series_uid] = {
            'description': info['description'],
            'modality': info['modality'],
            'num_slices': num_slices,
            'sop_class_uid': sop_class,
            'sop_class_name': sop_class_names.get(sop_class, sop_class or 'Unknown'),
            'files': sorted(info['files']),  # Will sort by slice position later
            'is_anatomical': is_anatomical,
            'is_image': is_image,
            'is_t1_or_t2': is_t1_or_t2,
            'is_flair': is_flair,
            'anatomical_confidence': anatomical_confidence,
            'patient_position': info['patient_position'],
            'series_number': info['series_number'],
            'is_likely_mask': is_likely_mask
        }
    
    return result


def select_best_anatomical_series(series_analysis: Dict[str, Dict]) -> Optional[Tuple[str, Dict]]:
    """
    Automatically select the best anatomical MRI/CT series from analysis.
    
    STRICT CRITERIA for brain mesh extraction:
    - Must be T1/T2 anatomical (NOT FLAIR)
    - Minimum 50 slices (ideally 100+ for full 3D brain)
    - Not a mask/segmentation/ROI
    
    Priority:
    1. High-confidence anatomical (T1/T2 keywords)
    2. Most slices (prefer 3D acquisitions with 100+ slices)
    3. Highest series number (usually latest/best acquisition)
    
    Returns:
        (series_uid, series_info) or None if no suitable series found
    """
    # STRICT: Only accept high-confidence anatomical series
    anatomical_series = [
        (uid, info) for uid, info in series_analysis.items()
        if (info['is_anatomical'] and 
            not info['is_likely_mask'] and
            not info.get('is_flair', False) and
            info.get('anatomical_confidence') == 'high')
    ]
    
    if not anatomical_series:
        # Fallback: Medium confidence (has full coverage but no T1/T2 keywords)
        logger.warning("No high-confidence T1/T2 series found, trying medium confidence...")
        anatomical_series = [
            (uid, info) for uid, info in series_analysis.items()
            if (info['is_anatomical'] and 
                not info['is_likely_mask'] and
                not info.get('is_flair', False))
        ]
    
    if not anatomical_series:
        logger.error("No suitable anatomical series found (need T1/T2 with 50+ slices)")
        return None
    
    # Sort by: T1/T2 confidence, most slices, then highest series number
    anatomical_series.sort(
        key=lambda x: (
            x[1].get('anatomical_confidence') == 'high',  # T1/T2 first
            x[1]['num_slices'],  # More slices = better 3D coverage
            x[1]['series_number'] or 0  # Latest acquisition
        ),
        reverse=True
    )
    
    return anatomical_series[0]


def sort_series_by_position(dicom_files: List[Path]) -> List[Path]:
    """
    Sort DICOM files by ImagePositionPatient or SliceLocation for proper 3D stacking.
    
    Returns:
        Sorted list of DICOM file paths in anatomical order (foot-to-head or similar)
    """
    file_positions = []
    
    for dcm_file in dicom_files:
        try:
            ds = pydicom.dcmread(str(dcm_file), stop_before_pixels=True)
            
            # Try ImagePositionPatient first (most reliable)
            if hasattr(ds, 'ImagePositionPatient'):
                # Use Z coordinate (3rd element) for sorting
                position = float(ds.ImagePositionPatient[2])
            elif hasattr(ds, 'SliceLocation'):
                position = float(ds.SliceLocation)
            elif hasattr(ds, 'InstanceNumber'):
                # Fallback to instance number
                position = float(ds.InstanceNumber)
            else:
                # Last resort: use filename
                position = float(dcm_file.stem) if dcm_file.stem.isdigit() else 0
            
            file_positions.append((position, dcm_file))
            
        except Exception as e:
            logger.warning(f"Failed to get position for {dcm_file}: {e}")
            file_positions.append((0, dcm_file))
    
    # Sort by position
    file_positions.sort(key=lambda x: x[0])
    
    return [f for _, f in file_positions]


def validate_anatomical_series(series_info: Dict) -> Tuple[bool, List[str]]:
    """
    Validate that a series is suitable for anatomical brain visualization.
    
    Returns:
        (is_valid, warnings)
    """
    warnings = []
    errors = []
    
    if not series_info['is_image']:
        errors.append(f"❌ Series is not an image series (SOPClassUID: {series_info['sop_class_name']})")
    
    if series_info['is_likely_mask']:
        errors.append(f"❌ Series appears to be a mask/segmentation: '{series_info['description']}'")
        errors.append("   Please upload the anatomical MRI series (T1, T2, or FLAIR), not the segmentation mask.")
    
    if series_info['num_slices'] < 20:
        errors.append(f"❌ Series has only {series_info['num_slices']} slices (expected 50+ for full brain)")
        errors.append("   This may be partial brain coverage or a non-volumetric series.")
    elif series_info['num_slices'] < 50:
        warnings.append(f"⚠️  Series has only {series_info['num_slices']} slices (expected 100+ for full brain)")
    
    if series_info['modality'] not in ['MR', 'CT']:
        warnings.append(f"⚠️  Unexpected modality: {series_info['modality']} (expected MR or CT)")
    
    is_valid = len(errors) == 0
    
    # Combine errors and warnings
    all_messages = errors + warnings
    
    return is_valid, all_messages


def print_series_analysis_report(series_analysis: Dict[str, Dict]):
    """Print a formatted report of all found series for debugging."""
    print("\n" + "="*70)
    print("DICOM SERIES ANALYSIS REPORT")
    print("="*70)
    print(f"\nTotal series found: {len(series_analysis)}\n")
    
    for i, (uid, info) in enumerate(series_analysis.items(), 1):
        print(f"Series {i}:")
        print(f"  UID: {uid[:40]}...")
        print(f"  Number: {info['series_number']}")
        print(f"  Description: {info['description']}")
        print(f"  Modality: {info['modality']}")
        print(f"  Slices: {info['num_slices']}")
        print(f"  SOPClass: {info['sop_class_name']}")
        
        # Status indicators
        status = []
        if info['is_anatomical']:
            status.append("✅ ANATOMICAL")
        if info['is_image']:
            status.append("✅ IMAGE")
        if info['is_likely_mask']:
            status.append("❌ MASK/SEGMENTATION")
        if not info['is_image']:
            status.append("❌ NON-IMAGE")
        
        print(f"  Status: {' | '.join(status)}")
        print()
    
    print("="*70 + "\n")

