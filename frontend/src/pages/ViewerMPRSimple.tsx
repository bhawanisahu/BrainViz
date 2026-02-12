import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { slicePngUrl, studyStatus, sliceAnalytics, scanCoverage } from '../api/client'
import Header from '../components/Header'

type Plane = 'axial' | 'coronal' | 'sagittal'

/**
 * Simplified MPR Viewer - Reliable 3-plane viewing with scan coverage info
 */
export default function ViewerMPRSimple() {
  const { id } = useParams()
  
  // Volume & navigation state
  const [volumeShape, setVolumeShape] = useState<[number, number, number] | null>(null)
  const [axialIndex, setAxialIndex] = useState<number>(0)
  const [coronalIndex, setCoronalIndex] = useState<number>(0)
  const [sagittalIndex, setSagittalIndex] = useState<number>(0)
  const [overlay] = useState(false) // Overlay disabled by default
  
  // Scan coverage & analytics
  const [coverage, setCoverage] = useState<any>(null)
  const [axialAnalytics, setAxialAnalytics] = useState<any>(null)
  const [currentSliceInfo, setCurrentSliceInfo] = useState<any>(null)

  // Load study metadata
  useEffect(() => {
    if (!id) return
    
    // Load study status
    studyStatus(id).then(s => {
      if (s.volume_shape && s.volume_shape.length === 3) {
        const shape = s.volume_shape as [number, number, number]
        setVolumeShape(shape)
        // Center all planes
        setAxialIndex(Math.floor(shape[0] / 2))
        setCoronalIndex(Math.floor(shape[1] / 2))
        setSagittalIndex(Math.floor(shape[2] / 2))
      }
    }).catch(err => console.error('Failed to fetch study status:', err))
    
    // Load scan coverage
    scanCoverage(id).then(cov => {
      setCoverage(cov)
      console.log('Scan coverage:', cov)
    }).catch(err => console.warn('Failed to fetch scan coverage:', err))
    
    // Load axial analytics for anatomical position info
    sliceAnalytics(id, 'axial').then(analytics => {
      setAxialAnalytics(analytics)
      console.log('Axial analytics:', analytics)
      console.log('Tumor slices:', analytics.tumor_slices)
    }).catch(err => console.warn('Failed to fetch slice analytics:', err))
  }, [id])
  
  // Update current slice info when axial index changes
  useEffect(() => {
    if (!axialAnalytics) return
    const sliceData = axialAnalytics.analytics?.find((a: any) => a.slice_index === axialIndex)
    setCurrentSliceInfo(sliceData || null)
    console.log('Current slice info for axial', axialIndex, ':', sliceData)
  }, [axialIndex, axialAnalytics])

  // Keyboard navigation
  useEffect(() => {
    if (!volumeShape) return

    const handleKeyDown = (e: KeyboardEvent) => {
      switch (e.key) {
        case 'ArrowUp':
          e.preventDefault()
          setAxialIndex(prev => Math.max(prev - 1, 0))
          break
        case 'ArrowDown':
          e.preventDefault()
          setAxialIndex(prev => Math.min(prev + 1, volumeShape[0] - 1))
          break
        case 'ArrowLeft':
          e.preventDefault()
          setSagittalIndex(prev => Math.max(prev - 1, 0))
          break
        case 'ArrowRight':
          e.preventDefault()
          setSagittalIndex(prev => Math.min(prev + 1, volumeShape[2] - 1))
          break
        case 'PageUp':
          e.preventDefault()
          setCoronalIndex(prev => Math.min(prev + 1, volumeShape[1] - 1))
          break
        case 'PageDown':
          e.preventDefault()
          setCoronalIndex(prev => Math.max(prev - 1, 0))
          break
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [volumeShape])

  if (!id) return <div className="container">Invalid study ID</div>

  const maxIndices = volumeShape ? {
    axial: volumeShape[0] - 1,
    coronal: volumeShape[1] - 1,
    sagittal: volumeShape[2] - 1
  } : { axial: 100, coronal: 100, sagittal: 100 }

  // Jump to tumor slice handlers
  const jumpToNextTumorSlice = () => {
    if (!axialAnalytics?.tumor_slices) return
    const tumorSlices = axialAnalytics.tumor_slices
    const nextTumor = tumorSlices.find((s: number) => s > axialIndex)
    if (nextTumor !== undefined) {
      setAxialIndex(nextTumor)
    }
  }

  const jumpToPrevTumorSlice = () => {
    if (!axialAnalytics?.tumor_slices) return
    const tumorSlices = axialAnalytics.tumor_slices
    const prevTumor = [...tumorSlices].reverse().find((s: number) => s < axialIndex)
    if (prevTumor !== undefined) {
      setAxialIndex(prevTumor)
    }
  }

  const jumpToFirstTumorSlice = () => {
    if (!axialAnalytics?.tumor_slices || axialAnalytics.tumor_slices.length === 0) return
    setAxialIndex(axialAnalytics.tumor_slices[0])
  }

  return (
    <>
      <Header />
      <div className="container" style={{ maxWidth: '100%', padding: '16px' }}>
        {/* Coverage Warning Banner */}
        {coverage && coverage.coverage_type !== 'full' && (
          <div style={{
            background: coverage.coverage_type === 'partial' ? '#fff3e0' : '#ffebee',
            border: `2px solid ${coverage.coverage_type === 'partial' ? '#ff9800' : '#f44336'}`,
            borderRadius: 4,
            padding: 12,
            marginBottom: 12,
          }}>
            <strong>
              {coverage.coverage_type === 'partial' && '⚠️ Partial Brain Scan'}
              {coverage.coverage_type === 'regional' && '⚠️ Regional/Focused Scan'}
              {coverage.coverage_type === 'limited' && '❌ Limited Coverage'}
            </strong>
            <div style={{ marginTop: 4, fontSize: '0.9em' }}>
              Coverage: {coverage.coverage_percentage}% 
              ({coverage.estimated_brain_height_mm}mm of ~{coverage.quality_assessment?.coverage_quality === 'complete' ? 180 : 180}mm expected)
              {coverage.missing_regions?.length > 0 && (
                <div style={{ marginTop: 4 }}>
                  Missing: {coverage.missing_regions.join(', ')}
                </div>
              )}
            </div>
          </div>
        )}
        
        {/* Controls */}
        <div className="controls" style={{ marginBottom: 16, flexWrap: 'wrap' }}>
          <Link className="btn" to={`/study/${id}`}>← Study</Link>
          {volumeShape && (
            <span style={{ marginLeft: 16, color: '#888', fontSize: '0.9em' }}>
              Axial: {axialIndex + 1}/{volumeShape[0]} | 
              Coronal: {coronalIndex + 1}/{volumeShape[1]} | 
              Sagittal: {sagittalIndex + 1}/{volumeShape[2]}
            </span>
          )}
          {currentSliceInfo && (
            <span style={{ marginLeft: 16, color: '#555', fontWeight: 'bold', fontSize: '0.9em' }}>
              📍 {currentSliceInfo.anatomical_position}
              {currentSliceInfo.is_in_gap && ' (outside coverage)'}
            </span>
          )}
          
          {/* Tumor Navigation Buttons */}
          {axialAnalytics?.tumor_slices && axialAnalytics.tumor_slices.length > 0 && (
            <div style={{ display: 'flex', gap: 8, marginLeft: 'auto', flexWrap: 'wrap' }}>
              <button 
                className="btn secondary" 
                onClick={jumpToFirstTumorSlice}
                style={{ background: '#f44', color: '#fff', border: 'none', padding: '8px 12px' }}
              >
                🎯 First Tumor ({axialAnalytics.tumor_slices.length} slices)
              </button>
              <button 
                className="btn secondary" 
                onClick={jumpToPrevTumorSlice}
                disabled={!axialAnalytics.tumor_slices.some((s: number) => s < axialIndex)}
                style={{ padding: '8px 12px' }}
              >
                ← Prev
              </button>
              <button 
                className="btn secondary" 
                onClick={jumpToNextTumorSlice}
                disabled={!axialAnalytics.tumor_slices.some((s: number) => s > axialIndex)}
                style={{ padding: '8px 12px' }}
              >
                Next →
              </button>
            </div>
          )}
        </div>

        {/* 3-Column Layout */}
        <div style={{ 
          display: 'grid', 
          gridTemplateColumns: '1fr 1fr 1fr', 
          gap: 12, 
          minHeight: '500px',
          marginBottom: 16
        }}>
          {/* Axial */}
          <div style={{ 
            border: currentSliceInfo?.is_in_gap ? '2px solid #f44' : '2px solid #4af', 
            borderRadius: 8, 
            padding: 8, 
            background: currentSliceInfo?.is_in_gap ? '#1a0000' : '#0a0a0a',
            display: 'flex',
            flexDirection: 'column'
          }}>
            <div style={{ 
              display: 'flex', 
              justifyContent: 'space-between', 
              alignItems: 'center', 
              marginBottom: 8 
            }}>
              <strong style={{ color: currentSliceInfo?.is_in_gap ? '#f44' : '#4af' }}>
                AXIAL {currentSliceInfo?.is_in_gap && '(GAP)'}
              </strong>
              <span style={{ fontSize: '0.85em', opacity: 0.7 }}>
                {axialIndex + 1} / {maxIndices.axial + 1}
              </span>
            </div>
            {currentSliceInfo?.has_tumor && (
              <div style={{
                background: currentSliceInfo.severity === 'high' ? '#f44' : 
                           currentSliceInfo.severity === 'moderate' ? '#fa0' : '#4af',
                color: '#fff',
                padding: '4px 8px',
                borderRadius: 4,
                fontSize: '0.85em',
                marginBottom: 4,
                textAlign: 'center'
              }}>
                ● TUMOR ({currentSliceInfo.lesion_count} lesion{currentSliceInfo.lesion_count > 1 ? 's' : ''}, 
                {currentSliceInfo.max_diameter_mm?.toFixed(1)}mm, {currentSliceInfo.severity?.toUpperCase()})
              </div>
            )}
            
            {/* Slider with tumor indicators */}
            <div style={{ position: 'relative', marginBottom: 8 }}>
              {/* Tumor tick marks */}
              {axialAnalytics?.tumor_slices && axialAnalytics.tumor_slices.map((tumorSlice: number) => {
                const position = (tumorSlice / maxIndices.axial) * 100
                return (
                  <div 
                    key={tumorSlice}
                    style={{
                      position: 'absolute',
                      left: `${position}%`,
                      top: 0,
                      width: 2,
                      height: 8,
                      background: '#f44',
                      borderRadius: 1,
                      pointerEvents: 'none',
                      zIndex: 1
                    }}
                  />
                )
              })}
              
              <input 
                type="range" 
                min={0} 
                max={maxIndices.axial} 
                value={axialIndex} 
                onChange={e => setAxialIndex(Number(e.target.value))}
                style={{ width: '100%' }}
              />
            </div>
            <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '400px' }}>
              <img 
                src={slicePngUrl(id, 'axial', axialIndex, overlay)} 
                alt="Axial" 
                style={{ 
                  maxWidth: '100%', 
                  maxHeight: '400px', 
                  objectFit: 'contain',
                  background: '#000',
                  borderRadius: 4,
                  opacity: currentSliceInfo?.is_in_gap ? 0.5 : 1
                }} 
              />
            </div>
          </div>

          {/* Coronal */}
          <div style={{ 
            border: '2px solid #4f4', 
            borderRadius: 8, 
            padding: 8, 
            background: '#0a0a0a',
            display: 'flex',
            flexDirection: 'column'
          }}>
            <div style={{ 
              display: 'flex', 
              justifyContent: 'space-between', 
              alignItems: 'center', 
              marginBottom: 8 
            }}>
              <strong style={{ color: '#4f4' }}>CORONAL</strong>
              <span style={{ fontSize: '0.85em', opacity: 0.7 }}>
                {coronalIndex + 1} / {maxIndices.coronal + 1}
              </span>
            </div>
            <input 
              type="range" 
              min={0} 
              max={maxIndices.coronal} 
              value={coronalIndex} 
              onChange={e => setCoronalIndex(Number(e.target.value))}
              style={{ width: '100%', marginBottom: 8 }}
            />
            <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '400px' }}>
              <img 
                src={slicePngUrl(id, 'coronal', coronalIndex, overlay)} 
                alt="Coronal" 
                style={{ 
                  maxWidth: '100%', 
                  maxHeight: '400px', 
                  objectFit: 'contain',
                  background: '#000',
                  borderRadius: 4
                }} 
              />
            </div>
          </div>

          {/* Sagittal */}
          <div style={{ 
            border: '2px solid #f4f', 
            borderRadius: 8, 
            padding: 8, 
            background: '#0a0a0a',
            display: 'flex',
            flexDirection: 'column'
          }}>
            <div style={{ 
              display: 'flex', 
              justifyContent: 'space-between', 
              alignItems: 'center', 
              marginBottom: 8 
            }}>
              <strong style={{ color: '#f4f' }}>SAGITTAL</strong>
              <span style={{ fontSize: '0.85em', opacity: 0.7 }}>
                {sagittalIndex + 1} / {maxIndices.sagittal + 1}
              </span>
            </div>
            <input 
              type="range" 
              min={0} 
              max={maxIndices.sagittal} 
              value={sagittalIndex} 
              onChange={e => setSagittalIndex(Number(e.target.value))}
              style={{ width: '100%', marginBottom: 8 }}
            />
            <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '400px' }}>
              <img 
                src={slicePngUrl(id, 'sagittal', sagittalIndex, overlay)} 
                alt="Sagittal" 
                style={{ 
                  maxWidth: '100%', 
                  maxHeight: '400px', 
                  objectFit: 'contain',
                  background: '#000',
                  borderRadius: 4
                }} 
              />
            </div>
          </div>
        </div>

        {/* Slice Analysis Panel */}
        <div style={{
          marginTop: 12,
          padding: 12,
          background: '#11151a',
          borderRadius: 8,
          border: currentSliceInfo?.has_tumor ? '2px solid #4af' : '1px solid #1f2937'
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <strong style={{ fontSize: '1.1em' }}>
              📊 Slice {axialIndex + 1} Analysis
            </strong>
            {currentSliceInfo?.anatomical_position && (
              <span style={{ 
                fontSize: '0.9em', 
                color: '#98a2b3',
                padding: '4px 8px',
                background: '#0a0a0a',
                borderRadius: 4
              }}>
                📍 {currentSliceInfo.anatomical_position}
              </span>
            )}
          </div>

          {!axialAnalytics ? (
            <div style={{ padding: 16, textAlign: 'center', color: '#98a2b3' }}>
              ⏳ Loading slice analytics...
            </div>
          ) : !currentSliceInfo ? (
            <div style={{ padding: 16, textAlign: 'center', color: '#98a2b3' }}>
              ℹ️ No analysis data for this slice
            </div>
          ) : currentSliceInfo.has_tumor ? (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 12 }}>
                {/* Tumor Status */}
                <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                  <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Status</div>
                  <div style={{ fontSize: '1.2em', fontWeight: 'bold', color: '#4af' }}>
                    ● TUMOR DETECTED
                  </div>
                </div>

                {/* Lesion Count */}
                {currentSliceInfo.lesion_count && (
                  <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                    <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Lesion Count</div>
                    <div style={{ fontSize: '1.2em', fontWeight: 'bold' }}>
                      {currentSliceInfo.lesion_count} {currentSliceInfo.lesion_count === 1 ? 'lesion' : 'lesions'}
                    </div>
                  </div>
                )}

                {/* Tumor Area */}
                {currentSliceInfo.tumor_area_mm2 && (
                  <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                    <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Tumor Area</div>
                    <div style={{ fontSize: '1.2em', fontWeight: 'bold' }}>
                      {currentSliceInfo.tumor_area_mm2.toFixed(1)} mm²
                    </div>
                    <div style={{ fontSize: '0.8em', opacity: 0.7 }}>
                      {currentSliceInfo.tumor_percentage?.toFixed(1)}% of slice
                    </div>
                  </div>
                )}

                {/* Max Diameter */}
                {currentSliceInfo.max_diameter_mm && (
                  <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                    <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Max Diameter</div>
                    <div style={{ fontSize: '1.2em', fontWeight: 'bold' }}>
                      {currentSliceInfo.max_diameter_mm.toFixed(1)} mm
                    </div>
                  </div>
                )}

                {/* Severity */}
                {currentSliceInfo.severity && (
                  <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                    <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Severity</div>
                    <div style={{ 
                      fontSize: '1.2em', 
                      fontWeight: 'bold',
                      color: currentSliceInfo.severity === 'high' ? '#f44' :
                             currentSliceInfo.severity === 'moderate' ? '#fa0' : '#4af'
                    }}>
                      {currentSliceInfo.severity.toUpperCase()}
                    </div>
                  </div>
                )}

                {/* Intensity Stats */}
                {currentSliceInfo.mean_intensity && (
                  <div style={{ padding: 8, background: '#0a0a0a', borderRadius: 4 }}>
                    <div style={{ fontSize: '0.85em', color: '#98a2b3', marginBottom: 4 }}>Intensity</div>
                    <div style={{ fontSize: '1em' }}>
                      Mean: {currentSliceInfo.mean_intensity.toFixed(1)}
                    </div>
                    <div style={{ fontSize: '0.85em', opacity: 0.7 }}>
                      Range: {currentSliceInfo.min_intensity?.toFixed(0)} - {currentSliceInfo.max_intensity?.toFixed(0)}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div style={{ 
                padding: 16, 
                textAlign: 'center', 
                color: '#98a2b3',
                background: '#0a0a0a',
                borderRadius: 4
              }}>
                {currentSliceInfo?.is_in_gap ? (
                  <>
                    <div style={{ fontSize: '1.2em', marginBottom: 4 }}>⚠️ Outside Brain Coverage</div>
                    <div style={{ fontSize: '0.9em' }}>This slice is outside the scanned region</div>
                  </>
                ) : (
                  <>
                    <div style={{ fontSize: '1.2em', marginBottom: 4 }}>✓ No Tumor Detected</div>
                    <div style={{ fontSize: '0.9em' }}>This slice appears normal</div>
                  </>
                )}
              </div>
            )}
        </div>

        {/* Help text */}
        <div style={{ marginTop: 8, fontSize: '0.85em', opacity: 0.7, textAlign: 'center' }}>
          💡 Use arrow keys (↑↓←→) to navigate axial/sagittal | Page Up/Down for coronal | Tumor overlay always enabled
        </div>
      </div>
    </>
  )
}
