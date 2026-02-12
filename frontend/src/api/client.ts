import axios, { AxiosProgressEvent } from 'axios'

// Create axios instance with extended timeout for large file uploads (30 minutes)
// This prevents timeout errors when uploading large DICOM ZIP files (3-5GB)
const api = axios.create({ 
  baseURL: '/api',
  timeout: 30 * 60 * 1000, // 30 minutes timeout
})

export type UploadProgress = {
  loaded: number
  total?: number
  percent?: number
}

export async function uploadStudy(formData: FormData) {
  const res = await api.post('/upload', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
  return res.data as { study_id: string }
}

// Upload with progress tracking and optional abort support
// For large files, bypass Vite proxy and upload directly to backend to avoid proxy timeouts
export async function uploadStudyWithProgress(
  formData: FormData,
  onProgress?: (p: UploadProgress) => void,
  signal?: AbortSignal,
) {
  // Bypass Vite proxy for uploads - go directly to backend
  const backendUrl = import.meta.env.DEV ? 'http://localhost:8000' : '';
  const uploadUrl = import.meta.env.DEV ? `${backendUrl}/upload` : '/api/upload';
  
  const res = await axios.post(uploadUrl, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 30 * 60 * 1000, // 30 minutes
    onUploadProgress: (evt: AxiosProgressEvent) => {
      const loaded = evt.loaded ?? 0
      const total = evt.total ?? undefined
      const percent = total ? Math.round((loaded / total) * 100) : undefined
      onProgress?.({ loaded, total, percent })
    },
    signal,
  })
  return res.data as { study_id: string }
}

export async function preprocess(studyId: string) {
  const res = await api.post(`/studies/${studyId}/preprocess`)
  return res.data
}

export async function segment(studyId: string) {
  const res = await api.post(`/studies/${studyId}/segment`)
  return res.data
}

export function slicePngUrl(
  studyId: string,
  plane: string,
  index?: number,
  overlay: boolean = true,
  windowVal?: number,
  levelVal?: number,
) {
  const url = new URL(`/studies/${studyId}/slices`, window.location.origin)
  if (plane) url.searchParams.set('plane', plane)
  if (index !== undefined) url.searchParams.set('index', String(index))
  // Always set overlay_mask parameter
  url.searchParams.set('overlay_mask', overlay ? 'true' : 'false')
  if (windowVal !== undefined) url.searchParams.set('window', String(windowVal))
  if (levelVal !== undefined) url.searchParams.set('level', String(levelVal))
  return '/api' + url.pathname + url.search
}

export function meshUrl(studyId: string, label: string = 'tumor') {
  return `/api/studies/${studyId}/mesh?label=${label}`
}

export async function studyStatus(studyId: string) {
  const res = await api.get(`/studies/${studyId}`)
  return res.data as { 
    study_id: string
    has_dicom: boolean
    has_volume: boolean
    has_mask: boolean
    has_mesh: boolean
    dicom_series_count?: number
    volume_shape?: number[]
  }
}

export async function storageHealth() {
  const res = await api.get('/health/storage')
  return res.data as { status: string; storage_root: string; free_space_gb: number }
}

export async function tumorExtent(studyId: string) {
  const res = await api.get(`/studies/${studyId}/tumor-extent`)
  return res.data as {
    axial: { min: number; max: number; center: number }
    coronal: { min: number; max: number; center: number }
    sagittal: { min: number; max: number; center: number }
  }
}

export type SliceAnalytics = {
  slice_index: number
  has_tumor: boolean
  anatomical_position?: string
  relative_position_percent?: number
  is_in_gap?: boolean
  tumor_area_mm2?: number
  tumor_area_pixels?: number
  tumor_percentage?: number
  lesion_count?: number
  max_diameter_mm?: number
  max_diameter_pixels?: number
  severity?: 'low' | 'moderate' | 'high'
  centroid?: number[]
  bounding_box?: {
    min_x: number
    max_x: number
    min_y: number
    max_y: number
  }
  mean_intensity?: number
  max_intensity?: number
  min_intensity?: number
  std_intensity?: number
}

export async function sliceAnalytics(studyId: string, plane: string) {
  const res = await api.get(`/studies/${studyId}/slice-analytics?plane=${plane}`)
  return res.data as {
    plane: string
    total_slices: number
    tumor_slices: number[]
    tumor_slice_count: number
    analytics: SliceAnalytics[]
  }
}

export type ScanCoverage = {
  coverage_type: 'full' | 'partial' | 'regional'
  total_slices: number
  estimated_brain_height_mm: number
  coverage_percentage: number
  slice_range: { start: number; end: number }
  anatomical_regions: string[]
  missing_regions: string[] | null
  tissue_presence: {
    first_brain_slice: number
    last_brain_slice: number
    brain_slice_count: number
    empty_top_slices: number
    empty_bottom_slices: number
  }
  quality_assessment: {
    is_complete_brain: boolean
    coverage_quality: 'complete' | 'good' | 'limited'
    recommendations: string[]
  }
}

export async function scanCoverage(studyId: string) {
  const res = await api.get(`/studies/${studyId}/scan-coverage`)
  return res.data as ScanCoverage
}

export type ValidationMetrics = {
  has_ground_truth: boolean
  message?: string
  dice_coefficient?: number
  iou_jaccard?: number
  sensitivity?: number
  specificity?: number
  precision?: number
  f1_score?: number
  true_positives?: number
  false_positives?: number
  true_negatives?: number
  false_negatives?: number
  predicted_volume_mm3?: number
  ground_truth_volume_mm3?: number
  volume_difference_mm3?: number
  volume_ratio?: number
  comparison_type?: string
  interpretation?: {
    dice_grade: string
    dice_description: string
    sensitivity_description: string
  }
}

export async function validationMetrics(studyId: string) {
  const res = await api.get(`/studies/${studyId}/validation-metrics`)
  return res.data as ValidationMetrics
}
