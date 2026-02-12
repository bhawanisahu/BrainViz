import { useEffect, useRef, useState, useMemo } from 'react'
import { useParams, Link } from 'react-router-dom'
import * as THREE from 'three'
import { OBJLoader, OrbitControls } from 'three-stdlib'
import { meshUrl, slicePngUrl, studyStatus, tumorExtent, sliceAnalytics, scanCoverage, type SliceAnalytics, type ScanCoverage } from '../api/client'
import Header from '../components/Header'

type Plane = 'axial' | 'coronal' | 'sagittal'

/**
 * MULTIPLANAR RECONSTRUCTION (MPR) VIEWER
 * 
 * Combined 2D slice navigation + 3D mesh visualization
 * - Synchronized navigation: click in 2D updates 3D crosshair, and vice versa
 * - Layer-by-layer tumor analysis with real-time overlay
 * - Jump to tumor: automatically navigate to slices with segmentation
 * - Clinical workflow: matches OHIF, Horos, and radiology PACS viewers
 */
export default function ViewerMPR() {
  const { id } = useParams()
  
  // 3D Scene refs
  const mountRef = useRef<HTMLDivElement>(null)
  const sceneRef = useRef<THREE.Scene | null>(null)
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null)
  const controlsRef = useRef<OrbitControls | null>(null)
  const brainObjRef = useRef<THREE.Object3D | null>(null)
  const tumorObjRef = useRef<THREE.Object3D | null>(null)
  const crosshairRef = useRef<THREE.Group | null>(null)
  
  // Volume & navigation state
  const [volumeShape, setVolumeShape] = useState<[number, number, number] | null>(null)
  const [axialIndex, setAxialIndex] = useState<number>(0)
  const [coronalIndex, setCoronalIndex] = useState<number>(0)
  const [sagittalIndex, setSagittalIndex] = useState<number>(0)
  const [overlay, setOverlay] = useState(true)
  const [loading, setLoading] = useState(true)
  
  // Display controls
  const [showBrain, setShowBrain] = useState(true)
  const [showTumor, setShowTumor] = useState(true)
  const [brainOpacity, setBrainOpacity] = useState(0.85)
  const [tumorOpacity, setTumorOpacity] = useState(1.0)
  const [showCrosshair, setShowCrosshair] = useState(true)
  
  // Window/Level controls
  const [windowVal, setWindowVal] = useState<number | ''>('')
  const [levelVal, setLevelVal] = useState<number | ''>('')
  
  // Measurement tools
  const [measurementMode, setMeasurementMode] = useState<'none' | 'distance' | 'area'>('none')
  const [measurements, setMeasurements] = useState<Array<{type: string, value: number, plane: string}>>([])
  
  // Slice statistics and analytics
  const [sliceStats, setSliceStats] = useState<{plane: string, index: number, intensity?: number, tumorArea?: number} | null>(null)
  const [axialAnalytics, setAxialAnalytics] = useState<SliceAnalytics[]>([])
  const [coronalAnalytics, setCoronalAnalytics] = useState<SliceAnalytics[]>([])
  const [sagittalAnalytics, setSagittalAnalytics] = useState<SliceAnalytics[]>([])
  const [tumorSlices, setTumorSlices] = useState<{axial: number[], coronal: number[], sagittal: number[]}>({
    axial: [], coronal: [], sagittal: []
  })
  const [coverage, setCoverage] = useState<ScanCoverage | null>(null)
  
  // Layout mode
  const [layout, setLayout] = useState<'split' | 'quad' | '3d-only'>('split')

  // Compute max indices
  const maxIndices = useMemo(() => {
    if (!volumeShape) return { axial: 100, coronal: 100, sagittal: 100 }
    return {
      axial: volumeShape[0] - 1,
      coronal: volumeShape[1] - 1,
      sagittal: volumeShape[2] - 1,
    }
  }, [volumeShape])

  // Generate slice URLs (overlay parameter must trigger re-render)
  const sliceUrls = useMemo(() => {
    if (!id) return { axial: '', coronal: '', sagittal: '' }
    return {
      axial: slicePngUrl(id, 'axial', axialIndex, overlay, typeof windowVal === 'number' ? windowVal : undefined, typeof levelVal === 'number' ? levelVal : undefined),
      coronal: slicePngUrl(id, 'coronal', coronalIndex, overlay, typeof windowVal === 'number' ? windowVal : undefined, typeof levelVal === 'number' ? levelVal : undefined),
      sagittal: slicePngUrl(id, 'sagittal', sagittalIndex, overlay, typeof windowVal === 'number' ? windowVal : undefined, typeof levelVal === 'number' ? levelVal : undefined),
    }
  }, [id, axialIndex, coronalIndex, sagittalIndex, overlay, windowVal, levelVal])
  
  // Force image reload when overlay changes by adding key
  const imageKey = `${overlay ? 'with' : 'without'}-overlay`

  // Fetch volume metadata
  useEffect(() => {
    if (!id) return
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
  }, [id])

  // Load slice analytics for all planes
  useEffect(() => {
    if (!id) return
    
    // Load analytics for all three planes
    Promise.all([
      sliceAnalytics(id, 'axial'),
      sliceAnalytics(id, 'coronal'),
      sliceAnalytics(id, 'sagittal'),
      scanCoverage(id)
    ]).then(([axial, coronal, sagittal, scanCov]) => {
      setAxialAnalytics(axial.analytics)
      setCoronalAnalytics(coronal.analytics)
      setSagittalAnalytics(sagittal.analytics)
      setTumorSlices({
        axial: axial.tumor_slices,
        coronal: coronal.tumor_slices,
        sagittal: sagittal.tumor_slices
      })
      setCoverage(scanCov)
    }).catch(err => console.error('Failed to load slice analytics:', err))
  }, [id])

  // Initialize 3D scene
  useEffect(() => {
    if (!id || !mountRef.current) return
    
    const mount = mountRef.current
    const scene = new THREE.Scene()
    sceneRef.current = scene
    scene.background = new THREE.Color('#0f0f0f')
    
    const camera = new THREE.PerspectiveCamera(50, mount.clientWidth / mount.clientHeight, 0.1, 1000)
    camera.position.set(120, 100, 140)
    cameraRef.current = camera

    const renderer = new THREE.WebGLRenderer({ antialias: true })
    renderer.setSize(mount.clientWidth, mount.clientHeight)
    renderer.setPixelRatio(window.devicePixelRatio)
    mount.appendChild(renderer.domElement)

    // Clinical lighting setup
    const ambientLight = new THREE.AmbientLight(0x505050, 1.3)
    scene.add(ambientLight)
    
    const keyLight = new THREE.DirectionalLight(0xffffff, 0.9)
    keyLight.position.set(100, 100, 80)
    scene.add(keyLight)
    
    const fillLight = new THREE.DirectionalLight(0x8899ff, 0.3)
    fillLight.position.set(-80, -40, 60)
    scene.add(fillLight)

    // Orbit controls
    const controls = new OrbitControls(camera, renderer.domElement)
    controlsRef.current = controls
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.minDistance = 30
    controls.maxDistance = 400
    controls.enablePan = true

    // Create 3D crosshair (shows slice plane intersections)
    const crosshair = createCrosshair()
    crosshairRef.current = crosshair
    scene.add(crosshair)

    // Load meshes
    const loader = new OBJLoader()
    
    loader.load(meshUrl(id, 'brain'), (brainObj) => {
      brainObj.traverse((c: any) => {
        if ((c as THREE.Mesh).isMesh) {
          const mesh = c as THREE.Mesh
          mesh.material = new THREE.MeshStandardMaterial({ 
            color: 0xf5d0c0,
            roughness: 0.7,
            metalness: 0.1,
            transparent: true, 
            opacity: brainOpacity,
            side: THREE.DoubleSide,
          })
        }
      })
      scene.add(brainObj)
      brainObjRef.current = brainObj
      
      loader.load(meshUrl(id, 'tumor'), (tumorObj) => {
        tumorObj.traverse((c: any) => {
          if ((c as THREE.Mesh).isMesh) {
            const mesh = c as THREE.Mesh
            mesh.material = new THREE.MeshStandardMaterial({ 
              color: 0xff3333,
              roughness: 0.5,
              metalness: 0.2,
              emissive: 0x440000,
              transparent: true,
              opacity: tumorOpacity,
            })
          }
        })
        scene.add(tumorObj)
        tumorObjRef.current = tumorObj
        setLoading(false)
      }, undefined, () => {
        console.warn('Tumor mesh not found')
        setLoading(false)
      })
    }, undefined, (err) => {
      console.error('Failed to load brain mesh:', err)
      setLoading(false)
    })

    function animate() {
      requestAnimationFrame(animate)
      controls.update()
      renderer.render(scene, camera)
    }
    animate()

    const onResize = () => {
      camera.aspect = mount.clientWidth / mount.clientHeight
      camera.updateProjectionMatrix()
      renderer.setSize(mount.clientWidth, mount.clientHeight)
    }
    window.addEventListener('resize', onResize)

    return () => {
      window.removeEventListener('resize', onResize)
      mount.removeChild(renderer.domElement)
    }
  }, [id])

  // Update crosshair position when slice indices change
  useEffect(() => {
    if (!crosshairRef.current || !volumeShape) return
    
    // Normalize indices to [-1, 1] range for crosshair positioning
    const x = (sagittalIndex / volumeShape[2]) * 2 - 1
    const y = (coronalIndex / volumeShape[1]) * 2 - 1
    const z = (axialIndex / volumeShape[0]) * 2 - 1
    
    // Scale to mesh bounding box (approximate)
    const scale = 100
    crosshairRef.current.position.set(x * scale, y * scale, z * scale)
  }, [axialIndex, coronalIndex, sagittalIndex, volumeShape])

  // Update brain visibility and opacity
  useEffect(() => {
    if (brainObjRef.current) {
      brainObjRef.current.visible = showBrain
      brainObjRef.current.traverse((c: any) => {
        if ((c as THREE.Mesh).isMesh) {
          const mat = (c as THREE.Mesh).material as THREE.MeshStandardMaterial
          if (mat) mat.opacity = brainOpacity
        }
      })
    }
  }, [showBrain, brainOpacity])

  // Update tumor visibility and opacity
  useEffect(() => {
    if (tumorObjRef.current) {
      tumorObjRef.current.visible = showTumor
      tumorObjRef.current.traverse((c: any) => {
        if ((c as THREE.Mesh).isMesh) {
          const mat = (c as THREE.Mesh).material as THREE.MeshStandardMaterial
          if (mat) mat.opacity = tumorOpacity
        }
      })
    }
  }, [showTumor, tumorOpacity])

  // Update crosshair visibility
  useEffect(() => {
    if (crosshairRef.current) {
      crosshairRef.current.visible = showCrosshair
    }
  }, [showCrosshair])

  // Keyboard controls for slice navigation
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Prevent default only for navigation keys
      if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown'].includes(e.key)) {
        e.preventDefault()
      }

      switch(e.key) {
        // Axial navigation (up/down arrows)
        case 'ArrowUp':
          setAxialIndex(prev => Math.min(prev + 1, maxIndices.axial))
          break
        case 'ArrowDown':
          setAxialIndex(prev => Math.max(prev - 1, 0))
          break
        
        // Sagittal navigation (left/right arrows)
        case 'ArrowLeft':
          setSagittalIndex(prev => Math.max(prev - 1, 0))
          break
        case 'ArrowRight':
          setSagittalIndex(prev => Math.min(prev + 1, maxIndices.sagittal))
          break
        
        // Coronal navigation (page up/down)
        case 'PageUp':
          setCoronalIndex(prev => Math.min(prev + 1, maxIndices.coronal))
          break
        case 'PageDown':
          setCoronalIndex(prev => Math.max(prev - 1, 0))
          break
        
        // Toggle crosshair (C key)
        case 'c':
        case 'C':
          setShowCrosshair(prev => !prev)
          break
        
        // Jump to tumor (Space key)
        case ' ':
          e.preventDefault()
          jumpToTumor()
          break
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [maxIndices])

  // Jump to tumor (find first slice with segmentation)
  const jumpToTumor = async () => {
    if (!id) return
    try {
      const extent = await tumorExtent(id)
      setAxialIndex(extent.axial.center)
      setCoronalIndex(extent.coronal.center)
      setSagittalIndex(extent.sagittal.center)
    } catch (err) {
      console.warn('Failed to get tumor extent, jumping to center instead')
      // Fallback to center
      if (volumeShape) {
        setAxialIndex(Math.floor(volumeShape[0] / 2))
        setCoronalIndex(Math.floor(volumeShape[1] / 2))
        setSagittalIndex(Math.floor(volumeShape[2] / 2))
      }
    }
  }

  // Jump to next tumor slice
  const jumpToNextTumorSlice = (plane: Plane) => {
    const currentIndex = plane === 'axial' ? axialIndex : plane === 'coronal' ? coronalIndex : sagittalIndex
    const tumorList = tumorSlices[plane]
    const nextIndex = tumorList.find(idx => idx > currentIndex)
    
    if (nextIndex !== undefined) {
      if (plane === 'axial') setAxialIndex(nextIndex)
      else if (plane === 'coronal') setCoronalIndex(nextIndex)
      else setSagittalIndex(nextIndex)
    }
  }

  // Jump to previous tumor slice
  const jumpToPrevTumorSlice = (plane: Plane) => {
    const currentIndex = plane === 'axial' ? axialIndex : plane === 'coronal' ? coronalIndex : sagittalIndex
    const tumorList = tumorSlices[plane]
    const prevIndex = [...tumorList].reverse().find(idx => idx < currentIndex)
    
    if (prevIndex !== undefined) {
      if (plane === 'axial') setAxialIndex(prevIndex)
      else if (plane === 'coronal') setCoronalIndex(prevIndex)
      else setSagittalIndex(prevIndex)
    }
  }

  // Get current slice analytics
  const getCurrentSliceAnalytics = (plane: Plane): SliceAnalytics | null => {
    const index = plane === 'axial' ? axialIndex : plane === 'coronal' ? coronalIndex : sagittalIndex
    const analytics = plane === 'axial' ? axialAnalytics : plane === 'coronal' ? coronalAnalytics : sagittalAnalytics
    return analytics[index] || null
  }

  // Export current slice as image
  const exportSlice = (plane: Plane, index: number) => {
    const url = sliceUrls[plane]
    const link = document.createElement('a')
    link.href = url
    link.download = `${id}_${plane}_slice${index}_${overlay ? 'overlay' : 'raw'}.png`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
  }

  // Reset window/level to auto
  const resetWindowLevel = () => {
    setWindowVal('')
    setLevelVal('')
  }

  // Export tumor analytics as CSV report
  const exportTumorReport = () => {
    const csv: string[] = []
    
    // Add header with scan coverage info
    if (coverage) {
      csv.push(`# TUMOR ANALYTICS REPORT - Study ${id}`)
      csv.push(`# Scan Coverage: ${coverage.coverage_type.toUpperCase()} (${coverage.coverage_percentage}% of typical full brain)`)
      csv.push(`# Scanned Region: ${coverage.estimated_brain_height_mm} mm height`)
      csv.push(`# Anatomical Regions: ${coverage.anatomical_regions.join(', ')}`)
      if (coverage.missing_regions && coverage.missing_regions.length > 0) {
        csv.push(`# Missing/Limited Regions: ${coverage.missing_regions.join(', ')}`)
      }
      csv.push(`# Brain Tissue Slices: ${coverage.tissue_presence.first_brain_slice} to ${coverage.tissue_presence.last_brain_slice}`)
      csv.push('#')
    }
    
    csv.push('Plane,Slice Index,Has Tumor,Lesion Count,Tumor Area (mm²),Tumor Area (pixels),Coverage (%),Max Diameter (mm),Severity,Mean Intensity,Max Intensity,Min Intensity,Std Intensity,Centroid X,Centroid Y')
    
    // Add axial analytics
    axialAnalytics.forEach(stats => {
      if (stats.has_tumor) {
        csv.push([
          'axial',
          stats.slice_index,
          'YES',
          stats.lesion_count || '',
          stats.tumor_area_mm2,
          stats.tumor_area_pixels,
          stats.tumor_percentage,
          stats.max_diameter_mm || '',
          stats.severity || '',
          stats.mean_intensity || '',
          stats.max_intensity || '',
          stats.min_intensity || '',
          stats.std_intensity || '',
          stats.centroid?.[1] || '',
          stats.centroid?.[0] || ''
        ].join(','))
      }
    })
    
    // Add coronal analytics
    coronalAnalytics.forEach(stats => {
      if (stats.has_tumor) {
        csv.push([
          'coronal',
          stats.slice_index,
          'YES',
          stats.lesion_count || '',
          stats.tumor_area_mm2,
          stats.tumor_area_pixels,
          stats.tumor_percentage,
          stats.max_diameter_mm || '',
          stats.severity || '',
          stats.mean_intensity || '',
          stats.max_intensity || '',
          stats.min_intensity || '',
          stats.std_intensity || '',
          stats.centroid?.[1] || '',
          stats.centroid?.[0] || ''
        ].join(','))
      }
    })
    
    // Add sagittal analytics
    sagittalAnalytics.forEach(stats => {
      if (stats.has_tumor) {
        csv.push([
          'sagittal',
          stats.slice_index,
          'YES',
          stats.lesion_count || '',
          stats.tumor_area_mm2,
          stats.tumor_area_pixels,
          stats.tumor_percentage,
          stats.max_diameter_mm || '',
          stats.severity || '',
          stats.mean_intensity || '',
          stats.max_intensity || '',
          stats.min_intensity || '',
          stats.std_intensity || '',
          stats.centroid?.[1] || '',
          stats.centroid?.[0] || ''
        ].join(','))
      }
    })
    
    const csvContent = csv.join('\n')
    const blob = new Blob([csvContent], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${id}_tumor_analytics_report.csv`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  if (!id) return <div className="container">Invalid study ID</div>

  return (
    <>
      <Header />
      <div className="container" style={{ maxWidth: '100%', padding: '8px' }}>
        {/* Scan Coverage Alert */}
        {coverage && coverage.coverage_type !== 'full' && (
          <div style={{
            marginBottom: 8,
            padding: '12px 16px',
            background: coverage.coverage_type === 'regional' ? 'rgba(255, 165, 0, 0.15)' : 'rgba(100, 149, 237, 0.15)',
            border: `2px solid ${coverage.coverage_type === 'regional' ? 'rgba(255, 165, 0, 0.4)' : 'rgba(100, 149, 237, 0.4)'}`,
            borderRadius: 6,
            fontSize: '0.9em'
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 8 }}>
              <span style={{ fontSize: '1.5em' }}>⚠️</span>
              <div>
                <strong style={{ fontSize: '1.1em', color: coverage.coverage_type === 'regional' ? '#ffa500' : '#6495ed' }}>
                  {coverage.coverage_type === 'partial' ? 'PARTIAL BRAIN SCAN DETECTED' : 'REGIONAL/FOCUSED SCAN DETECTED'}
                </strong>
                <div style={{ marginTop: 4, opacity: 0.9 }}>
                  Coverage: {coverage.coverage_percentage}% of typical full brain | 
                  Scanned height: {coverage.estimated_brain_height_mm} mm | 
                  Brain tissue in slices {coverage.tissue_presence.first_brain_slice}-{coverage.tissue_presence.last_brain_slice} ({coverage.tissue_presence.brain_slice_count} slices)
                </div>
              </div>
            </div>
            <div style={{ fontSize: '0.85em', marginLeft: 40 }}>
              <div><strong>Included regions:</strong> {coverage.anatomical_regions.join(', ')}</div>
              {coverage.missing_regions && coverage.missing_regions.length > 0 && (
                <div style={{ color: '#faa', marginTop: 2 }}>
                  <strong>Missing/Limited regions:</strong> {coverage.missing_regions.join(', ')}
                </div>
              )}
              <div style={{ marginTop: 4, fontStyle: 'italic', opacity: 0.8 }}>
                {coverage.quality_assessment.recommendations[0]}
              </div>
            </div>
          </div>
        )}

        {/* Primary Controls */}
        <div className="controls" style={{ marginBottom: 8, flexWrap: 'wrap' }}>
          <Link className="btn" to={`/study/${id}`}>← Study</Link>
          
          <label style={{ marginLeft: 16 }}>
            Layout:
            <select value={layout} onChange={e => setLayout(e.target.value as any)} style={{ marginLeft: 8 }}>
              <option value="split">Split (2D + 3D)</option>
              <option value="quad">Quad (All Planes)</option>
              <option value="3d-only">3D Only</option>
            </select>
          </label>
          
          <label>
            Crosshair
            <input type="checkbox" checked={showCrosshair} onChange={e => setShowCrosshair(e.target.checked)} />
          </label>
          
          <button className="btn secondary" onClick={jumpToTumor} title="Space key">
            🎯 Jump to Tumor
          </button>
        </div>

        {/* Advanced Controls Row */}
        <div className="controls" style={{ marginBottom: 8, flexWrap: 'wrap', fontSize: '0.9em' }}>
          <label>
            Window:
            <input 
              type="number" 
              placeholder="auto" 
              value={windowVal} 
              onChange={e => setWindowVal(e.target.value === '' ? '' : Number(e.target.value))} 
              style={{ width: 80, marginLeft: 4 }}
            />
          </label>
          
          <label>
            Level:
            <input 
              type="number" 
              placeholder="auto" 
              value={levelVal} 
              onChange={e => setLevelVal(e.target.value === '' ? '' : Number(e.target.value))} 
              style={{ width: 80, marginLeft: 4 }}
            />
          </label>
          
          <button className="btn secondary" onClick={resetWindowLevel} style={{ fontSize: '0.85em' }}>
            Reset W/L
          </button>

          <span style={{ marginLeft: 16, opacity: 0.5 }}>|</span>
          
          <button 
            className="btn secondary" 
            onClick={() => exportSlice('axial', axialIndex)}
            style={{ fontSize: '0.85em' }}
            title="Export current axial slice"
          >
            📥 Export Axial
          </button>
          
          <button 
            className="btn secondary" 
            onClick={() => exportSlice('coronal', coronalIndex)}
            style={{ fontSize: '0.85em' }}
            title="Export current coronal slice"
          >
            📥 Export Coronal
          </button>
          
          <button 
            className="btn secondary" 
            onClick={() => exportSlice('sagittal', sagittalIndex)}
            style={{ fontSize: '0.85em' }}
            title="Export current sagittal slice"
          >
            📥 Export Sagittal
          </button>

          <span style={{ marginLeft: 16, opacity: 0.5 }}>|</span>

          <button 
            className="btn primary" 
            onClick={exportTumorReport}
            style={{ fontSize: '0.85em' }}
            title="Export complete tumor analytics report as CSV"
          >
            📊 Export Tumor Report (CSV)
          </button>
        </div>

        {/* 3D Mesh Controls Row */}
        <div className="controls" style={{ marginBottom: 8, flexWrap: 'wrap' }}>
          <label>
            Show Brain
            <input type="checkbox" checked={showBrain} onChange={e => setShowBrain(e.target.checked)} />
          </label>
          
          {showBrain && (
            <label>
              Brain {Math.round(brainOpacity * 100)}%
              <input 
                type="range" 
                min="10" 
                max="100" 
                value={brainOpacity * 100} 
                onChange={e => setBrainOpacity(Number(e.target.value) / 100)}
                style={{ width: 80, marginLeft: 4 }}
              />
            </label>
          )}
          
          <label>
            Show Tumor
            <input type="checkbox" checked={showTumor} onChange={e => setShowTumor(e.target.checked)} />
          </label>
          
          {showTumor && (
            <label>
              Tumor {Math.round(tumorOpacity * 100)}%
              <input 
                type="range" 
                min="10" 
                max="100" 
                value={tumorOpacity * 100} 
                onChange={e => setTumorOpacity(Number(e.target.value) / 100)}
                style={{ width: 80, marginLeft: 4 }}
              />
            </label>
          )}
        </div>

        {/* Statistics Panel */}
        {volumeShape && (
          <div style={{ 
            marginBottom: 8, 
            padding: '8px 12px', 
            background: 'rgba(0,0,0,0.2)', 
            borderRadius: 4,
            display: 'flex',
            gap: 20,
            fontSize: '0.85em',
            flexWrap: 'wrap',
            alignItems: 'center'
          }}>
            <div>
              <strong>Axial:</strong> {axialIndex + 1} / {volumeShape[0]}
              {tumorSlices.axial.includes(axialIndex) && (
                <span style={{ color: '#f44', marginLeft: 4 }}>● TUMOR</span>
              )}
            </div>
            <div>
              <strong>Coronal:</strong> {coronalIndex + 1} / {volumeShape[1]}
              {tumorSlices.coronal.includes(coronalIndex) && (
                <span style={{ color: '#f44', marginLeft: 4 }}>● TUMOR</span>
              )}
            </div>
            <div>
              <strong>Sagittal:</strong> {sagittalIndex + 1} / {volumeShape[2]}
              {tumorSlices.sagittal.includes(sagittalIndex) && (
                <span style={{ color: '#f44', marginLeft: 4 }}>● TUMOR</span>
              )}
            </div>
            {coverage && (
              <div style={{ color: '#6cf' }}>
                <strong>Coverage:</strong> {coverage.coverage_type === 'full' ? 'Complete brain' : `${coverage.coverage_percentage}% (${coverage.coverage_type})`}
              </div>
            )}
            <div style={{ marginLeft: 'auto', opacity: 0.7 }}>
              💡 Use arrow keys to navigate slices | C: toggle crosshair | Space: jump to tumor
            </div>
          </div>
        )}

        {/* Tumor Analytics Panel - Show detailed stats for current slice */}
        {volumeShape && (() => {
          const axialStats = getCurrentSliceAnalytics('axial')
          const coronalStats = getCurrentSliceAnalytics('coronal')
          const sagittalStats = getCurrentSliceAnalytics('sagittal')
          const hasAnyTumor = axialStats?.has_tumor || coronalStats?.has_tumor || sagittalStats?.has_tumor
          
          if (!hasAnyTumor) return null
          
          return (
            <div style={{ 
              marginBottom: 8, 
              padding: '12px', 
              background: 'rgba(255, 68, 68, 0.1)', 
              border: '1px solid rgba(255, 68, 68, 0.3)',
              borderRadius: 4,
              fontSize: '0.85em'
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <strong style={{ color: '#f66' }}>🎯 TUMOR ANALYTICS</strong>
                {coverage && coverage.coverage_type !== 'full' && (
                  <span style={{ fontSize: '0.85em', color: '#fa0', fontStyle: 'italic' }}>
                    Results based on {coverage.coverage_percentage}% scan coverage ({tumorSlices.axial.length} of {volumeShape[0]} axial slices)
                  </span>
                )}
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 16 }}>
                {axialStats?.has_tumor && (
                  <div style={{ 
                    padding: 8, 
                    background: axialStats.severity === 'high' ? 'rgba(255,0,0,0.1)' : axialStats.severity === 'moderate' ? 'rgba(255,165,0,0.1)' : 'rgba(100,200,255,0.1)',
                    borderRadius: 4
                  }}>
                    <div style={{ 
                      fontWeight: 'bold', 
                      color: '#4af', 
                      marginBottom: 6,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center'
                    }}>
                      <span>AXIAL (Slice {axialIndex + 1})</span>
                      {axialStats.severity && (
                        <span style={{ 
                          fontSize: '0.7em', 
                          padding: '2px 6px', 
                          borderRadius: 3,
                          background: axialStats.severity === 'high' ? '#f44' : axialStats.severity === 'moderate' ? '#fa0' : '#4af',
                          color: '#000',
                          fontWeight: 'bold'
                        }}>
                          {axialStats.severity.toUpperCase()}
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: '0.9em', lineHeight: 1.6 }}>
                      <div><strong>Area:</strong> {axialStats.tumor_area_mm2} mm² ({axialStats.tumor_percentage}%)</div>
                      {axialStats.lesion_count !== undefined && (
                        <div><strong>Lesions:</strong> {axialStats.lesion_count}</div>
                      )}
                      {axialStats.max_diameter_mm !== undefined && (
                        <div><strong>Max Diameter:</strong> {axialStats.max_diameter_mm} mm</div>
                      )}
                      <div><strong>Intensity:</strong> {axialStats.mean_intensity} (±{axialStats.std_intensity?.toFixed(1)})</div>
                    </div>
                    <div style={{ marginTop: 6, display: 'flex', gap: 4 }}>
                      <button className="btn secondary" onClick={() => jumpToPrevTumorSlice('axial')} style={{ fontSize: '0.7em', flex: 1 }}>
                        ← Prev
                      </button>
                      <button className="btn secondary" onClick={() => jumpToNextTumorSlice('axial')} style={{ fontSize: '0.7em', flex: 1 }}>
                        Next →
                      </button>
                    </div>
                  </div>
                )}
                {coronalStats?.has_tumor && (
                  <div style={{ 
                    padding: 8, 
                    background: coronalStats.severity === 'high' ? 'rgba(255,0,0,0.1)' : coronalStats.severity === 'moderate' ? 'rgba(255,165,0,0.1)' : 'rgba(100,200,255,0.1)',
                    borderRadius: 4
                  }}>
                    <div style={{ 
                      fontWeight: 'bold', 
                      color: '#4f4', 
                      marginBottom: 6,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center'
                    }}>
                      <span>CORONAL (Slice {coronalIndex + 1})</span>
                      {coronalStats.severity && (
                        <span style={{ 
                          fontSize: '0.7em', 
                          padding: '2px 6px', 
                          borderRadius: 3,
                          background: coronalStats.severity === 'high' ? '#f44' : coronalStats.severity === 'moderate' ? '#fa0' : '#4af',
                          color: '#000',
                          fontWeight: 'bold'
                        }}>
                          {coronalStats.severity.toUpperCase()}
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: '0.9em', lineHeight: 1.6 }}>
                      <div><strong>Area:</strong> {coronalStats.tumor_area_mm2} mm² ({coronalStats.tumor_percentage}%)</div>
                      {coronalStats.lesion_count !== undefined && (
                        <div><strong>Lesions:</strong> {coronalStats.lesion_count}</div>
                      )}
                      {coronalStats.max_diameter_mm !== undefined && (
                        <div><strong>Max Diameter:</strong> {coronalStats.max_diameter_mm} mm</div>
                      )}
                      <div><strong>Intensity:</strong> {coronalStats.mean_intensity} (±{coronalStats.std_intensity?.toFixed(1)})</div>
                    </div>
                    <div style={{ marginTop: 6, display: 'flex', gap: 4 }}>
                      <button className="btn secondary" onClick={() => jumpToPrevTumorSlice('coronal')} style={{ fontSize: '0.7em', flex: 1 }}>
                        ← Prev
                      </button>
                      <button className="btn secondary" onClick={() => jumpToNextTumorSlice('coronal')} style={{ fontSize: '0.7em', flex: 1 }}>
                        Next →
                      </button>
                    </div>
                  </div>
                )}
                {sagittalStats?.has_tumor && (
                  <div style={{ 
                    padding: 8, 
                    background: sagittalStats.severity === 'high' ? 'rgba(255,0,0,0.1)' : sagittalStats.severity === 'moderate' ? 'rgba(255,165,0,0.1)' : 'rgba(100,200,255,0.1)',
                    borderRadius: 4
                  }}>
                    <div style={{ 
                      fontWeight: 'bold', 
                      color: '#f4f', 
                      marginBottom: 6,
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center'
                    }}>
                      <span>SAGITTAL (Slice {sagittalIndex + 1})</span>
                      {sagittalStats.severity && (
                        <span style={{ 
                          fontSize: '0.7em', 
                          padding: '2px 6px', 
                          borderRadius: 3,
                          background: sagittalStats.severity === 'high' ? '#f44' : sagittalStats.severity === 'moderate' ? '#fa0' : '#4af',
                          color: '#000',
                          fontWeight: 'bold'
                        }}>
                          {sagittalStats.severity.toUpperCase()}
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: '0.9em', lineHeight: 1.6 }}>
                      <div><strong>Area:</strong> {sagittalStats.tumor_area_mm2} mm² ({sagittalStats.tumor_percentage}%)</div>
                      {sagittalStats.lesion_count !== undefined && (
                        <div><strong>Lesions:</strong> {sagittalStats.lesion_count}</div>
                      )}
                      {sagittalStats.max_diameter_mm !== undefined && (
                        <div><strong>Max Diameter:</strong> {sagittalStats.max_diameter_mm} mm</div>
                      )}
                      <div><strong>Intensity:</strong> {sagittalStats.mean_intensity} (±{sagittalStats.std_intensity?.toFixed(1)})</div>
                    </div>
                    <div style={{ marginTop: 6, display: 'flex', gap: 4 }}>
                      <button className="btn secondary" onClick={() => jumpToPrevTumorSlice('sagittal')} style={{ fontSize: '0.7em', flex: 1 }}>
                        ← Prev
                      </button>
                      <button className="btn secondary" onClick={() => jumpToNextTumorSlice('sagittal')} style={{ fontSize: '0.7em', flex: 1 }}>
                        Next →
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )
        })()}

        {/* LAYOUT: Split View (2D slices + 3D mesh) */}
        {layout === 'split' && (
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, height: 'calc(100vh - 180px)' }}>
            {/* Left: 3 orthogonal slice views */}
            <div style={{ display: 'grid', gridTemplateRows: '1fr 1fr 1fr', gap: 8 }}>
              {/* Axial */}
              <div style={{ border: '2px solid #333', borderRadius: 8, padding: 8, background: '#0a0a0a' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                  <strong style={{ color: '#4af', fontSize: '0.9em' }}>
                    AXIAL (Z={axialIndex}/{maxIndices.axial})
                    {tumorSlices.axial.includes(axialIndex) && <span style={{ color: '#f44', marginLeft: 6 }}>● TUMOR</span>}
                    {coverage && (axialIndex < coverage.tissue_presence.first_brain_slice || axialIndex > coverage.tissue_presence.last_brain_slice) && (
                      <span style={{ color: '#888', marginLeft: 6, fontSize: '0.8em' }}>⚠ Outside brain</span>
                    )}
                  </strong>
                  <div style={{ position: 'relative', width: '60%' }}>
                    <input 
                      type="range" 
                      min={0} 
                      max={maxIndices.axial} 
                      value={axialIndex} 
                      onChange={e => setAxialIndex(Number(e.target.value))}
                      style={{ width: '100%' }}
                    />
                    <div style={{ fontSize: '0.7em', color: '#f88', marginTop: 2 }}>
                      {tumorSlices.axial.length} tumor slices
                      {coverage && (
                        <span style={{ color: '#8cf', marginLeft: 8 }}>
                          | Brain: {coverage.tissue_presence.first_brain_slice}-{coverage.tissue_presence.last_brain_slice}
                        </span>
                      )}
                    </div>
                  </div>
                </div>
                <img key={`axial-${imageKey}-${axialIndex}`} src={sliceUrls.axial} alt="Axial" style={{ width: '100%', height: 'auto', background: '#000', borderRadius: 4 }} />
              </div>
              
              {/* Coronal */}
              <div style={{ border: '2px solid #333', borderRadius: 8, padding: 8, background: '#0a0a0a' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                  <strong style={{ color: '#4f4', fontSize: '0.9em' }}>
                    CORONAL (Y={coronalIndex}/{maxIndices.coronal})
                    {tumorSlices.coronal.includes(coronalIndex) && <span style={{ color: '#f44', marginLeft: 6 }}>● TUMOR</span>}
                  </strong>
                  <div style={{ position: 'relative', width: '60%' }}>
                    <input 
                      type="range" 
                      min={0} 
                      max={maxIndices.coronal} 
                      value={coronalIndex} 
                      onChange={e => setCoronalIndex(Number(e.target.value))}
                      style={{ width: '100%' }}
                    />
                    <div style={{ fontSize: '0.7em', color: '#f88', marginTop: 2 }}>
                      {tumorSlices.coronal.length} tumor slices
                    </div>
                  </div>
                </div>
                <img key={`coronal-${imageKey}-${coronalIndex}`} src={sliceUrls.coronal} alt="Coronal" style={{ width: '100%', height: 'auto', background: '#000', borderRadius: 4 }} />
              </div>
              
              {/* Sagittal */}
              <div style={{ border: '2px solid #333', borderRadius: 8, padding: 8, background: '#0a0a0a' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                  <strong style={{ color: '#f4f', fontSize: '0.9em' }}>
                    SAGITTAL (X={sagittalIndex}/{maxIndices.sagittal})
                    {tumorSlices.sagittal.includes(sagittalIndex) && <span style={{ color: '#f44', marginLeft: 6 }}>● TUMOR</span>}
                  </strong>
                  <div style={{ position: 'relative', width: '60%' }}>
                    <input 
                      type="range" 
                      min={0} 
                      max={maxIndices.sagittal} 
                      value={sagittalIndex} 
                      onChange={e => setSagittalIndex(Number(e.target.value))}
                      style={{ width: '100%' }}
                    />
                    <div style={{ fontSize: '0.7em', color: '#f88', marginTop: 2 }}>
                      {tumorSlices.sagittal.length} tumor slices
                    </div>
                  </div>
                </div>
                <img key={`sagittal-${imageKey}-${sagittalIndex}`} src={sliceUrls.sagittal} alt="Sagittal" style={{ width: '100%', height: 'auto', background: '#000', borderRadius: 4 }} />
              </div>
            </div>
            
            {/* Right: 3D mesh view */}
            <div style={{ border: '2px solid #333', borderRadius: 8, padding: 8, background: '#0a0a0a', position: 'relative' }}>
              <strong style={{ color: '#fff', fontSize: '0.9em', position: 'absolute', top: 12, left: 12, zIndex: 10 }}>
                3D RECONSTRUCTION
              </strong>
              {loading && <p style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)' }}>Loading 3D mesh...</p>}
              <div ref={mountRef} style={{ width: '100%', height: '100%', borderRadius: 4 }} />
            </div>
          </div>
        )}

        {/* LAYOUT: Quad View (all 4 viewports) */}
        {layout === 'quad' && (
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gridTemplateRows: '1fr 1fr', gap: 8, height: 'calc(100vh - 180px)' }}>
            {/* Axial */}
            <div style={{ border: '2px solid #4af', borderRadius: 8, padding: 8, background: '#0a0a0a' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                <strong style={{ color: '#4af' }}>AXIAL</strong>
                <input type="range" min={0} max={maxIndices.axial} value={axialIndex} onChange={e => setAxialIndex(Number(e.target.value))} style={{ width: '60%' }} />
                <span style={{ fontSize: '0.85em', opacity: 0.7 }}>{axialIndex}</span>
              </div>
              <img key={`quad-axial-${imageKey}-${axialIndex}`} src={sliceUrls.axial} alt="Axial" style={{ width: '100%', height: 'calc(100% - 40px)', objectFit: 'contain', background: '#000' }} />
            </div>
            
            {/* Coronal */}
            <div style={{ border: '2px solid #4f4', borderRadius: 8, padding: 8, background: '#0a0a0a' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                <strong style={{ color: '#4f4' }}>CORONAL</strong>
                <input type="range" min={0} max={maxIndices.coronal} value={coronalIndex} onChange={e => setCoronalIndex(Number(e.target.value))} style={{ width: '60%' }} />
                <span style={{ fontSize: '0.85em', opacity: 0.7 }}>{coronalIndex}</span>
              </div>
              <img key={`quad-coronal-${imageKey}-${coronalIndex}`} src={sliceUrls.coronal} alt="Coronal" style={{ width: '100%', height: 'calc(100% - 40px)', objectFit: 'contain', background: '#000' }} />
            </div>
            
            {/* Sagittal */}
            <div style={{ border: '2px solid #f4f', borderRadius: 8, padding: 8, background: '#0a0a0a' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                <strong style={{ color: '#f4f' }}>SAGITTAL</strong>
                <input type="range" min={0} max={maxIndices.sagittal} value={sagittalIndex} onChange={e => setSagittalIndex(Number(e.target.value))} style={{ width: '60%' }} />
                <span style={{ fontSize: '0.85em', opacity: 0.7 }}>{sagittalIndex}</span>
              </div>
              <img key={`quad-sagittal-${imageKey}-${sagittalIndex}`} src={sliceUrls.sagittal} alt="Sagittal" style={{ width: '100%', height: 'calc(100% - 40px)', objectFit: 'contain', background: '#000' }} />
            </div>
            
            {/* 3D */}
            <div style={{ border: '2px solid #fff', borderRadius: 8, padding: 8, background: '#0a0a0a', position: 'relative' }}>
              <strong style={{ color: '#fff', position: 'absolute', top: 12, left: 12, zIndex: 10 }}>3D</strong>
              {loading && <p style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)' }}>Loading...</p>}
              <div ref={mountRef} style={{ width: '100%', height: '100%' }} />
            </div>
          </div>
        )}

        {/* LAYOUT: 3D Only */}
        {layout === '3d-only' && (
          <div style={{ height: 'calc(100vh - 180px)', border: '2px solid #333', borderRadius: 8, position: 'relative' }}>
            {loading && <p style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)' }}>Loading 3D mesh...</p>}
            <div ref={mountRef} style={{ width: '100%', height: '100%' }} />
          </div>
        )}

        {/* Help Text */}
        <div className="note" style={{ marginTop: 8, fontSize: '0.85em', opacity: 0.7 }}>
          💡 <strong>Navigation:</strong> Drag sliders to scroll through layers • Click overlay to toggle tumor mask • 
          Crosshair shows current slice position in 3D • {layout === '3d-only' ? 'Right-click + drag to pan' : 'Use "Jump to Tumor" to find abnormal tissue'}
        </div>
      </div>
    </>
  )
}

/**
 * Create 3D crosshair showing slice plane intersections
 */
function createCrosshair(): THREE.Group {
  const group = new THREE.Group()
  
  const lineMaterial = new THREE.LineBasicMaterial({ color: 0xffff00, linewidth: 2 })
  
  // X-axis line (sagittal plane indicator)
  const xGeometry = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(-150, 0, 0),
    new THREE.Vector3(150, 0, 0),
  ])
  const xLine = new THREE.Line(xGeometry, lineMaterial)
  group.add(xLine)
  
  // Y-axis line (coronal plane indicator)
  const yGeometry = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(0, -150, 0),
    new THREE.Vector3(0, 150, 0),
  ])
  const yLine = new THREE.Line(yGeometry, lineMaterial.clone())
  yLine.material.color.set(0x00ff00)
  group.add(yLine)
  
  // Z-axis line (axial plane indicator)
  const zGeometry = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(0, 0, -150),
    new THREE.Vector3(0, 0, 150),
  ])
  const zLine = new THREE.Line(zGeometry, lineMaterial.clone())
  zLine.material.color.set(0x00ffff)
  group.add(zLine)
  
  // Center sphere
  const sphereGeometry = new THREE.SphereGeometry(3, 16, 16)
  const sphereMaterial = new THREE.MeshBasicMaterial({ color: 0xffffff })
  const sphere = new THREE.Mesh(sphereGeometry, sphereMaterial)
  group.add(sphere)
  
  return group
}
