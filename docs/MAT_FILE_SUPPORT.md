# .mat File Support for 3D Brain Rendering

## Overview

The system now supports MATLAB `.mat` files containing brain MRI volumes with comprehensive validation to ensure only complete anatomical whole-brain data is used for rendering.

## ✅ Supported .mat File Types

### 1. **Anatomical Brain Volumes** (PRIMARY for mesh generation)
- **Full-brain MRI scans** (T1, T2, FLAIR sequences)
- **Typical shapes**: ~(150-256, 150-256, 150-256) voxels
- **Continuous intensity values** (100+ unique values)
- **Wide intensity range** (>100 gray levels)
- **Minimum size**: 100×100×100 voxels (~1M voxels)

### 2. **Segmentation Masks** (OVERLAY only - NOT rendered alone)
- Binary or multi-label segmentation results
- Same dimensions as corresponding anatomical volume
- Used for tumor/ROI overlay on top of brain surface
- **NEVER used as primary mesh** - always requires anatomical volume

---

## 🔍 Automatic File Validation

When you upload a `.mat` file, the system:

1. **Analyzes all variables** in the file
2. **Classifies each** as: `anatomical`, `mask`, `small`, or `invalid`
3. **Validates dimensions** - rejects < 100×100×100 voxels
4. **Checks intensity distribution** - distinguishes MRI from masks
5. **Auto-selects best volume** if multiple anatomical arrays found
6. **Detects orientation issues** and corrects if needed

---

## 📋 .mat File Structure Examples

### ✅ VALID - Single Anatomical Volume

```matlab
% Structure:
brain_volume: [176 × 256 × 256 double]  % Main MRI data
spacing: [1.0, 1.0, 1.0]                % Optional: voxel size in mm
```

**Result**: Auto-loads `brain_volume` for mesh generation

---

### ✅ VALID - Volume + Mask

```matlab
% Structure:
T1_brain: [182 × 218 × 182 double]      % Anatomical MRI
tumor_mask: [182 × 218 × 182 uint8]     % Segmentation overlay
voxel_size: [1.0, 1.0, 1.0]
```

**Result**: 
- Uses `T1_brain` for brain mesh
- Uses `tumor_mask` as overlay (red tumor on brain surface)

---

### ✅ VALID - Multiple Sequences (Auto-selects)

```matlab
% Structure:
T1_mprage: [256 × 256 × 176 single]     % T1-weighted
T2_flair: [256 × 256 × 44 single]       % T2 FLAIR (fewer slices)
```

**Result**: Auto-selects `T1_mprage` (more slices, larger volume)

---

### ❌ INVALID - Mask Only

```matlab
% Structure:
segmentation: [182 × 218 × 182 uint8]   % Only 0, 1, 2 values
labels: [182 × 218 × 182 uint8]         % Only discrete labels
```

**Error**: 
```
❌ No valid anatomical brain volume found
   This file contains only segmentation masks/labels
   Please upload the original anatomical MRI scan
```

---

### ❌ INVALID - Partial/Small Volume

```matlab
% Structure:
roi_crop: [50 × 50 × 30 double]         % Too small for whole brain
```

**Error**:
```
❌ All volumes are too small for whole-brain coverage
   Expected: at least 100×100×100 voxels
```

---

## 🧠 Classification Logic

### How the system distinguishes anatomical vs. mask:

| Feature | Anatomical Volume | Mask/Segmentation |
|---------|-------------------|-------------------|
| **Unique values** | >100 (continuous) | <20 (discrete labels) |
| **Intensity range** | >100 gray levels | <10 (binary/few classes) |
| **Data type** | float32/float64 | uint8/int16 |
| **Variable name** | `brain`, `volume`, `mri` | `mask`, `seg`, `label`, `roi` |
| **Voxel count** | >2M typical | Matches anatomical |

---

## 📐 Orientation Handling

The system automatically detects and corrects orientation:

1. **Identifies smallest dimension** (typically superior-inferior axis)
2. **Transposes if needed** to standard RAS/LAS orientation
3. **Logs corrections**: "⚠️ Reoriented volume: (256,256,180) → (180,256,256)"

---

## 🔧 Preprocessing Pipeline for .mat Files

```python
# Automatic workflow when .mat file is uploaded:

1. Upload → Saved as upload.mat
2. Click "Preprocess" →
   a. Analyze all variables in .mat
   b. Validate anatomical volume exists
   c. Check dimensions (min 100³ voxels)
   d. Verify whole-brain coverage
   e. Extract recommended volume
   f. Fix orientation if needed
   g. Convert to NIfTI (volume.nii.gz)
   h. Resample to 1mm isotropic
   i. Normalize intensity (z-score)
   j. Save preprocessed volume

3. Click "Segment" → (uses volume.nii.gz)
4. View 3D → Mesh from anatomical volume
```

---

## ⚠️ Common Errors & Solutions

### Error: "No valid anatomical brain volume found"

**Cause**: File contains only masks/labels or partial data

**Solution**: 
- Upload the **original MRI scan** (`.mat` file containing raw brain imaging data)
- Ensure variable contains continuous intensity values (not binary mask)
- Check variable is at least 100×100×100 voxels

---

### Error: "All volumes are too small for whole-brain coverage"

**Cause**: Data is cropped ROI or single slice

**Solution**:
- Upload **complete whole-brain scan** (not cropped region)
- Typical brain: ~150-256 slices covering entire head
- Verify `.mat` file contains 3D volume, not 2D slice

---

### Warning: "Only X intensity peak found (expected 2-3)"

**Cause**: Data may be preprocessed/skull-stripped already, or low contrast

**Impact**: Processing continues, but mesh quality may vary

**Solution**: Use original unprocessed MRI if available

---

## 🧪 Testing with Reference Data

### Option 1: Public Brain Atlas .mat Files

Download from:
- **FreeSurfer**: [https://surfer.nmr.mgh.harvard.edu/](https://surfer.nmr.mgh.harvard.edu/)
- **SPM12**: [https://www.fil.ion.ucl.ac.uk/spm/](https://www.fil.ion.ucl.ac.uk/spm/)
- **MNI152 Template**: [http://www.bic.mni.mcgill.ca/ServicesAtlases/ICBM152NLin2009](http://www.bic.mni.mcgill.ca/ServicesAtlases/ICBM152NLin2009)

### Option 2: Convert NIfTI to .mat for Testing

```matlab
% In MATLAB:
nii = niftiread('brain.nii.gz');
brain_volume = double(nii);
save('test_brain.mat', 'brain_volume');
```

---

## 📊 Expected Output

### Good .mat File Analysis Output:

```
======================================================================
ANALYZING .mat FILE FOR BRAIN DATA
======================================================================
File: patient_T1_brain.mat

Found 2 data variables:
  ✅ brain:
      Shape: (176, 256, 256)
      Type: float32
      Classification: anatomical
      Voxels: 11,534,336

  ⚠️  tumor_seg:
      Shape: (176, 256, 256)
      Type: uint8
      Classification: mask
      Voxels: 11,534,336

✅ RECOMMENDED VOLUME: brain
   Shape: (176, 256, 256)
   Value range: [0.00, 4095.50]

📋 Found 1 segmentation mask(s):
   - tumor_seg (will be used as overlay, not primary mesh)
======================================================================

📂 Loading anatomical volume: brain
   Shape: (176, 256, 256)
   Range: [0.00, 4095.50]
   Non-zero voxels: 8,234,567
✅ Volume loaded successfully
```

---

## 🎯 Best Practices

### For Uploading .mat Files:

✅ **DO**:
- Upload **raw/preprocessed MRI volumes** (T1/T2/FLAIR)
- Include **anatomical scan AND mask** in same file (if available)
- Use **descriptive variable names** (`brain_T1`, `mri_volume`, etc.)
- Provide **spacing/voxel_size** metadata if available
- Ensure **whole-brain coverage** (not cropped ROIs)

❌ **DON'T**:
- Upload mask-only files without anatomical data
- Use tiny cropped regions (<100³ voxels)
- Mix 2D slices instead of proper 3D array
- Upload 4D timeseries without extracting single volume first

---

## 🔬 Variable Naming Conventions

### Recognized Anatomical Names (priority order):
1. `brain`, `brain_volume`, `volume`
2. `T1`, `T1_brain`, `t1_mprage`
3. `T2`, `T2_flair`, `flair`
4. `mri`, `scan`, `image`
5. `data`, `img`, `vol`

### Recognized Mask Names (used as overlay):
1. `mask`, `segmentation`, `seg`
2. `tumor_mask`, `lesion_mask`
3. `roi`, `labels`, `atlas`
4. `tissue_seg`, `brain_mask`

---

## 💡 Advanced: Multi-Variable Files

If your `.mat` file contains multiple volumes:

```matlab
% Example: Multiple sequences
data.T1 = T1_volume;        % [256 × 256 × 176]
data.T2 = T2_volume;        % [256 × 256 × 176]
data.FLAIR = FLAIR_volume;  % [256 × 256 × 44]
data.mask = tumor_mask;     % [256 × 256 × 176]
save('multi_seq.mat', '-struct', 'data');
```

**System behavior**:
1. Analyzes all 4 variables
2. Classifies: T1, T2, FLAIR as `anatomical`, mask as `mask`
3. Scores: T1=highest (most slices, best name)
4. **Auto-selects T1** for mesh generation
5. Uses `mask` as tumor overlay

---

## 🚀 Full Workflow Example

```bash
# 1. User uploads: patient_brain.mat
#    Contains: brain_T1 [182×218×182 float], tumor [182×218×182 uint8]

# 2. System validates:
✅ Anatomical volume found: brain_T1
📋 Mask found: tumor (overlay)
✅ Valid whole-brain (7.2M voxels)

# 3. Preprocessing:
- Loads brain_T1 → volume.nii.gz
- Loads tumor → mask.nii.gz
- Resamples to 1mm isotropic
- Normalizes intensity

# 4. Segmentation (optional):
- Uses existing mask.nii.gz from .mat file

# 5. 3D Rendering:
- Brain surface: Generated from volume.nii.gz with skull stripping
- Tumor overlay: Red mesh from mask.nii.gz
- Controls: Wireframe, opacity, camera presets work perfectly
```

---

## 🔗 Integration with Existing Pipeline

The `.mat` support integrates seamlessly:

| Format | Entry Point | Processing | Output |
|--------|-------------|------------|--------|
| **.mat** | `mat_io.py` → `preprocess.py` | Load → Validate → Convert to NIfTI | `volume.nii.gz` + `mask.nii.gz` |
| **DICOM** | `dicom_io.py` → `preprocess.py` | Read series → Stack → Resample | `volume.nii.gz` |
| **NIfTI** | Direct → `preprocess.py` | Load → Validate → Resample | `volume.nii.gz` |

All formats converge to **same NIfTI volume**, then use:
- `skull_stripping.py` → Extract brain
- `reconstruct.py` → Generate mesh
- `Viewer3D.tsx` → Render with controls

---

## ✅ Quality Assurance Checklist

Before uploading `.mat` files, verify:

- [ ] Contains 3D array (not 2D slices or 4D timeseries)
- [ ] Dimensions: At least 100×100×100 voxels
- [ ] Whole-brain coverage (not ROI crop)
- [ ] Continuous intensity values (not binary 0/1)
- [ ] Anatomical MRI data (not just segmentation mask)
- [ ] Proper orientation (system will auto-correct if needed)
- [ ] Variable names are descriptive (optional but helpful)

---

## 📞 Support & Troubleshooting

If you encounter issues:

1. **Check analysis output** in console for detailed classification
2. **Verify file contains anatomical data** (not mask-only)
3. **Inspect variable names** - rename if using generic names
4. **Test with reference atlas** first (FreeSurfer, SPM12)
5. **Convert to NIfTI** if `.mat` validation fails:
   ```matlab
   niftiwrite(brain_volume, 'brain.nii.gz');
   ```

---

**Status**: ✅ **Production Ready** - Comprehensive validation, error handling, and orientation correction implemented.
