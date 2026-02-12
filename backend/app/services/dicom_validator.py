"""
Robust DICOM validation and series selection for clinical brain MRI analysis.

Ensures only complete, contiguous anatomical series are used for 3D visualization
and slice analytics. Provides detailed diagnostics and user-friendly error messages.
"""

import logging
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import numpy as np

logger = logging.getLogger(__name__)


class DicomSeriesValidator:
    """Validates DICOM series for brain MRI analysis"""
    
    # Minimum requirements for slice analysis
    MIN_SLICES_ANALYSIS = 20  # Minimum for any slice analysis
    MIN_SLICES_FULL_BRAIN = 30  # Recommended for full brain coverage
    MIN_VOLUME_SHAPE = (64, 100, 100)  # Z, Y, X minimum
    MAX_SLICE_GAP_MM = 2.0  # Maximum gap between consecutive slices
    
    def __init__(self, dicom_dir: Path):
        """
        Initialize validator for a DICOM directory.
        
        Args:
            dicom_dir: Path to directory containing DICOM files
        """
        self.dicom_dir = dicom_dir
        self.series_info: Dict = {}
        self.validation_report: Dict = {}
        
    def scan_and_group_series(self) -> Dict[str, List]:
        """
        Scan directory and group DICOM files by SeriesInstanceUID.
        
        Returns:
            Dictionary mapping SeriesInstanceUID to list of DICOM file paths
        """
        try:
            import pydicom
        except ImportError:
            raise RuntimeError("pydicom is required for DICOM validation")
        
        logger.info(f"Scanning DICOM directory: {self.dicom_dir}")
        
        series_groups = {}
        dicom_files = []
        
        # Find all DICOM files
        for ext in ['.dcm', '.dicom', '']:
            dicom_files.extend(self.dicom_dir.rglob(f'*{ext}'))
        
        # Filter to actual DICOM files
        valid_dicoms = []
        for file_path in dicom_files:
            if file_path.is_file():
                try:
                    # Quick check if it's a DICOM file
                    dcm = pydicom.dcmread(str(file_path), stop_before_pixels=True, force=True)
                    if hasattr(dcm, 'SeriesInstanceUID'):
                        valid_dicoms.append(file_path)
                        series_uid = dcm.SeriesInstanceUID
                        
                        if series_uid not in series_groups:
                            series_groups[series_uid] = []
                        series_groups[series_uid].append(file_path)
                except Exception:
                    # Not a valid DICOM file
                    continue
        
        logger.info(f"Found {len(valid_dicoms)} DICOM files in {len(series_groups)} series")
        return series_groups
    
    def analyze_series(self, series_uid: str, dicom_files: List[Path]) -> Dict:
        """
        Analyze a DICOM series for completeness and suitability.
        
        Args:
            series_uid: Series Instance UID
            dicom_files: List of DICOM file paths in this series
            
        Returns:
            Analysis report with series metadata and validation results
        """
        import pydicom
        
        logger.info(f"Analyzing series {series_uid[:16]}... ({len(dicom_files)} files)")
        
        # Read all DICOM headers
        dicoms = []
        for f in dicom_files:
            try:
                dcm = pydicom.dcmread(str(f), stop_before_pixels=True)
                dicoms.append(dcm)
            except Exception as e:
                logger.warning(f"Failed to read {f}: {e}")
                continue
        
        if not dicoms:
            return {"valid": False, "error": "No readable DICOM files"}
        
        # Extract metadata from first slice
        first = dicoms[0]
        
        series_info = {
            "series_uid": series_uid,
            "series_number": getattr(first, 'SeriesNumber', None),
            "series_description": getattr(first, 'SeriesDescription', 'Unknown'),
            "modality": getattr(first, 'Modality', 'Unknown'),
            "num_files": len(dicoms),
            "num_slices": len(dicoms),
        }
        
        # Get image dimensions
        try:
            rows = int(first.Rows)
            cols = int(first.Columns)
            series_info["dimensions"] = (rows, cols)
        except:
            series_info["dimensions"] = None
        
        # Get orientation
        try:
            orientation = getattr(first, 'ImageOrientationPatient', None)
            if orientation:
                series_info["orientation"] = [float(x) for x in orientation]
        except:
            series_info["orientation"] = None
        
        # Get slice spacing
        try:
            pixel_spacing = getattr(first, 'PixelSpacing', None)
            slice_thickness = getattr(first, 'SliceThickness', None)
            
            if pixel_spacing:
                series_info["pixel_spacing"] = [float(x) for x in pixel_spacing]
            if slice_thickness:
                series_info["slice_thickness"] = float(slice_thickness)
        except:
            pass
        
        # Check if anatomical (not derived/processed)
        image_type = getattr(first, 'ImageType', [])
        series_info["image_type"] = list(image_type) if image_type else []
        series_info["is_derived"] = 'DERIVED' in image_type
        series_info["is_anatomical"] = (
            not series_info["is_derived"] and
            series_info["modality"] in ['MR', 'CT'] and
            'ORIGINAL' in image_type
        )
        
        # Sort slices by position
        slices_with_pos = []
        for dcm in dicoms:
            try:
                # Try InstanceNumber first
                if hasattr(dcm, 'InstanceNumber'):
                    pos = float(dcm.InstanceNumber)
                # Fallback to ImagePositionPatient
                elif hasattr(dcm, 'ImagePositionPatient'):
                    pos = float(dcm.ImagePositionPatient[2])  # Z coordinate
                else:
                    pos = 0
                slices_with_pos.append((pos, dcm))
            except:
                slices_with_pos.append((0, dcm))
        
        slices_with_pos.sort(key=lambda x: x[0])
        sorted_dicoms = [dcm for _, dcm in slices_with_pos]
        
        # Check for gaps in slice positions
        gaps = []
        if len(sorted_dicoms) > 1:
            positions = [p for p, _ in slices_with_pos]
            for i in range(len(positions) - 1):
                gap = abs(positions[i + 1] - positions[i])
                if gap > self.MAX_SLICE_GAP_MM:
                    gaps.append({
                        "index": i,
                        "gap_mm": round(gap, 2)
                    })
        
        series_info["has_gaps"] = len(gaps) > 0
        series_info["gaps"] = gaps
        
        # Calculate estimated volume shape
        if series_info.get("dimensions"):
            rows, cols = series_info["dimensions"]
            series_info["estimated_shape"] = (len(sorted_dicoms), rows, cols)
        
        # Validation checks
        validations = []
        is_valid = True
        quality_score = 100
        
        # Check 1: Minimum slice count for analysis (relaxed to 20)
        if len(sorted_dicoms) < self.MIN_SLICES_ANALYSIS:
            is_valid = False
            validations.append({
                "type": "error",
                "message": f"Insufficient slices ({len(sorted_dicoms)}/{self.MIN_SLICES_ANALYSIS} minimum required for slice analysis)"
            })
            quality_score = 0
        elif len(sorted_dicoms) < self.MIN_SLICES_FULL_BRAIN:
            quality_score -= 20
            validations.append({
                "type": "warning",
                "message": f"Limited slices ({len(sorted_dicoms)}/{self.MIN_SLICES_FULL_BRAIN} recommended for full brain coverage)"
            })
        else:
            validations.append({
                "type": "success",
                "message": f"{len(sorted_dicoms)} slices available (good for full analysis)"
            })
        
        # Check 2: Anatomical series
        if not series_info["is_anatomical"]:
            quality_score -= 30
            validations.append({
                "type": "warning",
                "message": f"Not an original anatomical series (ImageType: {', '.join(series_info['image_type'])})"
            })
        else:
            validations.append({
                "type": "success",
                "message": "Original anatomical MRI series"
            })
        
        # Check 3: Volume dimensions
        if series_info.get("estimated_shape"):
            shape = series_info["estimated_shape"]
            min_shape = self.MIN_VOLUME_SHAPE
            if any(shape[i] < min_shape[i] for i in range(3)):
                quality_score -= 20
                validations.append({
                    "type": "warning",
                    "message": f"Small volume {shape} (recommended ≥{min_shape})"
                })
            else:
                validations.append({
                    "type": "success",
                    "message": f"Volume shape {shape} acceptable"
                })
        
        # Check 4: Slice gaps
        if gaps:
            quality_score -= 15
            validations.append({
                "type": "warning",
                "message": f"{len(gaps)} gap(s) in slice positions (max gap: {max(g['gap_mm'] for g in gaps)}mm)"
            })
        else:
            validations.append({
                "type": "success",
                "message": "No gaps detected in slice coverage"
            })
        
        # Ensure quality score is in valid range
        quality_score = max(0, min(100, quality_score))
        
        series_info["validations"] = validations
        series_info["valid"] = is_valid
        series_info["quality_score"] = quality_score
        
        return series_info
    
    def select_best_series(self, series_groups: Dict[str, List[Path]]) -> Optional[Tuple[str, Dict]]:
        """
        Select the best anatomical series for brain analysis.
        
        Args:
            series_groups: Dictionary of series UID to file lists
            
        Returns:
            Tuple of (series_uid, analysis_report) or None if no suitable series
        """
        if not series_groups:
            return None
        
        # Analyze all series
        analyzed_series = []
        for series_uid, files in series_groups.items():
            analysis = self.analyze_series(series_uid, files)
            analyzed_series.append((series_uid, analysis))
        
        # Filter to valid series
        valid_series = [(uid, info) for uid, info in analyzed_series if info.get("valid", False)]
        
        if not valid_series:
            logger.warning("No valid anatomical series found")
            return None
        
        # Sort by quality score and slice count
        valid_series.sort(
            key=lambda x: (x[1]["quality_score"], x[1]["num_slices"]),
            reverse=True
        )
        
        best_uid, best_info = valid_series[0]
        logger.info(f"Selected series: {best_info['series_description']} "
                   f"({best_info['num_slices']} slices, quality: {best_info['quality_score']:.0f}%)")
        
        return best_uid, best_info
    
    def generate_validation_report(self, series_groups: Dict) -> Dict:
        """
        Generate comprehensive validation report for UI display.
        
        Args:
            series_groups: Dictionary of series groups
            
        Returns:
            Validation report with recommendations
        """
        all_series = []
        for series_uid, files in series_groups.items():
            analysis = self.analyze_series(series_uid, files)
            all_series.append(analysis)
        
        # Find best series
        best_result = self.select_best_series(series_groups)
        
        report = {
            "total_series": len(all_series),
            "total_files": sum(s["num_files"] for s in all_series),
            "series_list": all_series,
            "has_valid_series": best_result is not None,
            "recommendations": [],
            "errors": [],
            "warnings": []
        }
        
        if best_result:
            best_uid, best_info = best_result
            report["selected_series"] = best_info
            report["recommendations"].append(
                f"✓ Using series: {best_info['series_description']} "
                f"({best_info['num_slices']} slices)"
            )
            
            # Add warnings for issues
            if best_info.get("has_gaps"):
                report["warnings"].append(
                    f"⚠️ Selected series has {len(best_info['gaps'])} gap(s) in slice positions - "
                    "3D reconstruction may show discontinuities"
                )
        else:
            report["errors"].append(
                "❌ No valid anatomical series found for 3D analysis"
            )
            
            # Provide specific guidance
            if all_series:
                max_slices = max(s["num_slices"] for s in all_series)
                if max_slices < self.MIN_SLICES_FULL_BRAIN:
                    report["recommendations"].append(
                        f"Upload has only {max_slices} slices - need ≥{self.MIN_SLICES_FULL_BRAIN} "
                        "for full-brain 3D/slice analysis"
                    )
                
                non_anatomical = [s for s in all_series if not s["is_anatomical"]]
                if non_anatomical:
                    report["recommendations"].append(
                        f"{len(non_anatomical)} series are derived/processed images - "
                        "need original anatomical scans (T1, T2, FLAIR)"
                    )
            
            report["recommendations"].append(
                "Please provide a complete MRI scan series with contiguous slices covering the brain"
            )
        
        return report


def validate_dicom_upload(dicom_dir: Path) -> Dict:
    """
    Convenience function to validate DICOM upload.
    
    Args:
        dicom_dir: Path to DICOM directory
        
    Returns:
        Validation report
    """
    validator = DicomSeriesValidator(dicom_dir)
    series_groups = validator.scan_and_group_series()
    return validator.generate_validation_report(series_groups)
