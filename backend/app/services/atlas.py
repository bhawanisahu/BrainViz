"""
Reference atlas brain for fallback when patient scan is incomplete.
Provides MNI152 standard brain mesh for visualization when:
- DICOM series has <20 slices
- Volume reconstruction fails
- No anatomical series found
"""
import os
import numpy as np
from typing import Optional

# MNI152 Standard Brain approximate mesh (simplified for fallback)
# In production, you'd use actual MNI152 atlas .obj file

def get_reference_brain_path() -> Optional[str]:
    """
    Returns path to reference atlas brain mesh (.obj file).
    Returns None if not available - caller should download or generate.
    """
    # Check for MNI152 reference brain in storage
    atlas_dir = os.path.join(os.getenv("STORAGE_ROOT", "E:/gowri-storage"), "atlas")
    mni_brain_path = os.path.join(atlas_dir, "mni152_brain.obj")
    
    if os.path.exists(mni_brain_path):
        return mni_brain_path
    
    # Alternative: simplified sphere brain for instant fallback
    simple_brain_path = os.path.join(atlas_dir, "simple_brain.obj")
    if os.path.exists(simple_brain_path):
        return simple_brain_path
    
    return None


def create_simple_reference_brain(output_path: str):
    """
    Generate a simple ellipsoid brain mesh as instant fallback.
    Approximate brain shape: 180mm x 140mm x 120mm
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    # Generate ellipsoid vertices (simple brain shape)
    n_lat = 30  # latitude divisions
    n_lon = 40  # longitude divisions
    
    # Brain approximate dimensions (mm)
    a, b, c = 90, 70, 60  # semi-axes
    
    vertices = []
    for i in range(n_lat):
        theta = np.pi * i / (n_lat - 1)  # 0 to pi
        for j in range(n_lon):
            phi = 2 * np.pi * j / n_lon  # 0 to 2pi
            
            x = a * np.sin(theta) * np.cos(phi)
            y = b * np.sin(theta) * np.sin(phi)
            z = c * np.cos(theta)
            
            vertices.append((x, y, z))
    
    # Generate faces (triangles)
    faces = []
    for i in range(n_lat - 1):
        for j in range(n_lon):
            # Two triangles per quad
            v1 = i * n_lon + j
            v2 = i * n_lon + (j + 1) % n_lon
            v3 = (i + 1) * n_lon + j
            v4 = (i + 1) * n_lon + (j + 1) % n_lon
            
            faces.append((v1, v2, v3))
            faces.append((v2, v4, v3))
    
    # Write OBJ file
    with open(output_path, 'w') as f:
        f.write("# Simple reference brain mesh (ellipsoid approximation)\n")
        f.write("# Generated for fallback visualization\n\n")
        
        # Write vertices
        for v in vertices:
            f.write(f"v {v[0]:.2f} {v[1]:.2f} {v[2]:.2f}\n")
        
        # Write faces (OBJ uses 1-indexed)
        for face in faces:
            f.write(f"f {face[0]+1} {face[1]+1} {face[2]+1}\n")
    
    print(f"✅ Created simple reference brain: {output_path}")
    return output_path


def ensure_reference_brain_available() -> str:
    """
    Ensure a reference brain mesh is available, creating simple one if needed.
    Returns path to usable reference brain mesh.
    """
    existing = get_reference_brain_path()
    if existing:
        return existing
    
    # Create simple reference brain
    atlas_dir = os.path.join(os.getenv("STORAGE_ROOT", "E:/gowri-storage"), "atlas")
    simple_path = os.path.join(atlas_dir, "simple_brain.obj")
    
    return create_simple_reference_brain(simple_path)


def map_tumor_to_atlas(tumor_slices: np.ndarray, patient_volume_shape: tuple) -> dict:
    """
    Map detected tumor regions from partial/incomplete patient scan
    to approximate atlas coordinates for visualization.
    
    Args:
        tumor_slices: Binary mask of tumor regions
        patient_volume_shape: Shape of patient volume (z, y, x)
    
    Returns:
        dict with approximate atlas mapping info
    """
    # Calculate tumor centroid in patient space
    tumor_coords = np.argwhere(tumor_slices > 0)
    if len(tumor_coords) == 0:
        return {"has_tumor": False}
    
    centroid = tumor_coords.mean(axis=0)
    
    # Normalize to 0-1 range
    normalized = centroid / np.array(patient_volume_shape)
    
    # Map to approximate atlas regions
    z_pos = normalized[0]
    
    if z_pos < 0.2:
        region = "inferior (brainstem/cerebellum)"
    elif z_pos < 0.4:
        region = "inferior-central (temporal/occipital)"
    elif z_pos < 0.6:
        region = "central (basal ganglia/thalamus)"
    elif z_pos < 0.8:
        region = "superior-central (frontal/parietal)"
    else:
        region = "superior (vertex)"
    
    return {
        "has_tumor": True,
        "approximate_region": region,
        "centroid_normalized": normalized.tolist(),
        "tumor_voxels": int(np.sum(tumor_slices > 0))
    }
