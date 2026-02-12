# Multiplanar Reconstruction (MPR) Viewer

## Overview

The MPR Viewer provides **true layer-by-layer brain and tumor analysis**, matching clinical radiology workflows used in OHIF, Horos, and hospital PACS systems.

### Key Features

✅ **Synchronized 2D/3D Navigation**
- Three orthogonal slice views (axial, coronal, sagittal)
- Interactive 3D mesh with crosshair showing current slice position
- Click-and-drag slice navigation with real-time updates

✅ **Layer-by-Layer Tumor Analysis**
- Toggle tumor overlay on/off per slice
- Scroll through volume to see exactly where tumor appears
- "Jump to Tumor" automatically navigates to segmentation center

✅ **Clinical Workflow Integration**
- Split-screen view (2D slices + 3D mesh)
- Quad view (all 4 viewports simultaneously)
- 3D-only mode for detailed mesh inspection

✅ **Interactive Controls**
- Independent opacity sliders for brain and tumor
- Crosshair visualization showing slice intersections in 3D
- Synchronized navigation between all viewports

---

## How It Works

### Backend (Already Implemented)

The backend **already analyzes tumor slice-by-slice** during segmentation:

1. **Slice-by-Slice Processing**
   ```python
   # The segmentation model (Otsu, nnU-Net, MONAI) processes each 2D slice
   # Then combines into 3D mask
   for z_slice in range(volume.shape[0]):
       slice_2d = volume[z_slice, :, :]
       tumor_slice = segment_slice(slice_2d)  # Layer-by-layer detection
       mask_3d[z_slice, :, :] = tumor_slice
   ```

2. **Slice Rendering Endpoint**
   ```
   GET /studies/{study_id}/slices?plane=axial&index=50&overlay_mask=true
   ```
   - Returns PNG image with tumor overlay (red mask)
   - Supports axial, coronal, sagittal planes
   - Window/level adjustment for contrast

3. **Tumor Extent Detection**
   ```
   GET /studies/{study_id}/tumor-extent
   ```
   - Returns which slices contain tumor
   - Format: `{"axial": {"min": 10, "max": 150, "center": 80}, ...}`
   - Used by "Jump to Tumor" feature

### Frontend (New MPR Viewer)

**File**: `frontend/src/pages/ViewerMPR.tsx`

**Route**: `/study/{id}/mpr`

**Three Layout Modes:**

1. **Split View** (default)
   - Left: 3 stacked orthogonal slices
   - Right: 3D mesh with crosshair
   - Best for clinical review

2. **Quad View**
   - 2×2 grid: axial, coronal, sagittal, 3D
   - PACS-style layout
   - Best for spatial orientation

3. **3D Only**
   - Full-screen 3D mesh
   - Best for presentation/teaching

---

## Usage Guide

### Accessing the MPR Viewer

1. Upload and process a study (DICOM, NIfTI, or TAR)
2. Wait for segmentation to complete
3. From the Study page, click **"MPR Viewer"** button
4. Or navigate directly to `/study/{study_id}/mpr`

### Navigation Controls

| Control | Action |
|---------|--------|
| **Slice Sliders** | Drag to scroll through layers |
| **Overlay Checkbox** | Toggle tumor mask on/off |
| **Jump to Tumor** | Auto-navigate to tumor center |
| **Crosshair Toggle** | Show/hide 3D slice position indicator |
| **Layout Dropdown** | Switch between Split/Quad/3D-only |
| **Opacity Sliders** | Adjust brain/tumor transparency |

### Keyboard Shortcuts (Planned)

- `Arrow Up/Down` - Next/previous axial slice
- `Arrow Left/Right` - Next/previous sagittal slice
- `Page Up/Down` - Next/previous coronal slice
- `O` - Toggle overlay
- `C` - Toggle crosshair
- `Space` - Jump to tumor
- `1`, `2`, `3` - Switch layout mode

---

## Technical Implementation

### Synchronized Navigation

The crosshair in 3D space updates in real-time as you scroll through slices:

```typescript
// Normalize slice indices to [-1, 1] range
const x = (sagittalIndex / volumeShape[2]) * 2 - 1
const y = (coronalIndex / volumeShape[1]) * 2 - 1
const z = (axialIndex / volumeShape[0]) * 2 - 1

// Position crosshair in 3D scene
crosshairRef.current.position.set(x * scale, y * scale, z * scale)
```

### Tumor Detection Per Slice

Backend computes tumor extent by finding non-zero voxels in segmentation mask:

```python
mask_arr = sitk.GetArrayFromImage(mask_img)  # (Z, Y, X)
tumor_indices = np.argwhere(mask_arr > 0)

extent = {
    "axial": {
        "min": int(tumor_indices[:, 0].min()),    # First slice with tumor
        "max": int(tumor_indices[:, 0].max()),    # Last slice with tumor
        "center": int(tumor_indices[:, 0].mean()) # Tumor centroid
    },
    # ... same for coronal and sagittal
}
```

### Overlay Rendering

The backend overlay service composites tumor mask onto grayscale slice:

```python
def render_slice_png(study_id, plane, index, overlay_mask=True):
    volume_slice = extract_slice(volume_3d, plane, index)
    mask_slice = extract_slice(mask_3d, plane, index)
    
    # Convert to RGB
    rgb_image = grayscale_to_rgb(volume_slice)
    
    if overlay_mask:
        # Red overlay for tumor
        rgb_image[mask_slice > 0] = [255, 0, 0]  # Red highlight
    
    return Image.fromarray(rgb_image)
```

---

## Clinical Workflow Example

### Typical Radiology Review Process

1. **Initial 3D Overview**
   - Open MPR viewer in Split mode
   - Review brain anatomy in 3D mesh
   - Check for obvious abnormalities

2. **Layer-by-Layer Analysis**
   - Click "Jump to Tumor" to navigate to segmentation
   - Scroll through axial slices to see tumor extent
   - Switch to coronal/sagittal to verify 3D shape

3. **Detailed Inspection**
   - Toggle overlay off to see native tissue contrast
   - Adjust brain opacity to see tumor inside
   - Use crosshair to correlate 2D and 3D positions

4. **Measurement & Reporting**
   - Note slice numbers where tumor appears
   - Check tumor extent (min/max slices)
   - Export screenshots with/without overlay

---

## Comparison to OHIF Viewer

| Feature | OHIF | Our MPR Viewer | Status |
|---------|------|----------------|--------|
| Multiplanar slices | ✅ | ✅ | Implemented |
| Overlay toggle | ✅ | ✅ | Implemented |
| 3D mesh view | ❌ | ✅ | **Better** |
| Synchronized navigation | ✅ | ✅ | Implemented |
| Jump to ROI | ✅ | ✅ | Implemented |
| Window/level | ✅ | ⚠️ | Study page only |
| Measurements | ✅ | ❌ | **TODO** |
| Annotations | ✅ | ❌ | **TODO** |
| DICOM metadata | ✅ | ❌ | **TODO** |

---

## Planned Enhancements

### Short-Term (Next Sprint)

- [ ] **Measurement tools**: Distance, area, volume calculation
- [ ] **Annotation**: Draw ROIs and add notes on slices
- [ ] **Cine mode**: Auto-scroll through slices (movie playback)
- [ ] **Slice thickness**: Adjust MIP/MinIP rendering

### Medium-Term

- [ ] **Multi-timepoint comparison**: Side-by-side before/after scans
- [ ] **Registration overlay**: Align pre-op and post-op volumes
- [ ] **Export report**: Generate PDF with annotated slices
- [ ] **Tablet optimization**: Touch gestures for slice navigation

### Long-Term

- [ ] **AI confidence heatmap**: Show per-voxel tumor probability
- [ ] **Growth tracking**: Measure tumor volume change over time
- [ ] **Treatment planning**: ROI for radiation dose calculation
- [ ] **VR mode**: Immersive 3D navigation with Quest/Vision Pro

---

## API Reference

### GET `/studies/{study_id}/slices`

**Query Parameters:**
- `plane` (string): "axial", "coronal", or "sagittal"
- `index` (int): Slice index (0 to max)
- `overlay_mask` (bool): Show tumor overlay (default: false)
- `window` (float, optional): Window width for contrast
- `level` (float, optional): Window center for brightness

**Returns:** PNG image (200 OK)

**Example:**
```
GET /studies/abc123/slices?plane=axial&index=50&overlay_mask=true
```

---

### GET `/studies/{study_id}/tumor-extent`

**Returns:** JSON with tumor extent per axis

**Response:**
```json
{
  "axial": {
    "min": 10,
    "max": 150,
    "center": 80
  },
  "coronal": {
    "min": 50,
    "max": 200,
    "center": 125
  },
  "sagittal": {
    "min": 40,
    "max": 210,
    "center": 125
  }
}
```

**Use Case:** "Jump to Tumor" feature

---

## Troubleshooting

### Slices Not Loading

**Symptom:** Blank images or 404 errors

**Solutions:**
1. Check that preprocessing completed successfully
2. Verify `volume.nii.gz` exists in study derivatives
3. Check browser console for API errors
4. Ensure slice index is within valid range (0 to max)

### Tumor Overlay Not Showing

**Symptom:** Only grayscale images, no red overlay

**Solutions:**
1. Check that segmentation completed successfully
2. Verify `mask.nii.gz` exists in study derivatives
3. Toggle "Overlay" checkbox on
4. Use "Jump to Tumor" to navigate to slices with segmentation

### 3D Mesh Not Loading

**Symptom:** Loading spinner doesn't disappear

**Solutions:**
1. Check that `brain.obj` and `tumor.obj` exist in study derivatives
2. Open browser Network tab to check for 404/500 errors
3. Try navigating to `/study/{id}/3d` directly
4. Check backend logs for mesh generation errors

### Crosshair Not Moving

**Symptom:** Crosshair stays in one position despite sliding

**Solutions:**
1. Toggle crosshair off and back on
2. Check that `volumeShape` is loaded (check browser console)
3. Refresh the page to reset scene state

---

## Performance Optimization

### Large Volumes (>500 MB)

- Slices are rendered on-demand (not preloaded)
- 3D mesh is decimated for web rendering
- Use "3D Only" mode to reduce memory usage

### Slow Network

- Slices are cached by browser
- Consider reducing image quality (backend setting)
- Use progressive loading (load lower resolution first)

### Low-End Devices

- Disable crosshair to reduce 3D rendering overhead
- Use Split mode instead of Quad (fewer viewports)
- Reduce brain opacity to decrease GPU load

---

## Developer Notes

### Adding New Planes

To add oblique planes (e.g., AC-PC aligned):

1. Update backend `overlay.py` to support custom plane extraction
2. Add plane option to frontend slice controls
3. Update crosshair geometry to show oblique intersection

### Custom Overlays

To overlay multiple segmentations (e.g., edema + tumor):

1. Modify `render_slice_png()` to accept `label` parameter
2. Add color mapping for each label (red=tumor, yellow=edema)
3. Update frontend to toggle layers independently

### Integration with OHIF

To embed OHIF viewer alongside MPR:

1. Install `@ohif/viewer` package
2. Create `ViewerOHIF.tsx` wrapper component
3. Add route `/study/{id}/ohif`
4. Pass DICOM metadata to OHIF via DICOMweb endpoint

---

## Summary

The MPR Viewer provides **clinical-grade layer-by-layer analysis** that:

✅ Matches real radiology workflows (PACS, OHIF, Horos)  
✅ Synchronizes 2D slice navigation with 3D mesh visualization  
✅ Enables precise tumor localization across all anatomical planes  
✅ Supports "Jump to Tumor" for rapid abnormality detection  
✅ Offers flexible layouts for different clinical scenarios  

**This feature bridges the gap between research-grade visualization and clinical diagnostic tools.**

---

*Last Updated: 2025-10-27*  
*Version: 1.0.0*  
*Author: AI-assisted development*
