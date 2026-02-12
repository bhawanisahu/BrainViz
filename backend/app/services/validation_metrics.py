"""
Segmentation validation metrics for comparing predicted masks with ground truth.
Calculates Dice coefficient, IoU, sensitivity, specificity, and other performance metrics.
"""
import numpy as np
import SimpleITK as sitk
from pathlib import Path
from typing import Dict, Optional


def calculate_dice_coefficient(pred: np.ndarray, gt: np.ndarray) -> float:
    """
    Calculate Dice Similarity Coefficient (DSC).
    DSC = 2 * |A ∩ B| / (|A| + |B|)
    Range: 0 (no overlap) to 1 (perfect overlap)
    """
    intersection = np.sum(pred * gt)
    if np.sum(pred) + np.sum(gt) == 0:
        return 1.0 if np.sum(pred) == np.sum(gt) else 0.0
    return 2.0 * intersection / (np.sum(pred) + np.sum(gt))


def calculate_iou(pred: np.ndarray, gt: np.ndarray) -> float:
    """
    Calculate Intersection over Union (IoU) / Jaccard Index.
    IoU = |A ∩ B| / |A ∪ B|
    Range: 0 (no overlap) to 1 (perfect overlap)
    """
    intersection = np.sum(pred * gt)
    union = np.sum(pred) + np.sum(gt) - intersection
    if union == 0:
        return 1.0 if intersection == 0 else 0.0
    return intersection / union


def calculate_sensitivity_specificity(pred: np.ndarray, gt: np.ndarray) -> Dict[str, float]:
    """
    Calculate sensitivity (recall/TPR) and specificity (TNR).
    
    Sensitivity = TP / (TP + FN) - how many actual tumors did we find?
    Specificity = TN / (TN + FP) - how accurate is non-tumor classification?
    """
    tp = np.sum(pred * gt)  # True positives
    fn = np.sum((1 - pred) * gt)  # False negatives
    tn = np.sum((1 - pred) * (1 - gt))  # True negatives
    fp = np.sum(pred * (1 - gt))  # False positives
    
    sensitivity = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    specificity = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    
    # Precision (PPV)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    
    # F1 score (harmonic mean of precision and recall)
    f1 = 2 * (precision * sensitivity) / (precision + sensitivity) if (precision + sensitivity) > 0 else 0.0
    
    return {
        "sensitivity": sensitivity,
        "specificity": specificity,
        "precision": precision,
        "f1_score": f1,
        "true_positives": int(tp),
        "false_positives": int(fp),
        "true_negatives": int(tn),
        "false_negatives": int(fn),
    }


def calculate_hausdorff_distance(pred: np.ndarray, gt: np.ndarray, spacing: tuple = (1.0, 1.0, 1.0)) -> Optional[float]:
    """
    Calculate Hausdorff Distance (HD) - maximum surface distance between masks.
    Lower is better (0 = perfect match).
    """
    try:
        from scipy.ndimage import distance_transform_edt
        
        # Get surface points
        pred_surface = pred.astype(bool)
        gt_surface = gt.astype(bool)
        
        if not pred_surface.any() or not gt_surface.any():
            return None
        
        # Calculate distance transforms
        dist_pred_to_gt = distance_transform_edt(~gt_surface, sampling=spacing)
        dist_gt_to_pred = distance_transform_edt(~pred_surface, sampling=spacing)
        
        # Hausdorff distance (maximum of minimum distances)
        hd = max(dist_pred_to_gt[pred_surface].max(), dist_gt_to_pred[gt_surface].max())
        return float(hd)
    except Exception as e:
        print(f"  Warning: Hausdorff distance calculation failed: {e}")
        return None


def calculate_volume_similarity(pred: np.ndarray, gt: np.ndarray, spacing: tuple = (1.0, 1.0, 1.0)) -> Dict[str, float]:
    """
    Calculate volume-based metrics.
    """
    voxel_volume = np.prod(spacing)
    
    pred_volume = np.sum(pred) * voxel_volume
    gt_volume = np.sum(gt) * voxel_volume
    
    volume_diff = pred_volume - gt_volume
    volume_ratio = pred_volume / gt_volume if gt_volume > 0 else 0.0
    
    return {
        "predicted_volume_mm3": float(pred_volume),
        "ground_truth_volume_mm3": float(gt_volume),
        "volume_difference_mm3": float(volume_diff),
        "volume_ratio": float(volume_ratio),
    }


def validate_segmentation(
    pred_mask_path: Path,
    gt_mask_path: Path,
    calculate_hd: bool = False  # Hausdorff is expensive, make it optional
) -> Dict:
    """
    Calculate comprehensive validation metrics comparing predicted vs ground truth masks.
    
    Args:
        pred_mask_path: Path to predicted segmentation mask
        gt_mask_path: Path to ground truth mask
        calculate_hd: Whether to calculate expensive Hausdorff distance
    
    Returns:
        Dictionary with all validation metrics
    """
    # Read masks
    pred_img = sitk.ReadImage(str(pred_mask_path))
    gt_img = sitk.ReadImage(str(gt_mask_path))
    
    pred_arr = sitk.GetArrayFromImage(pred_img).astype(bool).astype(np.uint8)
    gt_arr = sitk.GetArrayFromImage(gt_img).astype(bool).astype(np.uint8)
    
    spacing = pred_img.GetSpacing()
    
    # Ensure same shape
    if pred_arr.shape != gt_arr.shape:
        raise ValueError(f"Mask shapes don't match: pred={pred_arr.shape}, gt={gt_arr.shape}")
    
    # Calculate all metrics
    dice = calculate_dice_coefficient(pred_arr, gt_arr)
    iou = calculate_iou(pred_arr, gt_arr)
    sens_spec = calculate_sensitivity_specificity(pred_arr, gt_arr)
    volume_metrics = calculate_volume_similarity(pred_arr, gt_arr, spacing)
    
    metrics = {
        "dice_coefficient": round(dice, 4),
        "iou_jaccard": round(iou, 4),
        **sens_spec,
        **volume_metrics,
    }
    
    # Optional Hausdorff distance (expensive)
    if calculate_hd:
        hd = calculate_hausdorff_distance(pred_arr, gt_arr, spacing)
        if hd is not None:
            metrics["hausdorff_distance_mm"] = round(hd, 2)
    
    # Add interpretation
    metrics["interpretation"] = interpret_metrics(dice, iou, sens_spec["sensitivity"])
    
    return metrics


def interpret_metrics(dice: float, iou: float, sensitivity: float) -> Dict[str, str]:
    """
    Provide human-readable interpretation of metrics.
    """
    # Dice score interpretation (common in medical imaging)
    if dice >= 0.9:
        dice_grade = "Excellent"
        dice_desc = "Near-perfect segmentation overlap"
    elif dice >= 0.8:
        dice_grade = "Very Good"
        dice_desc = "Strong segmentation agreement"
    elif dice >= 0.7:
        dice_grade = "Good"
        dice_desc = "Acceptable segmentation quality"
    elif dice >= 0.5:
        dice_grade = "Moderate"
        dice_desc = "Needs improvement"
    else:
        dice_grade = "Poor"
        dice_desc = "Significant segmentation errors"
    
    # Sensitivity interpretation
    if sensitivity >= 0.9:
        sens_desc = "Detects nearly all tumor regions"
    elif sensitivity >= 0.8:
        sens_desc = "Detects most tumor regions"
    elif sensitivity >= 0.7:
        sens_desc = "Detects majority of tumor regions"
    else:
        sens_desc = "Missing significant tumor regions"
    
    return {
        "dice_grade": dice_grade,
        "dice_description": dice_desc,
        "sensitivity_description": sens_desc,
    }


def check_ground_truth_available(study_id: str, derivatives_dir_func) -> bool:
    """
    Check if ground truth mask is available for validation.
    Looks for backup automatic mask (indicates ground truth was installed).
    """
    derivatives = Path(derivatives_dir_func(study_id))
    
    # If backup exists, it means we have ground truth
    return (derivatives / "mask_automatic_backup.nii.gz").exists()


def get_validation_report(study_id: str, derivatives_dir_func) -> Optional[Dict]:
    """
    Generate validation report if ground truth is available.
    
    Returns:
        None if no ground truth available
        Dict with metrics if ground truth exists
    """
    derivatives = Path(derivatives_dir_func(study_id))
    
    current_mask = derivatives / "mask.nii.gz"
    automatic_backup = derivatives / "mask_automatic_backup.nii.gz"
    
    # Check if backup exists (means ground truth was installed)
    if not automatic_backup.exists():
        return None
    
    if not current_mask.exists():
        return {"error": "Current mask not found"}
    
    try:
        # Read both masks
        current_img = sitk.ReadImage(str(current_mask))
        backup_img = sitk.ReadImage(str(automatic_backup))
        
        current_arr = sitk.GetArrayFromImage(current_img)
        backup_arr = sitk.GetArrayFromImage(backup_img)
        
        # Check if they're identical (both pointing to same mask)
        if np.array_equal(current_arr, backup_arr):
            print("  ⚠️ Warning: Current and backup masks are identical - no validation possible")
            return {
                "has_ground_truth": False,
                "message": "Validation not available - masks are identical",
                "note": "Both masks contain the same data. For validation, you need a separate ground truth mask."
            }
        
        current_percent = (np.sum(current_arr > 0) / current_arr.size) * 100
        backup_percent = (np.sum(backup_arr > 0) / backup_arr.size) * 100
        
        print(f"  Mask sizes: current={current_percent:.2f}%, backup={backup_percent:.2f}%")
        
        # Determine which is ground truth (smaller = real tumors)
        if current_percent < backup_percent:
            # Current is ground truth (BRATS), backup is automatic Otsu
            gt_path = current_mask
            pred_path = automatic_backup
            comparison = "Automatic Otsu vs Ground Truth"
            print(f"  ✓ Comparing: Automatic Otsu ({backup_percent:.1f}%) vs Ground Truth ({current_percent:.1f}%)")
        else:
            # Current is automatic, backup is ground truth
            gt_path = automatic_backup
            pred_path = current_mask
            comparison = "Current Segmentation vs Ground Truth"
            print(f"  ✓ Comparing: Current ({current_percent:.1f}%) vs Ground Truth ({backup_percent:.1f}%)")
        
        metrics = validate_segmentation(pred_path, gt_path, calculate_hd=True)
        metrics["comparison_type"] = comparison
        metrics["has_ground_truth"] = True
        metrics["predicted_coverage_percent"] = max(current_percent, backup_percent)
        metrics["ground_truth_coverage_percent"] = min(current_percent, backup_percent)
        
        return metrics
    except Exception as e:
        import traceback
        print(f"  ❌ Validation error: {e}")
        print(traceback.format_exc())
        return {"error": f"Validation failed: {str(e)}", "has_ground_truth": False}
