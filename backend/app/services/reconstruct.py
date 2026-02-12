import os
from pathlib import Path
import numpy as np
import SimpleITK as sitk
from skimage import measure
from scipy import ndimage

from app.utils.fs import derivatives_dir
from app.services.mesh_qc import validate_brain_mesh, save_qc_report


def _decimate_mesh(vertices: np.ndarray, faces: np.ndarray, target_vertices: int = 500000) -> tuple:
    """
    Decimate (simplify) a mesh to reduce vertex/face count for web rendering.
    Uses simple vertex clustering for fast, reliable decimation.
    
    Args:
        vertices: Nx3 array of vertex positions
        faces: Mx3 array of triangle face indices
        target_vertices: Target vertex count (default 500K for web)
    
    Returns:
        (decimated_vertices, decimated_faces) tuple
    """
    if len(vertices) <= target_vertices:
        print(f"  Mesh already small enough ({len(vertices):,} vertices)")
        return vertices, faces
    
    print(f"  Decimating mesh: {len(vertices):,} → target {target_vertices:,} vertices")
    
    # Calculate decimation ratio
    ratio = target_vertices / len(vertices)
    
    # Vertex clustering: group nearby vertices into cells
    # Cell size determines how aggressively we decimate
    bbox_min = vertices.min(axis=0)
    bbox_max = vertices.max(axis=0)
    bbox_size = bbox_max - bbox_min
    
    # Calculate grid cell size to achieve target ratio
    cells_per_axis = int(np.power(len(vertices) * ratio, 1/3))
    cell_size = bbox_size / cells_per_axis
    
    # Assign each vertex to a grid cell
    vertex_cells = np.floor((vertices - bbox_min) / cell_size).astype(np.int32)
    
    # Create cell hash: tuple(x,y,z) → first vertex index in that cell
    cell_to_vertex = {}
    old_to_new = np.zeros(len(vertices), dtype=np.int32)
    new_vertices = []
    
    for i, (v, cell) in enumerate(zip(vertices, vertex_cells)):
        cell_key = tuple(cell)
        if cell_key not in cell_to_vertex:
            # First vertex in this cell - add it
            new_idx = len(new_vertices)
            cell_to_vertex[cell_key] = new_idx
            new_vertices.append(v)
            old_to_new[i] = new_idx
        else:
            # Merge with existing vertex in this cell
            old_to_new[i] = cell_to_vertex[cell_key]
    
    # Remap faces to new vertex indices
    new_faces = []
    for face in faces:
        new_face = [old_to_new[idx] for idx in face]
        # Skip degenerate triangles (all 3 vertices collapsed to same point)
        if len(set(new_face)) == 3:
            new_faces.append(new_face)
    
    new_vertices = np.array(new_vertices)
    new_faces = np.array(new_faces)
    
    reduction = (1 - len(new_vertices) / len(vertices)) * 100
    print(f"  ✅ Decimated: {len(new_vertices):,} vertices, {len(new_faces):,} faces ({reduction:.1f}% reduction)")
    
    return new_vertices, new_faces


def _create_brain_mask(volume_array: np.ndarray, percentile_threshold: float = 15) -> np.ndarray:
    """
    Create a brain surface mask from MRI volume.
    Uses intensity-based thresholding to extract brain tissue boundaries.
    
    For normalized data (mean≈0, std≈1): Uses values > -0.5 to capture brain tissue
    For raw data: Uses percentile-based threshold
    
    Args:
        volume_array: 3D numpy array of brain MRI (normalized or raw)
        percentile_threshold: Percentile for threshold (for raw data)
    
    Returns:
        Binary mask of brain tissue (not filled - preserves sulci/gyri)
    """
    # Check if this is normalized data
    is_normalized = abs(volume_array.mean()) < 1.0 and volume_array.std() < 2.0
    
    if is_normalized:
        # For normalized data, threshold at -0.5 to capture brain tissue
        # This preserves internal structures (ventricles, sulci)
        threshold = -0.5
        brain_mask = (volume_array > threshold).astype(np.uint8)
        print(f"  Using normalized threshold: {threshold:.2f}")
    else:
        # For raw data, use percentile threshold
        vol_positive = volume_array[volume_array > 0]
        if len(vol_positive) > 0:
            threshold = np.percentile(vol_positive, percentile_threshold)
        else:
            threshold = volume_array.mean()
        brain_mask = (volume_array > threshold).astype(np.uint8)
        print(f"  Using percentile threshold: {threshold:.2f}")
    
    # Remove small disconnected components (noise outside brain)
    labeled, num_features = ndimage.label(brain_mask)
    if num_features > 1:
        # Keep only the largest connected component (the brain)
        sizes = ndimage.sum(brain_mask, labeled, range(1, num_features + 1))
        max_label = np.argmax(sizes) + 1
        brain_mask = (labeled == max_label).astype(np.uint8)
        print(f"  Removed {num_features - 1} small components")
    
    # Light smoothing to reduce jaggedness (but preserve anatomy)
    struct = ndimage.generate_binary_structure(3, 1)  # 3D connectivity
    brain_mask = ndimage.binary_closing(brain_mask, structure=struct, iterations=2).astype(np.uint8)
    brain_mask = ndimage.binary_opening(brain_mask, structure=struct, iterations=1).astype(np.uint8)
    
    return brain_mask


def _mesh_from_mask(mask_img: sitk.Image, level: float = 0.5, step_size: int = 1, smooth_sigma: float = 0.0):
    """
    Generate mesh from binary mask using marching cubes.
    
    Args:
        mask_img: Binary mask as SimpleITK image
        level: Isosurface level for marching cubes
        step_size: Step size for marching cubes (lower = higher resolution)
        smooth_sigma: Gaussian smoothing sigma (0 = no smoothing, 1.0 = moderate, 2.0 = heavy)
    """
    arr = sitk.GetArrayFromImage(mask_img).astype(np.float32)
    spacing = mask_img.GetSpacing()
    
    # Apply Gaussian smoothing if requested (helps create smoother meshes)
    if smooth_sigma > 0:
        from scipy.ndimage import gaussian_filter
        arr = gaussian_filter(arr, sigma=smooth_sigma)
    
    # Marching cubes with proper spacing
    try:
        verts, faces, normals, _ = measure.marching_cubes(
            arr, 
            level=level, 
            spacing=(spacing[2], spacing[1], spacing[0]),
            step_size=step_size
        )
        return verts, faces
    except Exception as e:
        raise RuntimeError(f"Marching cubes failed: {e}")


def _write_obj(path: str, verts: np.ndarray, faces: np.ndarray):
    """Write mesh to OBJ file format."""
    with open(path, "w") as f:
        # Write vertices
        for v in verts:
            f.write(f"v {v[2]:.5f} {v[1]:.5f} {v[0]:.5f}\n")
        # Write faces (OBJ is 1-indexed)
        for tri in faces:
            f.write(f"f {int(tri[0])+1} {int(tri[1])+1} {int(tri[2])+1}\n")


def ensure_mesh(study_id: str, label: str = "tumor") -> str:
    """
    Generate or retrieve 3D mesh for brain or tumor.
    
    For 'brain': Creates full anatomical brain surface from volume
    For 'tumor': Creates tumor surface from segmentation mask
    
    Args:
        study_id: Study identifier
        label: 'brain' or 'tumor'
    
    Returns:
        Path to generated OBJ file
    """
    out_dir = derivatives_dir(study_id)
    mesh_path = os.path.join(out_dir, f"{label}.obj")
    
    # Return existing mesh if available
    if os.path.isfile(mesh_path):
        return mesh_path
    
    # Generate brain surface mesh (full anatomical structure)
    if label == "brain":
        vol_path = os.path.join(out_dir, "volume.nii.gz")
        if not os.path.isfile(vol_path):
            raise FileNotFoundError("Volume not found; run preprocessing first")
        
        # Load volume
        vol_img = sitk.ReadImage(vol_path)
        vol_arr = sitk.GetArrayFromImage(vol_img).astype(np.float32)
        spacing = vol_img.GetSpacing()
        
        print(f"\n{'='*70}")
        print(f"GENERATING ANATOMICAL BRAIN SURFACE (BrainFacts.org Style)")
        print(f"{'='*70}")
        print(f"Input volume: shape={vol_arr.shape}, spacing={spacing}")
        
        # STEP 1: SKULL STRIPPING (Brain Extraction)
        # Extract brain mask to identify brain region, but keep original intensities
        from app.services.skull_stripping import extract_brain_mask
        
        print(f"\nSTEP 1: BRAIN EXTRACTION (Skull Stripping)")
        brain_mask_img = extract_brain_mask(vol_img, aggressive=False)
        brain_mask_arr = sitk.GetArrayFromImage(brain_mask_img).astype(bool)
        
        # Mask the volume but PRESERVE ORIGINAL INTENSITIES (not binary!)
        # This is CRITICAL: We need gray matter intensity gradients for cortical surface
        brain_arr = vol_arr.copy()
        brain_arr[~brain_mask_arr] = brain_arr.min()  # Set non-brain to minimum (not zero)
        
        brain_voxels = np.count_nonzero(brain_mask_arr)
        print(f"✅ Brain extracted: {brain_voxels:,} brain voxels ({100*brain_voxels/brain_arr.size:.1f}% of volume)")
        
        # STEP 2: CONTROLLED SMOOTHING for anatomical surface quality
        # Target: neuroanatomy.ca / BrainFacts.org quality with VISIBLE gyri/sulci
        # CRITICAL: Smooth the INTENSITY volume, not a binary mask!
        print(f"\nSTEP 2: SURFACE SMOOTHING for Anatomical Quality")
        from scipy.ndimage import gaussian_filter
        
        # ADJUSTED: Light smoothing to PRESERVE cortical detail (gyri/sulci)
        # σ=0.5 removes noise while maintaining anatomical folds
        # For detailed brain structure with visible gyri/sulci
        print("  - Light smoothing (σ=0.5) - preserves detailed gyri/sulci structure")
        brain_smooth = gaussian_filter(brain_arr, sigma=0.5)
        
        # STEP 3: CORTICAL SURFACE EXTRACTION FROM INTENSITY VALUES
        # Extract isosurface at GRAY MATTER intensity (not from binary mask!)
        print(f"\nSTEP 3: CORTICAL SURFACE EXTRACTION FROM TISSUE INTENSITIES")
        
        # Find appropriate threshold for cortical gray matter surface
        brain_voxels = brain_smooth[brain_smooth > 0]
        if len(brain_voxels) > 1000:
            # Use 25th percentile to capture outer cortical surface with maximum detail
            # Lower percentile = more surface detail (gyri/sulci visible)
            # 25th percentile extracts detailed cortical folds
            iso_level = np.percentile(brain_voxels, 25)
            print(f"  Isosurface level (25th percentile - detailed cortical surface): {iso_level:.4f}")
        else:
            iso_level = brain_smooth.mean()
            print(f"  Isosurface level (mean fallback): {iso_level:.4f}")
        
        # Generate high-quality mesh with marching cubes
        print("  Extracting surface with marching cubes (high resolution)...")
        try:
            verts, faces, normals, _ = measure.marching_cubes(
                brain_smooth,
                level=iso_level,
                spacing=(spacing[2], spacing[1], spacing[0]),  # Z, Y, X spacing
                step_size=1,  # Maximum resolution for anatomical detail
                allow_degenerate=False
            )
            if verts is None or len(verts) == 0 or len(faces) == 0:
                raise ValueError("no anatomical brain extracted (empty mesh)")
            
            print(f"\n{'='*70}")
            print(f"✅ PROFESSIONAL ANATOMICAL BRAIN SURFACE GENERATED")
            print(f"{'='*70}")
            print(f"Vertices: {len(verts):,}")
            print(f"Faces: {len(faces):,}")
            print(f"Quality: High-detail cortical surface with visible gyri/sulci")
            print(f"Target: neuroanatomy.ca / BrainFacts.org quality standard")
            print(f"{'='*70}\n")
            
            # Decimate for web rendering (target ~500K vertices for smooth performance)
            if len(verts) > 500000:
                verts, faces = _decimate_mesh(verts, faces, target_vertices=500000)
            
        except Exception as e:
            print(f"⚠️  Marching cubes failed: {e}")
            print("  Fallback: Using binary mask approach...")
            
            # Fallback to binary mask
            brain_mask_arr = sitk.GetArrayFromImage(brain_mask_img)
            
            # Heavy smoothing on mask
            from scipy.ndimage import binary_closing, binary_fill_holes
            brain_mask_cleaned = binary_closing(brain_mask_arr, structure=np.ones((5,5,5)))
            brain_mask_cleaned = binary_fill_holes(brain_mask_cleaned)
            
            mask_img = sitk.GetImageFromArray(brain_mask_cleaned.astype(np.uint8))
            mask_img.CopyInformation(vol_img)
            
            verts, faces = _mesh_from_mask(mask_img, level=0.5, step_size=1, smooth_sigma=3.5)

        # Write brain mesh and QC only within the brain branch
        _write_obj(mesh_path, verts, faces)
        # QC report and gating
        qc = validate_brain_mesh(Path(mesh_path))
        save_qc_report(Path(mesh_path), qc)
        if not qc.get("passes", False):
            raise ValueError("no anatomical brain extracted (mesh failed QC)")
        return mesh_path
    
    # Generate tumor mesh from segmentation mask
    mask_path = os.path.join(out_dir, "mask.nii.gz")
    if not os.path.isfile(mask_path):
        raise FileNotFoundError("Segmentation mask not found; run segmentation first")
    
    print(f"Generating {label} mesh from segmentation...")
    mask_img = sitk.ReadImage(mask_path)
    mask_arr = sitk.GetArrayFromImage(mask_img)
    tumor_voxels = np.count_nonzero(mask_arr)
    print(f"Tumor mask: {tumor_voxels:,} voxels")
    
    # Generate mesh with fine resolution and smoothing for tumor
    verts, faces = _mesh_from_mask(mask_img, level=0.5, step_size=1, smooth_sigma=1.5)
    if verts is None or len(verts) == 0 or len(faces) == 0:
        raise ValueError("empty tumor mesh (no segmentation to render)")
    
    print(f"Tumor mesh: {len(verts):,} vertices, {len(faces):,} faces")
    _write_obj(mesh_path, verts, faces)
    return mesh_path
