"""
Script to replace automatic segmentation with BRATS ground truth labels.
Usage: python scripts/use_brats_groundtruth.py <study_id> <brats_case_number>
Example: python scripts/use_brats_groundtruth.py 49de8e8b-8933-4f2b-8ba0-828e6e617ef1 001
"""
import sys
import os
import shutil
import SimpleITK as sitk
import numpy as np

def use_brats_groundtruth(study_id: str, brats_case: str):
    """Copy BRATS ground truth label to derivatives/mask.nii.gz"""
    
    # Paths
    storage_root = os.getenv("STORAGE_ROOT", "E:/gowri-storage")
    study_dir = os.path.join(storage_root, "studies", study_id)
    derivatives_dir = os.path.join(study_dir, "derivatives")
    
    # Find BRATS labelsTr folder
    brats_labels_dir = os.path.join(study_dir, "dicom", "Task01_BrainTumour", "labelsTr")
    
    if not os.path.exists(brats_labels_dir):
        print(f"❌ BRATS labels directory not found: {brats_labels_dir}")
        return False
    
    # Format BRATS case name
    if not brats_case.startswith("BRATS_"):
        brats_case = f"BRATS_{brats_case.zfill(3)}"
    
    label_file = os.path.join(brats_labels_dir, f"{brats_case}.nii.gz")
    
    if not os.path.exists(label_file):
        print(f"❌ BRATS label not found: {label_file}")
        return False
    
    # Read and validate ground truth
    print(f"📖 Reading BRATS ground truth: {label_file}")
    gt_mask = sitk.ReadImage(label_file)
    gt_array = sitk.GetArrayFromImage(gt_mask)
    
    unique_labels = np.unique(gt_array)
    tumor_voxels = np.sum(gt_array > 0)
    total_voxels = gt_array.size
    tumor_percentage = (tumor_voxels / total_voxels) * 100
    
    print(f"  Shape: {gt_array.shape}")
    print(f"  Labels present: {unique_labels}")
    print(f"  Tumor voxels: {tumor_voxels:,} ({tumor_percentage:.2f}% of volume)")
    
    # BRATS labels: 0=background, 1=necrotic, 2=edema, 4=enhancing
    # We'll combine all non-zero labels into binary tumor mask
    binary_mask = (gt_array > 0).astype(np.uint8)
    binary_mask_img = sitk.GetImageFromArray(binary_mask)
    binary_mask_img.CopyInformation(gt_mask)
    
    # Backup existing mask if it exists
    mask_path = os.path.join(derivatives_dir, "mask.nii.gz")
    if os.path.exists(mask_path):
        backup_path = os.path.join(derivatives_dir, "mask_automatic_backup.nii.gz")
        print(f"💾 Backing up automatic mask to: mask_automatic_backup.nii.gz")
        shutil.copy(mask_path, backup_path)
    
    # Write ground truth binary mask
    os.makedirs(derivatives_dir, exist_ok=True)
    sitk.WriteImage(binary_mask_img, mask_path)
    
    print(f"✅ Ground truth mask installed: {mask_path}")
    print(f"🎯 Slice analysis will now use REAL tumor annotations!")
    
    # Also delete mesh files so they get regenerated with correct mask
    brain_mesh = os.path.join(derivatives_dir, "brain.obj")
    tumor_mesh = os.path.join(derivatives_dir, "tumor.obj")
    
    deleted_meshes = []
    if os.path.exists(brain_mesh):
        os.remove(brain_mesh)
        deleted_meshes.append("brain.obj")
    if os.path.exists(tumor_mesh):
        os.remove(tumor_mesh)
        deleted_meshes.append("tumor.obj")
    
    if deleted_meshes:
        print(f"🗑️  Deleted old meshes: {', '.join(deleted_meshes)}")
        print(f"   They will be regenerated with ground truth on next 3D view")
    
    return True


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python scripts/use_brats_groundtruth.py <study_id> <brats_case_number>")
        print("Example: python scripts/use_brats_groundtruth.py 49de8e8b-8933-4f2b-8ba0-828e6e617ef1 001")
        sys.exit(1)
    
    study_id = sys.argv[1]
    brats_case = sys.argv[2]
    
    success = use_brats_groundtruth(study_id, brats_case)
    sys.exit(0 if success else 1)
