"""
Comprehensive scan completeness analysis service.

Runs after DICOM/ZIP upload to validate:
- Scan coverage (full vs partial brain)
- Volume dimensions and slice count
- Slice gaps and consistency
- Anatomical region mapping
- Quality warnings
"""

import numpy as np
import SimpleITK as sitk
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import logging

logger = logging.getLogger(__name__)


class ScanAnalysis:
    """Complete scan analysis with anatomical mapping and quality checks"""
    
    def __init__(self, volume_path: Path):
        """
        Initialize scan analyzer.
        
        Args:
            volume_path: Path to preprocessed.nii.gz or volume.nii.gz
        """
        self.volume_path = volume_path
        self.volume_img = sitk.ReadImage(str(volume_path))
        self.volume_arr = sitk.GetArrayFromImage(self.volume_img)  # (Z, Y, X)
        self.spacing = self.volume_img.GetSpacing()  # (X, Y, Z) in mm
        self.origin = self.volume_img.GetOrigin()
        
        self.total_slices = self.volume_arr.shape[0]
        self.slice_thickness = self.spacing[2]
        
        # Analysis results
        self.tissue_slices: List[int] = []
        self.slice_gaps: List[Dict] = []
        self.anatomical_regions: List[str] = []
        self.missing_regions: List[str] = []
        self.warnings: List[str] = []
        
    def analyze(self) -> Dict:
        """
        Run complete scan analysis.
        
        Returns:
            Comprehensive scan quality report
        """
        logger.info(f"Starting scan analysis: {self.total_slices} slices")
        
        # 1. Detect tissue presence
        self._detect_tissue_slices()
        
        # 2. Check for gaps
        self._detect_slice_gaps()
        
        # 3. Map anatomical regions
        self._map_anatomical_regions()
        
        # 4. Assess coverage completeness
        coverage_info = self._assess_coverage()
        
        # 5. Generate quality warnings
        self._generate_warnings()
        
        # Compile full report
        report = {
            "volume_shape": list(self.volume_arr.shape),
            "spacing_mm": list(self.spacing),
            "total_slices": self.total_slices,
            "slice_thickness_mm": round(self.slice_thickness, 2),
            
            "tissue_detection": {
                "first_brain_slice": self.tissue_slices[0] if self.tissue_slices else 0,
                "last_brain_slice": self.tissue_slices[-1] if self.tissue_slices else self.total_slices - 1,
                "brain_slice_count": len(self.tissue_slices),
                "empty_top_slices": self.tissue_slices[0] if self.tissue_slices else 0,
                "empty_bottom_slices": self.total_slices - self.tissue_slices[-1] - 1 if self.tissue_slices else 0,
            },
            
            "coverage": coverage_info,
            
            "slice_gaps": self.slice_gaps,
            "has_gaps": len(self.slice_gaps) > 0,
            
            "anatomical_regions": {
                "present": self.anatomical_regions,
                "missing": self.missing_regions,
            },
            
            "quality": {
                "warnings": self.warnings,
                "is_complete_brain": coverage_info["coverage_type"] == "full",
                "quality_score": self._calculate_quality_score(),
            },
            
            "recommendations": self._generate_recommendations(),
        }
        
        logger.info(f"Scan analysis complete: {coverage_info['coverage_type']} coverage, {len(self.warnings)} warnings")
        return report
    
    def _detect_tissue_slices(self):
        """Detect which slices contain brain tissue"""
        for i in range(self.total_slices):
            slice_data = self.volume_arr[i, :, :]
            
            # Multiple criteria for tissue detection
            mean_intensity = slice_data.mean()
            max_intensity = slice_data.max()
            std_intensity = slice_data.std()
            non_zero_ratio = (slice_data > 10).sum() / slice_data.size
            
            # Tissue is present if:
            # - Significant non-zero voxels (>10% of slice)
            # - Reasonable intensity range (not empty or saturated)
            # - Some intensity variation (not uniform)
            if (non_zero_ratio > 0.1 and 
                max_intensity > 20 and 
                std_intensity > 5):
                self.tissue_slices.append(i)
    
    def _detect_slice_gaps(self):
        """Detect gaps in tissue coverage (missing slices)"""
        if len(self.tissue_slices) < 2:
            return
        
        # Check for gaps > 3 slices between consecutive tissue slices
        for i in range(len(self.tissue_slices) - 1):
            gap_size = self.tissue_slices[i + 1] - self.tissue_slices[i] - 1
            
            if gap_size > 3:
                gap_info = {
                    "start_slice": self.tissue_slices[i],
                    "end_slice": self.tissue_slices[i + 1],
                    "gap_size": gap_size,
                    "gap_mm": round(gap_size * self.slice_thickness, 1),
                }
                self.slice_gaps.append(gap_info)
                self.warnings.append(
                    f"Gap detected: {gap_size} missing slices ({gap_info['gap_mm']}mm) "
                    f"between slices {gap_info['start_slice']}-{gap_info['end_slice']}"
                )
    
    def _map_anatomical_regions(self):
        """Map which anatomical brain regions are covered"""
        if not self.tissue_slices:
            self.missing_regions = ["entire brain"]
            return
        
        first_slice = self.tissue_slices[0]
        last_slice = self.tissue_slices[-1]
        brain_span = last_slice - first_slice
        mid_slice = (first_slice + last_slice) / 2
        
        # Standard adult brain anatomical heights (approximate)
        # Inferior to Superior:
        # 0-30mm: Brainstem/Cerebellum
        # 30-60mm: Temporal lobes
        # 60-100mm: Central regions (basal ganglia, thalamus)
        # 100-130mm: Parietal/Frontal lobes
        # 130-160mm: Superior frontal/parietal cortex
        
        scanned_height_mm = brain_span * self.slice_thickness
        
        # Estimate position in brain
        # Assume slices go inferior -> superior (common convention)
        
        # Check inferior regions (cerebellum, brainstem)
        if first_slice < self.total_slices * 0.2:  # Started in bottom 20%
            self.anatomical_regions.extend(["cerebellum", "brainstem"])
        else:
            self.missing_regions.extend(["cerebellum", "brainstem"])
        
        # Check temporal lobes
        if scanned_height_mm > 50:
            self.anatomical_regions.append("temporal lobes")
        else:
            self.missing_regions.append("temporal lobes")
        
        # Check central regions (always present if any brain tissue)
        if len(self.tissue_slices) > 10:
            self.anatomical_regions.extend(["basal ganglia", "thalamus", "lateral ventricles"])
        
        # Check parietal/frontal
        if scanned_height_mm > 80:
            self.anatomical_regions.extend(["parietal cortex", "frontal cortex"])
        else:
            self.missing_regions.extend(["parietal cortex", "frontal cortex"])
        
        # Check superior regions
        if last_slice > self.total_slices * 0.8:  # Extends to top 20%
            self.anatomical_regions.append("superior frontal/parietal")
        else:
            self.missing_regions.append("superior cortex")
    
    def _assess_coverage(self) -> Dict:
        """Assess scan coverage completeness"""
        if not self.tissue_slices:
            return {
                "coverage_type": "none",
                "coverage_percentage": 0.0,
                "scanned_height_mm": 0.0,
            }
        
        brain_slice_count = len(self.tissue_slices)
        scanned_height_mm = brain_slice_count * self.slice_thickness
        
        # Typical adult brain: 120-140mm brain tissue + skull
        # Full scan typically 180-200mm
        expected_full_scan_mm = 180
        coverage_percentage = min(100.0, (scanned_height_mm / expected_full_scan_mm) * 100)
        
        # Classify coverage
        if coverage_percentage >= 90:
            coverage_type = "full"
        elif coverage_percentage >= 60:
            coverage_type = "partial"
        elif coverage_percentage >= 30:
            coverage_type = "regional"
        else:
            coverage_type = "limited"
        
        return {
            "coverage_type": coverage_type,
            "coverage_percentage": round(coverage_percentage, 1),
            "scanned_height_mm": round(scanned_height_mm, 1),
            "expected_full_mm": expected_full_scan_mm,
        }
    
    def _generate_warnings(self):
        """Generate quality warnings"""
        if not self.tissue_slices:
            self.warnings.append("⚠️ No brain tissue detected in volume")
            return
        
        first_slice = self.tissue_slices[0]
        last_slice = self.tissue_slices[-1]
        empty_top = first_slice
        empty_bottom = self.total_slices - last_slice - 1
        
        # Warn about empty slices
        if empty_top > self.total_slices * 0.15:
            self.warnings.append(
                f"⚠️ Large empty region at top: {empty_top} slices before brain tissue starts"
            )
        
        if empty_bottom > self.total_slices * 0.15:
            self.warnings.append(
                f"⚠️ Large empty region at bottom: {empty_bottom} slices after brain tissue ends"
            )
        
        # Warn about slice thickness
        if self.slice_thickness > 5.0:
            self.warnings.append(
                f"⚠️ Thick slices: {self.slice_thickness:.1f}mm (may miss small lesions)"
            )
        
        # Warn about small volume
        if len(self.tissue_slices) < 20:
            self.warnings.append(
                f"⚠️ Very limited slice count: only {len(self.tissue_slices)} slices with tissue"
            )
        
        # Warn about anisotropic voxels
        in_plane_res = (self.spacing[0] + self.spacing[1]) / 2
        if self.slice_thickness > in_plane_res * 2:
            self.warnings.append(
                f"⚠️ Anisotropic voxels: slice thickness ({self.slice_thickness:.1f}mm) "
                f"much larger than in-plane ({in_plane_res:.1f}mm)"
            )
    
    def _calculate_quality_score(self) -> str:
        """Calculate overall quality score"""
        score = 100
        
        # Deduct for warnings
        score -= len(self.warnings) * 10
        
        # Deduct for gaps
        score -= len(self.slice_gaps) * 15
        
        # Deduct for missing regions
        score -= len(self.missing_regions) * 5
        
        score = max(0, score)
        
        if score >= 80:
            return "excellent"
        elif score >= 60:
            return "good"
        elif score >= 40:
            return "fair"
        else:
            return "poor"
    
    def _generate_recommendations(self) -> List[str]:
        """Generate actionable recommendations"""
        recommendations = []
        
        coverage_type = self._assess_coverage()["coverage_type"]
        
        if coverage_type == "full":
            recommendations.append("✓ Complete brain scan - all regions available for analysis")
        elif coverage_type == "partial":
            recommendations.append("⚠️ Partial brain scan - tumor analysis limited to imaged regions")
            recommendations.append("→ Slice analytics will cover available slices only")
            recommendations.append("→ 3D mesh shows partial brain anatomy")
        elif coverage_type == "regional":
            recommendations.append("⚠️ Regional/focused scan detected")
            recommendations.append("→ Limited anatomical context available")
            recommendations.append("→ Tumor detection restricted to scanned area")
        else:
            recommendations.append("❌ Very limited coverage - minimal analysis possible")
        
        if self.slice_gaps:
            recommendations.append(
                f"⚠️ {len(self.slice_gaps)} gap(s) detected in slice coverage - "
                "may affect 3D reconstruction continuity"
            )
        
        if self.missing_regions:
            recommendations.append(
                f"📍 Missing regions: {', '.join(self.missing_regions[:3])}"
                + (f" and {len(self.missing_regions) - 3} more" if len(self.missing_regions) > 3 else "")
            )
        
        return recommendations


def analyze_scan(volume_path: Path) -> Dict:
    """
    Convenience function to run full scan analysis.
    
    Args:
        volume_path: Path to NIfTI volume file
        
    Returns:
        Complete scan analysis report
    """
    analyzer = ScanAnalysis(volume_path)
    return analyzer.analyze()
