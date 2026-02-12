# Testing Guide: 3D Brain Visualization

This guide helps you **diagnose and fix** issues with fragmented, noisy, or non-anatomical 3D brain renders.

---

## ✅ What's Been Implemented

### 1. **Intelligent DICOM Series Selection**
The system now automatically:
- ✅ Analyzes all DICOM series in uploaded files
- ✅ Identifies anatomical MRI vs masks/overlays by SOPClassUID
- ✅ Rejects series with keywords: "mask", "seg", "roi", "overlay"
- ✅ Selects the largest anatomical series (MR/CT Image Storage) with 20+ slices
- ✅ Sorts slices by ImagePositionPatient for correct anatomical ordering
- ✅ Validates series quality before processing

**File:** `backend/app/services/dicom_series_selector.py`

### 2. **Professional Skull Stripping**
Extracts clean brain surfaces using a 5-stage pipeline:
1. Robust intensity normalization (2nd-98th percentile)
2. Multi-Otsu thresholding (3 classes) to separate brain from background
3. Morphological cleanup (remove small objects, close holes, fill gaps)
4. Largest connected component extraction (removes skull fragments)
5. Gaussian boundary smoothing (σ=1.5) for smooth cortical edges

**File:** `backend/app/services/skull_stripping.py`

### 3. **Enhanced Mesh Generation**
Professional anatomical brain surfaces:
- ✅ Multi-stage Gaussian smoothing (σ=1.5 → σ=2.5)
- ✅ Isosurface at 35th percentile (cortical surface, not full brain volume)
- ✅ High-resolution marching cubes (step_size=1 for detail)
- ✅ Fallback with morphological cleanup for difficult cases
- ✅ Visible gyri and sulci in 3D render

**File:** `backend/app/services/reconstruct.py`

### 4. **Professional 3D Rendering**
BrainFacts.org-quality visualization:
- ✅ 3-point lighting system (key + fill + rim)
- ✅ Realistic brain material (MeshStandardMaterial, #f5d0c0 color)
- ✅ Roughness 0.7, metalness 0.1, smooth shading
- ✅ Tumor with emissive red glow
- ✅ Interactive camera controls

**File:** `frontend/src/pages/Viewer3D.tsx`

---

## 🔍 Diagnostic Tools

### **1. Debug DICOM Series (Backend)**
Analyze what series were found and which was selected:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m app.tests.debug_dicom <STUDY_ID>
```

**Output:**
```
================================================================================
ANALYZING STUDY: f4f0a754-02ae-4558-b266-3b3c8935fce6
================================================================================

DICOM SERIES ANALYSIS REPORT
────────────────────────────────────────────────────────────────────────────────

Series 1 [1.2.840.113619.2.55.3.4...]
  Description     : T1 MPRAGE SAG
  Modality        : MR
  Slices          : 176
  Series Number   : 3
  SOP Class       : MR Image Storage
  Is Anatomical   : ✅ Yes
  Likely Mask     : ❌ No
  Status          : ✅ Valid anatomical series

Series 2 [1.2.840.113619.2.55.3.4...]
  Description     : BRAIN_MASK
  Modality        : MR
  Slices          : 176
  Series Number   : 301
  SOP Class       : Secondary Capture Image Storage
  Is Anatomical   : ❌ No
  Likely Mask     : ✅ Yes (keyword: mask)
  Status          : ⚠️  Likely a mask/overlay, not anatomical

════════════════════════════════════════════════════════════════════════════════

AUTO-SELECTED SERIES
════════════════════════════════════════════════════════════════════════════════
UID: 1.2.840.113619.2.55.3.4...
Description: T1 MPRAGE SAG
Modality: MR
Slices: 176
Series Number: 3

✅ Series is valid for anatomical visualization
════════════════════════════════════════════════════════════════════════════════
```

### **2. Regenerate Brain Mesh**
Test the new skull stripping + mesh generation on an existing study:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m app.tests.debug_dicom <STUDY_ID> --regenerate --force
```

**Output:**
```
🔧 Generating new brain mesh with enhanced pipeline...

BRAIN EXTRACTION (Skull Stripping):
  📊 Original volume shape: (176, 256, 256)
  📏 Intensity range: [0, 4095]
  🎯 Normalized to: [0.0, 1.0]
  🧮 Multi-Otsu threshold: [0.15, 0.42]
  🧹 Morphological cleanup complete
  🎯 Largest connected component: 1,234,567 voxels
  ✨ Boundary smoothed (σ=1.5)
  ✅ Brain mask extracted

MESH GENERATION (Brain):
  📊 Volume shape: (176, 256, 256)
  🔬 Brain voxels: 1,234,567
  📈 35th percentile threshold: 0.28
  ✨ Smoothing σ=1.5 → σ=2.5
  🔺 Marching cubes (step_size=1)
  ✅ Mesh: 45,678 vertices, 91,234 faces

✅ Brain mesh generated: /storage/studies/.../brain.obj
   Size: 12.3 MB
```

### **3. Frontend Series Metadata**
After preprocessing completes, the UI shows:

```
📊 Series Selected:
  ✅ T1 MPRAGE SAG
  📁 Modality: MR
  📋 Slices: 176
  🧠 Anatomical: Yes
  📂 Total series in upload: 3
```

---

## 🧪 Testing Workflow

### **Step 1: Upload DICOM**
1. Go to http://localhost:5173
2. Upload `DICOMs_08.zip` (3.5GB) from `E:\backup-downloads`
3. Wait for upload to complete (10-30 seconds with deferred processing)

### **Step 2: Watch Backend Logs**
The backend terminal should show:

```
INFO: DICOM series analysis starting...
INFO: Found 3 series
INFO:   Series 1: T1 MPRAGE SAG (176 slices) - MR Image Storage
INFO:   Series 2: T2 FLAIR (176 slices) - MR Image Storage
INFO:   Series 3: BRAIN_MASK (176 slices) - Secondary Capture
INFO: Auto-selected: T1 MPRAGE SAG (176 slices)
INFO: Preprocessing complete
```

### **Step 3: Check Series Metadata**
After preprocessing, the UI should display:
- ✅ Selected series description
- ✅ Modality (should be MR or CT)
- ✅ Slice count (should be 100+)
- ✅ "Anatomical: Yes" (not a mask)

### **Step 4: Trigger Segmentation**
Click "Segment" and watch for:

```
INFO: BRAIN EXTRACTION (Skull Stripping)
INFO:   Original volume: (176, 256, 256)
INFO:   Multi-Otsu threshold: [0.15, 0.42]
INFO:   Brain mask extracted: 1,234,567 voxels
INFO: MESH GENERATION (Brain)
INFO:   35th percentile threshold: 0.28
INFO:   Smoothing σ=1.5 → σ=2.5
INFO:   Mesh: 45,678 vertices
```

### **Step 5: Verify 3D Visualization**
Open "3D View" and check:
- ✅ **Smooth, anatomical brain surface** (not blocky/fragmented)
- ✅ **Visible gyri and sulci** (brain folds)
- ✅ **Realistic pink-tan color** (#f5d0c0, not gray)
- ✅ **Depth from 3-point lighting** (highlights on curves)
- ✅ **No skull fragments** (clean brain extraction)
- ✅ **Smooth shading** (not faceted)

---

## 🐛 Common Issues & Fixes

### **Issue 1: "No suitable anatomical series found"**

**Symptom:** Upload contains only masks, PET, or non-image series

**Diagnosis:**
```powershell
python -m app.tests.debug_dicom <STUDY_ID>
```

Look for:
- ❌ All series marked as "Likely Mask: Yes"
- ❌ Series with SOPClassUID other than MR/CT Image Storage
- ❌ Series with <20 slices

**Fix:**
- Upload a different DICOM set containing full anatomical MRI (T1/T2) or CT
- Check that ZIP contains raw DICOM files, not just masks/overlays

---

### **Issue 2: Wrong series selected (mask instead of MRI)**

**Symptom:** 3D render shows fragmented or binary-looking structures

**Diagnosis:**
```powershell
python -m app.tests.debug_dicom <STUDY_ID>
```

Look for:
- Selected series has "mask", "seg", or "roi" in description
- Selected series is Secondary Capture (not MR Image Storage)

**Fix:**
- The auto-selector should reject these, but if it doesn't:
- File a bug with the series UID and description
- Backend needs keyword filtering enhancement

---

### **Issue 3: Blank or white slices**

**Symptom:** 2D slice viewer shows all-white or all-black images

**Diagnosis:**
- Check if selected series has valid pixel data
- Check intensity histogram (should have brain tissue peak around middle values)

**Fix:**
```powershell
python -m app.tests.debug_dicom <STUDY_ID>
```
- Look at "Intensity range" in output
- If range is [0, 0] or [4095, 4095], series has invalid data
- Try different upload or different series selection

---

### **Issue 4: Blocky/noisy 3D mesh**

**Symptom:** Brain looks fragmented, jagged, or has lots of holes

**Diagnosis:**
- Check if skull stripping is working
- Check if smoothing is applied

**Regenerate mesh:**
```powershell
python -m app.tests.debug_dicom <STUDY_ID> --regenerate --force
```

**Look for:**
- "Brain mask extracted: X voxels" (should be ~1-2M for full brain)
- "Smoothing σ=1.5 → σ=2.5" (should show multi-stage smoothing)
- "Mesh: X vertices" (should be 40K-100K for good detail)

**Fix:**
- If brain mask is too small (<500K voxels), Otsu threshold may be wrong
- If no smoothing applied, check `reconstruct.py` for errors
- Backend should fall back to morphological cleanup if skull stripping fails

---

### **Issue 5: No 3D mesh generated**

**Symptom:** "Open 3D" button disabled, no brain.obj file

**Diagnosis:**
```powershell
python -m app.tests.debug_dicom <STUDY_ID> --regenerate
```

**Look for errors:**
- "Failed to extract brain mask"
- "Marching cubes failed"
- "No surface voxels found"

**Fix:**
- Volume may be all zeros or all background
- Try different series selection
- Check preprocessing logs for errors

---

## 📋 Quick Reference

### **Backend Commands**
```powershell
# Activate environment
cd backend
.\.venv\Scripts\Activate.ps1

# Analyze series
python -m app.tests.debug_dicom <STUDY_ID>

# Regenerate brain mesh
python -m app.tests.debug_dicom <STUDY_ID> --regenerate --force

# Run backend (if not running)
python -m uvicorn app.main:app --reload --port 8000 --timeout-keep-alive 600
```

### **Frontend Commands**
```powershell
# Run frontend (if not running)
cd frontend
npm run dev
```

### **Study IDs**
Find study IDs in:
- `storage/studies/` directory names
- Backend terminal output after upload
- URL after upload completes

### **File Locations**
- **DICOM files:** `storage/studies/<STUDY_ID>/dicom/`
- **Processed volume:** `storage/studies/<STUDY_ID>/derivatives/volume.nii.gz`
- **Brain mesh:** `storage/studies/<STUDY_ID>/derivatives/brain.obj`
- **Tumor mesh:** `storage/studies/<STUDY_ID>/derivatives/tumor.obj`

---

## 🎯 Expected Results

### **For a Good Anatomical MRI Upload:**

1. **Series Analysis:**
   - ✅ 1-3 anatomical series found (T1, T2, FLAIR)
   - ✅ Auto-selected series has 100+ slices
   - ✅ SOPClassUID is MR/CT Image Storage
   - ✅ No "mask" keywords in description

2. **Preprocessing:**
   - ✅ Volume shape: (150-200, 200-300, 200-300)
   - ✅ Intensity normalized to [0, 1]
   - ✅ Slices sorted by ImagePositionPatient

3. **Skull Stripping:**
   - ✅ Brain mask extracted: 1-2M voxels
   - ✅ Morphological cleanup complete
   - ✅ Largest connected component isolated

4. **Mesh Generation:**
   - ✅ 40K-100K vertices
   - ✅ Multi-stage smoothing applied
   - ✅ Mesh file 5-20 MB

5. **3D Visualization:**
   - ✅ Smooth anatomical brain surface
   - ✅ Visible gyri/sulci detail
   - ✅ Realistic lighting and color
   - ✅ No skull or CSF visible

---

## 📚 Reference Implementation

The implementation follows these medical imaging best practices:

1. **Series Selection:**
   - DICOM Standard PS3.3 (SOPClassUID filtering)
   - Reject non-image storage classes
   - Prioritize largest anatomical series

2. **Skull Stripping:**
   - FSL BET (Brain Extraction Tool) methodology
   - Multi-Otsu thresholding (Otsu 1979, Liao 2001)
   - Morphological operations (Soille 2003)

3. **Surface Extraction:**
   - Marching Cubes (Lorensen & Cline 1987)
   - Gaussian smoothing for noise reduction
   - Isosurface at tissue-background boundary

4. **Visualization:**
   - Three.js standard practices
   - 3-point lighting (key-fill-rim)
   - Physically-based materials (PBR)

---

## 🆘 Getting Help

If you still see fragmented/noisy renders after following this guide:

1. **Run full diagnostics:**
   ```powershell
   python -m app.tests.debug_dicom <STUDY_ID>
   ```

2. **Share the output** including:
   - Series analysis report
   - Selected series UID and description
   - Validation messages
   - Brain extraction logs
   - Mesh generation logs

3. **Include screenshots:**
   - Upload page showing series metadata
   - 2D slice viewer (all 3 planes)
   - 3D viewer showing the issue

4. **Check study ID matches:**
   - Backend logs show correct study ID
   - Frontend URL matches study ID
   - Files exist in `storage/studies/<STUDY_ID>/`

---

## ✅ Success Criteria

**You have a working 3D brain visualization when:**

- ✅ Series analysis shows anatomical MRI selected (not mask)
- ✅ Skull stripping extracts 1-2M brain voxels
- ✅ Mesh generation produces 40K+ vertices
- ✅ 3D viewer shows smooth, anatomical brain surface
- ✅ Gyri and sulci are visible
- ✅ No skull fragments or holes
- ✅ Realistic lighting and colors

**Compare your result to:** [BrainFacts.org 3D Brain](https://www.brainfacts.org/3d-brain)

If your visualization matches this quality, the pipeline is working correctly! 🎉
