import { useCallback, useEffect, useState } from 'react'
import { uploadStudyWithProgress, preprocess, segment, storageHealth } from '../api/client'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header'
import Spinner from '../components/Spinner'
import ProgressBar from '../components/ProgressBar'

export default function Upload() {
  const [files, setFiles] = useState<FileList | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [drag, setDrag] = useState(false)
  const [health, setHealth] = useState<{ storage_root: string; free_space_gb: number } | null>(null)
  const [progress, setProgress] = useState<number>(0)
  const [step, setStep] = useState<'idle' | 'upload' | 'preprocess' | 'segment' | 'done' | 'error'>('idle')
  const [abortCtrl, setAbortCtrl] = useState<AbortController | null>(null)
  const [seriesMetadata, setSeriesMetadata] = useState<any>(null)
  const [scanAnalysis, setScanAnalysis] = useState<any>(null)
  const [dicomValidation, setDicomValidation] = useState<any>(null)
  const navigate = useNavigate()

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!files || files.length === 0) return
    setBusy(true)
    setMessage('Uploading files...')
    setStep('upload')
    setProgress(0)
    const fd = new FormData()
    // Backend expects 'file' (singular), not 'files'
    // For multiple files, we'll upload the first one (or combine into ZIP on backend)
    fd.append('file', files[0])
    try {
      const controller = new AbortController()
      setAbortCtrl(controller)
      const up = await uploadStudyWithProgress(fd, (p) => setProgress(p.percent ?? 0), controller.signal)
      setMessage('Preprocessing volume...')
      setStep('preprocess')
      const prepResult = await preprocess(up.study_id)
      // Store series metadata if available
      if (prepResult?.series_metadata) {
        setSeriesMetadata(prepResult.series_metadata)
        console.log('Series metadata:', prepResult.series_metadata)
      }
      // Store scan analysis if available
      if (prepResult?.scan_analysis) {
        setScanAnalysis(prepResult.scan_analysis)
        console.log('Scan analysis:', prepResult.scan_analysis)
      }
      // Store DICOM validation if available
      if (prepResult?.dicom_validation) {
        setDicomValidation(prepResult.dicom_validation)
        console.log('DICOM validation:', prepResult.dicom_validation)
      }
      setMessage('Running segmentation...')
      setStep('segment')
      await segment(up.study_id)
      setMessage('Done! Redirecting...')
      setStep('done')
      navigate(`/study/${up.study_id}`)
    } catch (err: any) {
      setStep('error')
      const status = err?.response?.status
      const detail = err?.response?.data?.detail
      const isCanceled = err?.code === 'ERR_CANCELED' || err?.message?.toLowerCase?.().includes('canceled')
      
      if (isCanceled) {
        setMessage('Upload canceled.')
      } else if (status === 507) {
        setMessage('Insufficient storage space on the server. Please free disk space or configure STORAGE_ROOT to a drive with more space.')
      } else if (status === 400 || status === 500) {
        // Show detailed error from backend
        setMessage(detail || err?.message || 'Processing failed. Please check the uploaded file format.')
      } else {
        setMessage(err?.message ?? 'Unexpected error during upload')
      }
    } finally {
      setAbortCtrl(null)
      setBusy(false)
    }
  }

  const onDrop = useCallback((evt: React.DragEvent<HTMLDivElement>) => {
    evt.preventDefault(); setDrag(false)
    if (evt.dataTransfer?.files && evt.dataTransfer.files.length > 0) {
      setFiles(evt.dataTransfer.files)
    }
  }, [])

  useEffect(() => {
    // Fetch storage health to surface STORAGE_ROOT and free space
    storageHealth()
      .then((h) => setHealth({ storage_root: h.storage_root, free_space_gb: h.free_space_gb }))
      .catch(() => setHealth(null))
  }, [])

  return (
    <>
      <Header />
      <div id="main" className="container">
        <div className="card">
          <h2>Upload DICOM Series</h2>
          {health && (
            <div className="note" style={{ marginBottom: 8 }}>
              Storage root: <code>{health.storage_root}</code> · Free: {health.free_space_gb.toFixed(1)} GB
            </div>
          )}
          <p className="note">Select multiple .dcm files or a single .zip containing one series.</p>
          <form onSubmit={onSubmit} className="stack-col" aria-describedby="upload-help" aria-live="polite">
            <div
              className={`dropzone ${drag ? 'drag' : ''}`}
              onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
              onDragLeave={() => setDrag(false)}
              onDrop={onDrop}
              role="region"
              aria-label="File upload area"
            >
              <div>
                {busy ? <Spinner size={20} /> : null} Drop files here or use the picker below
              </div>
            </div>
            <div className="stack">
              <input aria-describedby="upload-help" type="file" onChange={e => setFiles(e.target.files)} multiple />
              <button className="btn" disabled={busy || !files || files.length === 0} type="submit">
                {busy ? <>Processing...</> : <>Start processing</>}
              </button>
              {step === 'upload' && abortCtrl && (
                <button type="button" className="btn secondary" onClick={() => abortCtrl.abort()}>
                  Cancel upload
                </button>
              )}
            </div>
            <div id="upload-help" className="note">You can select multiple files; upload progress will be displayed below.</div>
            {files && files.length > 0 && (
              <div className="file-list">
                <strong>Selected:</strong>
                <ul>
                  {Array.from(files).slice(0, 5).map((f, i) => <li key={i}>{f.name}</li>)}
                  {files.length > 5 ? <li>+ {files.length - 5} more...</li> : null}
                </ul>
              </div>
            )}
            {/* Steps */}
            <ul className="steps" aria-label="Processing steps">
              <li className={`step ${step === 'upload' ? 'active' : ''} ${step !== 'idle' ? 'ready' : ''}`}>
                <span className="step__name">Upload</span>
                {step === 'upload' && <span className="step__status">in progress</span>}
                {step !== 'upload' && step !== 'idle' && <span className="step__status">done</span>}
              </li>
              <li className={`step ${step === 'preprocess' ? 'active' : ''} ${(step === 'preprocess' || step === 'segment' || step === 'done') ? 'ready' : ''}`}>
                <span className="step__name">Preprocess</span>
                {step === 'preprocess' && <span className="step__status">in progress</span>}
                {step === 'segment' || step === 'done' ? <span className="step__status">done</span> : null}
              </li>
              <li className={`step ${step === 'segment' ? 'active' : ''} ${step === 'done' ? 'ready' : ''}`}>
                <span className="step__name">Segment</span>
                {step === 'segment' && <span className="step__status">in progress</span>}
                {step === 'done' ? <span className="step__status">done</span> : null}
              </li>
            </ul>
            {step === 'upload' && (
              <ProgressBar value={progress} label={`Uploading ${progress}%`} aria-label="Upload progress" />
            )}
            {seriesMetadata && (
              <div className="note" style={{ background: '#f0f8ff', padding: '12px', borderRadius: '4px', marginTop: '8px' }}>
                <strong>📊 Series Selected:</strong>
                <div style={{ marginTop: '8px', fontFamily: 'monospace', fontSize: '0.9em' }}>
                  <div>✅ {seriesMetadata.description || 'No description'}</div>
                  <div>📁 Modality: {seriesMetadata.modality}</div>
                  <div>📋 Slices: {seriesMetadata.num_slices}</div>
                  <div>🧠 Anatomical: {seriesMetadata.is_anatomical ? 'Yes' : 'No'}</div>
                  {seriesMetadata.total_series_count > 1 && (
                    <div>📂 Total series in upload: {seriesMetadata.total_series_count}</div>
                  )}
                </div>
              </div>
            )}
            {dicomValidation && (
              <div className="note" style={{ 
                background: dicomValidation.has_valid_series ? '#e8f5e9' : '#ffebee',
                padding: '12px', 
                borderRadius: '4px', 
                marginTop: '8px',
                border: `2px solid ${dicomValidation.has_valid_series ? '#4caf50' : '#f44336'}`
              }}>
                <strong>
                  {dicomValidation.has_valid_series ? '✅ DICOM Validation Passed' : '❌ DICOM Validation Failed'}
                </strong>
                <div style={{ marginTop: '8px', fontSize: '0.95em' }}>
                  <div>📦 Found {dicomValidation.total_series} series, {dicomValidation.total_files} files</div>
                  
                  {dicomValidation.selected_series && (
                    <div style={{ marginTop: '8px', padding: '8px', background: 'rgba(255,255,255,0.5)', borderRadius: '4px' }}>
                      <strong>Selected Series:</strong>
                      <div style={{ marginTop: '4px', fontFamily: 'monospace', fontSize: '0.9em' }}>
                        <div>📝 {dicomValidation.selected_series.series_description}</div>
                        <div>🔢 {dicomValidation.selected_series.num_slices} slices</div>
                        <div>📐 Shape: {dicomValidation.selected_series.estimated_shape?.join(' × ')}</div>
                        <div>⭐ Quality: {dicomValidation.selected_series.quality_score?.toFixed(0)}%</div>
                      </div>
                    </div>
                  )}

                  {dicomValidation.errors?.length > 0 && (
                    <div style={{ marginTop: '8px', color: '#d32f2f' }}>
                      {dicomValidation.errors.map((err: string, i: number) => (
                        <div key={i}>• {err}</div>
                      ))}
                    </div>
                  )}

                  {dicomValidation.warnings?.length > 0 && (
                    <div style={{ marginTop: '8px', color: '#f57c00' }}>
                      {dicomValidation.warnings.map((warn: string, i: number) => (
                        <div key={i}>• {warn}</div>
                      ))}
                    </div>
                  )}

                  {dicomValidation.recommendations?.length > 0 && (
                    <div style={{ marginTop: '8px', padding: '8px', background: 'rgba(255,255,255,0.5)', borderRadius: '4px' }}>
                      <strong>💡 Recommendations:</strong>
                      {dicomValidation.recommendations.map((rec: string, i: number) => (
                        <div key={i} style={{ fontSize: '0.9em', marginTop: '4px' }}>• {rec}</div>
                      ))}
                    </div>
                  )}

                  {dicomValidation.series_list?.length > 1 && (
                    <details style={{ marginTop: '8px', fontSize: '0.9em' }}>
                      <summary style={{ cursor: 'pointer', fontWeight: 'bold' }}>
                        View all {dicomValidation.series_list.length} series
                      </summary>
                      <div style={{ marginTop: '8px', maxHeight: '200px', overflow: 'auto' }}>
                        {dicomValidation.series_list.map((series: any, i: number) => (
                          <div key={i} style={{ 
                            padding: '6px', 
                            marginTop: '4px',
                            background: 'rgba(0,0,0,0.1)', 
                            borderRadius: '4px',
                            fontFamily: 'monospace',
                            fontSize: '0.85em'
                          }}>
                            <div>{series.valid ? '✓' : '✗'} {series.series_description || 'Unknown'}</div>
                            <div style={{ opacity: 0.7 }}>
                              Slices: {series.num_slices} | 
                              {series.modality} | 
                              Quality: {series.quality_score?.toFixed(0)}%
                            </div>
                          </div>
                        ))}
                      </div>
                    </details>
                  )}
                </div>
              </div>
            )}
            {scanAnalysis && (
              <div className="note" style={{ 
                background: scanAnalysis.coverage?.coverage_type === 'full' ? '#e8f5e9' : 
                           scanAnalysis.coverage?.coverage_type === 'partial' ? '#fff3e0' : '#ffebee',
                padding: '12px', 
                borderRadius: '4px', 
                marginTop: '8px',
                border: `2px solid ${
                  scanAnalysis.coverage?.coverage_type === 'full' ? '#4caf50' : 
                  scanAnalysis.coverage?.coverage_type === 'partial' ? '#ff9800' : '#f44336'
                }`
              }}>
                <strong>🔍 Scan Completeness Analysis</strong>
                <div style={{ marginTop: '8px', fontSize: '0.95em' }}>
                  <div style={{ fontWeight: 'bold', marginBottom: '8px' }}>
                    {scanAnalysis.coverage?.coverage_type === 'full' && '✅ Complete Brain Scan'}
                    {scanAnalysis.coverage?.coverage_type === 'partial' && '⚠️ Partial Brain Coverage'}
                    {scanAnalysis.coverage?.coverage_type === 'regional' && '⚠️ Regional/Focused Scan'}
                    {scanAnalysis.coverage?.coverage_type === 'limited' && '❌ Limited Coverage'}
                    {' '}
                    ({scanAnalysis.coverage?.coverage_percentage}%)
                  </div>
                  
                  <div style={{ marginBottom: '8px' }}>
                    📏 Volume: {scanAnalysis.volume_shape?.join(' × ')} voxels<br />
                    📐 Slice thickness: {scanAnalysis.slice_thickness_mm}mm<br />
                    📊 Brain height: {scanAnalysis.coverage?.scanned_height_mm}mm
                  </div>

                  {scanAnalysis.anatomical_regions?.present?.length > 0 && (
                    <div style={{ marginBottom: '8px' }}>
                      <strong>✓ Imaged regions:</strong> {scanAnalysis.anatomical_regions.present.join(', ')}
                    </div>
                  )}
                  
                  {scanAnalysis.anatomical_regions?.missing?.length > 0 && (
                    <div style={{ marginBottom: '8px', color: '#d32f2f' }}>
                      <strong>⚠️ Missing regions:</strong> {scanAnalysis.anatomical_regions.missing.join(', ')}
                    </div>
                  )}

                  {scanAnalysis.has_gaps && (
                    <div style={{ marginBottom: '8px', color: '#d32f2f' }}>
                      <strong>⚠️ Gaps detected:</strong> {scanAnalysis.slice_gaps?.length} gap(s) in slice coverage
                    </div>
                  )}

                  {scanAnalysis.quality?.warnings?.length > 0 && (
                    <div style={{ marginTop: '12px', padding: '8px', background: 'rgba(255,255,255,0.5)', borderRadius: '4px' }}>
                      <strong>⚠️ Quality Warnings:</strong>
                      <ul style={{ marginTop: '4px', marginBottom: 0, paddingLeft: '20px' }}>
                        {scanAnalysis.quality.warnings.slice(0, 3).map((w: string, i: number) => (
                          <li key={i} style={{ fontSize: '0.9em' }}>{w}</li>
                        ))}
                        {scanAnalysis.quality.warnings.length > 3 && (
                          <li style={{ fontSize: '0.9em' }}>+ {scanAnalysis.quality.warnings.length - 3} more warnings</li>
                        )}
                      </ul>
                    </div>
                  )}

                  {scanAnalysis.recommendations?.length > 0 && (
                    <div style={{ marginTop: '12px', padding: '8px', background: 'rgba(255,255,255,0.5)', borderRadius: '4px' }}>
                      <strong>💡 Recommendations:</strong>
                      <ul style={{ marginTop: '4px', marginBottom: 0, paddingLeft: '20px' }}>
                        {scanAnalysis.recommendations.slice(0, 3).map((r: string, i: number) => (
                          <li key={i} style={{ fontSize: '0.9em' }}>{r}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </div>
            )}
            {message && (
              <div className="note" style={{
                whiteSpace: 'pre-wrap',
                fontFamily: step === 'error' ? 'monospace' : 'inherit',
                background: step === 'error' ? '#ffebee' : 'transparent',
                padding: step === 'error' ? '12px' : '0',
                borderRadius: step === 'error' ? '4px' : '0',
                border: step === 'error' ? '1px solid #f44336' : 'none',
                color: step === 'error' ? '#c62828' : 'inherit',
              }}>
                {message}
              </div>
            )}
          </form>
        </div>
      </div>
    </>
  )
}
