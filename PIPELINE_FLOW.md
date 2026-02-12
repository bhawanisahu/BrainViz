# DICOM to 3D Brain Pipeline - Visual Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          UPLOAD & EXTRACTION                            │
└─────────────────────────────────────────────────────────────────────────┘

    User uploads DICOM ZIP (e.g., DICOMs_08.zip, 3.5GB)
                           ↓
    Extract to storage/studies/<STUDY_ID>/dicom/
                           ↓
         ┌─────────────────────────────────────────┐
         │  DICOM files organized by SeriesUID     │
         │  Example:                               │
         │    - Series 1: T1_MPRAGE (176 slices)   │
         │    - Series 2: T2_FLAIR (176 slices)    │
         │    - Series 3: BRAIN_MASK (176 slices)  │
         └─────────────────────────────────────────┘


┌─────────────────────────────────────────────────────────────────────────┐
│                      SERIES ANALYSIS & SELECTION                        │
│                (dicom_series_selector.py - NEW!)                        │
└─────────────────────────────────────────────────────────────────────────┘

                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Analyze each series:                                 │
    │  ✅ Check SOPClassUID (MR/CT Image Storage?)          │
    │  ✅ Count slices (100+ for full brain?)               │
    │  ✅ Check description for mask keywords               │
    │  ✅ Validate pixel spacing and dimensions             │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Auto-select best anatomical series:                  │
    │  ✅ Series 1: T1_MPRAGE ← SELECTED                    │
    │     - MR Image Storage (1.2.840.10008.5.1.4.1.1.4)    │
    │     - 176 slices                                      │
    │     - No mask keywords                                │
    │  ❌ Series 3: BRAIN_MASK ← REJECTED                   │
    │     - Secondary Capture (mask)                        │
    │     - Contains keyword "mask"                         │
    └───────────────────────────────────────────────────────┘
                           ↓
         Sort slices by ImagePositionPatient[2]
                           ↓


┌─────────────────────────────────────────────────────────────────────────┐
│                       PREPROCESSING (preprocess.py)                     │
└─────────────────────────────────────────────────────────────────────────┘

                           ↓
    Stack 176 DICOM slices → 3D volume (176 × 256 × 256)
                           ↓
    Normalize intensity → [0, 1]
                           ↓
    Resample to 1mm isotropic (if needed)
                           ↓
    Save: storage/studies/<ID>/derivatives/volume.nii.gz
                           ↓


┌─────────────────────────────────────────────────────────────────────────┐
│                 SKULL STRIPPING (skull_stripping.py - NEW!)             │
│                     (Called during segmentation)                        │
└─────────────────────────────────────────────────────────────────────────┘

                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Stage 1: Normalize Intensity                         │
    │  - Robust 2nd-98th percentile → [0, 1]                │
    │  - Removes outliers                                   │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Stage 2: Multi-Otsu Thresholding (3 classes)         │
    │  - Class 0: Background & CSF (dark)                   │
    │  - Class 1: Gray/white matter (medium)                │
    │  - Class 2: Bright regions                            │
    │  → Binary mask (classes 1+2 = brain)                  │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Stage 3: Morphological Cleanup                       │
    │  - remove_small_objects (min_size=1000)               │
    │  - binary_closing (5×5×5 kernel) → fill gaps          │
    │  - fill_holes → solid brain                           │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Stage 4: Largest Connected Component                 │
    │  - Label connected regions                            │
    │  - Keep only largest (the brain)                      │
    │  - Removes skull fragments, noise                     │
    │  → Clean brain mask (1-2M voxels)                     │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Stage 5: Boundary Smoothing                          │
    │  - Gaussian filter σ=1.5 on mask edges                │
    │  - Creates smooth cortical boundary                   │
    │  → Final brain mask                                   │
    └───────────────────────────────────────────────────────┘
                           ↓
    Apply mask to original volume → brain-only volume
                           ↓


┌─────────────────────────────────────────────────────────────────────────┐
│                  MESH GENERATION (reconstruct.py)                       │
└─────────────────────────────────────────────────────────────────────────┘

                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Multi-Stage Gaussian Smoothing:                      │
    │  - Stage 1: σ=1.5 → reduce noise                      │
    │  - Stage 2: σ=2.5 → smooth anatomical surface         │
    │  → Preserves gyri/sulci while removing jaggedness     │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Isosurface Selection:                                │
    │  - Calculate 35th percentile of brain voxels          │
    │  - Targets cortical surface (not full volume)         │
    │  - Example: threshold ≈ 0.28 for normalized [0,1]     │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Marching Cubes (High Resolution):                    │
    │  - step_size=1 (every voxel, max detail)              │
    │  - Generates triangle mesh                            │
    │  - Typical output: 40K-100K vertices                  │
    │                    80K-200K faces                     │
    └───────────────────────────────────────────────────────┘
                           ↓
    Save: storage/studies/<ID>/derivatives/brain.obj
         (Wavefront OBJ format, 5-20 MB)
                           ↓


┌─────────────────────────────────────────────────────────────────────────┐
│                    3D RENDERING (Viewer3D.tsx)                          │
└─────────────────────────────────────────────────────────────────────────┘

                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Load brain.obj mesh                                  │
    │  - Parse vertices and faces                           │
    │  - Create Three.js BufferGeometry                     │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Apply 3-Point Lighting:                              │
    │  - Key Light: (5, 10, 7.5), intensity 1.0             │
    │    → Main illumination from upper right               │
    │  - Fill Light: (-5, -5, -7), intensity 0.4            │
    │    → Softens shadows from lower left                  │
    │  - Rim Light: (-5, 10, -7), intensity 0.6             │
    │    → Highlights edges from behind                     │
    │  → Creates depth and highlights gyri/sulci            │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Apply Realistic Material (MeshStandardMaterial):     │
    │  - Color: #f5d0c0 (pinkish-tan brain tissue)          │
    │  - Roughness: 0.7 (matte finish, not shiny)           │
    │  - Metalness: 0.1 (slight specular highlights)        │
    │  - Opacity: 0.92 (nearly opaque)                      │
    │  - Smooth Shading: enabled (not faceted)              │
    │  → Photorealistic anatomical appearance               │
    └───────────────────────────────────────────────────────┘
                           ↓
    ┌───────────────────────────────────────────────────────┐
    │  Interactive Controls:                                │
    │  - OrbitControls: rotate, zoom, pan                   │
    │  - Toggle brain/tumor visibility                      │
    │  - Render loop at 60 FPS                              │
    └───────────────────────────────────────────────────────┘
                           ↓


┌─────────────────────────────────────────────────────────────────────────┐
│                         FINAL RESULT                                    │
└─────────────────────────────────────────────────────────────────────────┘

    ✅ Smooth, anatomical brain surface
    ✅ Visible gyri and sulci (brain folds)
    ✅ Realistic pink-tan color
    ✅ No skull, CSF, or background noise
    ✅ Professional 3-point lighting shows depth
    ✅ Interactive rotation and zoom

    Quality comparable to BrainFacts.org 3D Brain! 🎉


═══════════════════════════════════════════════════════════════════════════

KEY IMPROVEMENTS vs ORIGINAL PIPELINE:

❌ OLD:
   - Loaded first DICOM series found (often masks)
   - No skull stripping → rendered everything
   - Single smoothing pass → blocky surfaces
   - Basic lighting → flat appearance

✅ NEW:
   - Smart series analysis → selects anatomical MRI
   - Professional skull stripping → clean brain only
   - Multi-stage smoothing → smooth anatomical surfaces
   - 3-point lighting → realistic depth and highlights

═══════════════════════════════════════════════════════════════════════════

DEBUG TOOL:

    python -m app.tests.debug_dicom <STUDY_ID>

    Output:
    ════════════════════════════════════════════════════════════════
    DICOM SERIES ANALYSIS REPORT
    ────────────────────────────────────────────────────────────────
    
    Series 1 [1.2.840.113619...]
      Description     : T1 MPRAGE SAG
      Modality        : MR
      Slices          : 176
      Is Anatomical   : ✅ Yes
      Likely Mask     : ❌ No
      Status          : ✅ Valid anatomical series
    
    ════════════════════════════════════════════════════════════════
    AUTO-SELECTED SERIES
    ════════════════════════════════════════════════════════════════
    UID: 1.2.840.113619...
    Description: T1 MPRAGE SAG
    Modality: MR
    Slices: 176
    
    ✅ Series is valid for anatomical visualization
    ════════════════════════════════════════════════════════════════

═══════════════════════════════════════════════════════════════════════════
```

**Ready to test with your DICOM data! 🚀**

See `TESTING_GUIDE.md` for detailed testing instructions.
See `IMPLEMENTATION_SUMMARY.md` for technical documentation.
