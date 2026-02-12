import { useEffect, useMemo, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { slicePngUrl, studyStatus, sliceAnalytics, type SliceAnalytics } from '../api/client'
import Header from '../components/Header'
import ValidationMetricsCard from '../components/ValidationMetricsCard'

const planes = ['axial', 'coronal', 'sagittal'] as const

type Plane = typeof planes[number]

export default function Study() {
  const { id } = useParams()
  const [plane, setPlane] = useState<Plane>('axial')
  const [index, setIndex] = useState<number>(0)
  const [overlay, setOverlay] = useState(false)
  const [windowVal, setWindowVal] = useState<number | ''>('')
  const [levelVal, setLevelVal] = useState<number | ''>('')
  const [maxIndex, setMaxIndex] = useState<number>(100)
  const [hasMesh, setHasMesh] = useState<boolean>(false)
  const [volumeShape, setVolumeShape] = useState<[number, number, number] | null>(null)
  const [analytics, setAnalytics] = useState<SliceAnalytics | null>(null)
  const [tumorSlices, setTumorSlices] = useState<number[]>([])
  const [loadingAnalytics, setLoadingAnalytics] = useState(false)

  const imgUrl = useMemo(() => {
    const url = id ? slicePngUrl(
      id,
      plane,
      index,
      overlay,
      typeof windowVal === 'number' ? windowVal : undefined,
      typeof levelVal === 'number' ? levelVal : undefined,
    ) : ''
    console.log('Generated image URL:', url)
    return url
  }, [id, plane, index, overlay, windowVal, levelVal])

  useEffect(() => {
    // Reset index to middle when plane changes
    if (volumeShape) {
      const maxIdx = plane === 'axial' ? volumeShape[0] - 1 :
                     plane === 'coronal' ? volumeShape[1] - 1 :
                     volumeShape[2] - 1
      setMaxIndex(maxIdx)
      setIndex(Math.floor(maxIdx / 2))
    }
  }, [plane, volumeShape])

  useEffect(() => {
    // Fetch volume shape and mesh status
    if (!id) return
    studyStatus(id).then(s => {
      setHasMesh(s.has_mesh)
      if (s.volume_shape && s.volume_shape.length === 3) {
        const shape = s.volume_shape as [number, number, number]
        setVolumeShape(shape)
        // Set initial max index for axial plane (z-axis)
        setMaxIndex(shape[0] - 1)
        setIndex(Math.floor(shape[0] / 2))
      }
    }).catch(() => {})
  }, [id])

  // Load slice analytics when plane or index changes
  useEffect(() => {
    if (!id) return
    setLoadingAnalytics(true)
    sliceAnalytics(id, plane)
      .then(data => {
        const currentSlice = data.analytics.find(a => a.slice_index === index)
        setAnalytics(currentSlice || null)
        if (plane === 'axial') {
          setTumorSlices(data.tumor_slices)
        }
      })
      .catch(() => setAnalytics(null))
      .finally(() => setLoadingAnalytics(false))
  }, [id, plane, index])

  const jumpToFirstTumor = () => {
    if (tumorSlices.length > 0) {
      setIndex(tumorSlices[0])
    }
  }

  const jumpToNextTumor = () => {
    const next = tumorSlices.find(s => s > index)
    if (next !== undefined) setIndex(next)
  }

  const jumpToPrevTumor = () => {
    const prev = [...tumorSlices].reverse().find(s => s < index)
    if (prev !== undefined) setIndex(prev)
  }

  if (!id) return <div className="container">Invalid study id</div>

  return (
    <>
      <Header />
      <div id="main" className="container">
        <div className="controls">
          <label>
            Plane:
            <select value={plane} onChange={e => setPlane(e.target.value as Plane)}>
              {planes.map(p => <option key={p} value={p}>{p}</option>)}
            </select>
          </label>
          <label>
            Slice:
            <input type="range" min={0} max={maxIndex} value={index} onChange={e => setIndex(parseInt(e.target.value))} />
            <input type="number" min={0} max={maxIndex} value={index} onChange={e => setIndex(Number(e.target.value))} style={{ width: 80 }} />
            <button className="btn secondary" onClick={() => setIndex(Math.floor(maxIndex/2))}>Center</button>
          </label>
          <label>
            Window:
            <input type="number" placeholder="auto" value={windowVal} onChange={e => setWindowVal(e.target.value === '' ? '' : Number(e.target.value))} style={{ width: 100 }} />
          </label>
          <label>
            Level:
            <input type="number" placeholder="auto" value={levelVal} onChange={e => setLevelVal(e.target.value === '' ? '' : Number(e.target.value))} style={{ width: 100 }} />
          </label>
          {plane === 'axial' && tumorSlices.length > 0 && (
            <>
              <button className="btn" onClick={jumpToFirstTumor} style={{ background: '#f44', color: '#fff', border: 'none' }}>
                🎯 First Tumor ({tumorSlices.length})
              </button>
              <button className="btn secondary" onClick={jumpToPrevTumor} disabled={!tumorSlices.find(s => s < index)}>
                ← Prev
              </button>
              <button className="btn secondary" onClick={jumpToNextTumor} disabled={!tumorSlices.find(s => s > index)}>
                Next →
              </button>
            </>
          )}
          <Link className="btn" to={`/study/${id}/3d`} aria-disabled={!hasMesh}>3D View</Link>
          <Link className="btn primary" to={`/study/${id}/mpr`} aria-disabled={!hasMesh}>MPR Viewer</Link>
        </div>

        {/* Slice Analysis Panel */}
        {analytics && (
          <div style={{
            marginBottom: 16,
            padding: 12,
            background: '#11151a',
            borderRadius: 8,
            border: '2px solid #44aaf f'
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <strong style={{ fontSize: '1.1em' }}>
                📊 Slice {index + 1} Analysis
              </strong>
              {analytics.anatomical_position && (
                <span style={{ 
                  fontSize: '0.9em', 
                  color: '#98a2b3',
                  padding: '4px 8px',
                  background: '#0a0a0a',
                  borderRadius: 4
                }}>
                  📍 {analytics.anatomical_position}
                </span>
              )}
            </div>
            
            <div style={{ 
              display: 'grid', 
              gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', 
              gap: 12 
            }}>
              <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Status</div>
                <div style={{ 
                  fontSize: '1.1em', 
                  fontWeight: 'bold',
                  color: analytics.has_tumor ? '#44aaff' : '#888'
                }}>
                  {analytics.has_tumor ? '● TUMOR DETECTED' : '○ No Tumor'}
                </div>
              </div>

              {analytics.has_tumor && analytics.lesion_count !== undefined && (
                <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                  <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Lesions</div>
                  <div style={{ fontSize: '1.1em', fontWeight: 'bold' }}>
                    {analytics.lesion_count}
                  </div>
                </div>
              )}

              {analytics.has_tumor && analytics.tumor_area_mm2 !== undefined && (
                <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                  <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Area</div>
                  <div style={{ fontSize: '1.1em', fontWeight: 'bold' }}>
                    {analytics.tumor_area_mm2.toFixed(1)} mm²
                  </div>
                  {analytics.tumor_percentage !== undefined && (
                    <div style={{ fontSize: '0.8em', opacity: 0.7 }}>
                      {analytics.tumor_percentage.toFixed(1)}% of slice
                    </div>
                  )}
                </div>
              )}

              {analytics.has_tumor && analytics.max_diameter_mm !== undefined && (
                <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                  <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Diameter</div>
                  <div style={{ fontSize: '1.1em', fontWeight: 'bold' }}>
                    {analytics.max_diameter_mm.toFixed(1)} mm
                  </div>
                </div>
              )}

              {analytics.has_tumor && analytics.severity && (
                <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                  <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Severity</div>
                  <div style={{ 
                    fontSize: '1.1em', 
                    fontWeight: 'bold',
                    color: analytics.severity === 'high' ? '#f44' : analytics.severity === 'moderate' ? '#fa0' : '#4f4'
                  }}>
                    {analytics.severity.toUpperCase()}
                  </div>
                </div>
              )}

              {analytics.has_tumor && analytics.mean_intensity !== undefined && (
                <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                  <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Intensity</div>
                  <div style={{ fontSize: '1em' }}>
                    Mean: {analytics.mean_intensity.toFixed(1)}
                  </div>
                  {analytics.min_intensity !== undefined && analytics.max_intensity !== undefined && (
                    <div style={{ fontSize: '0.85em', opacity: 0.7 }}>
                      Range: {analytics.min_intensity} - {analytics.max_intensity}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Validation Metrics Card */}
        <div style={{ marginBottom: 24 }}>
          <ValidationMetricsCard studyId={id} />
        </div>

        <div className="viewer-grid">
          <div className="viewer-main">
            <img 
              key={imgUrl} 
              src={imgUrl} 
              alt="slice"
              style={{ 
                background: 'white', 
                padding: '8px', 
                borderRadius: '4px',
                minWidth: '200px',
                minHeight: '200px'
              }}
              onError={(e) => console.error('Failed to load image:', imgUrl)}
              onLoad={() => console.log('Image loaded:', imgUrl)}
            />
          </div>
          <div className="thumbs">
            {(['axial','coronal','sagittal'] as Plane[]).map(tp => {
              const thumbUrl = id ? slicePngUrl(id, tp, index, overlay, typeof windowVal === 'number' ? windowVal : undefined, typeof levelVal === 'number' ? levelVal : undefined) : ''
              return (
                <div key={tp} className="thumb">
                  <div className="stack" style={{ justifyContent: 'space-between' }}>
                    <strong style={{ textTransform: 'capitalize' }}>{tp}</strong>
                    <button className="btn secondary" onClick={() => setPlane(tp)}>View</button>
                  </div>
                  <img 
                    key={thumbUrl}
                    src={thumbUrl} 
                    alt={`${tp} preview`}
                    onError={(e) => console.error('Failed to load thumbnail:', thumbUrl)}
                  />
                </div>
              )
            })}
          </div>
        </div>
      </div>
    </>
  )
}
