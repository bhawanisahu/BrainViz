import { useEffect, useRef, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import * as THREE from 'three'
import { OBJLoader, OrbitControls } from 'three-stdlib'
import { meshUrl } from '../api/client'
import Header from '../components/Header'

type CameraPreset = 'front' | 'back' | 'left' | 'right' | 'top' | 'bottom'

export default function Viewer3D() {
  const { id } = useParams()
  const mountRef = useRef<HTMLDivElement>(null)
  const [loading, setLoading] = useState(true)
  const [loadingStatus, setLoadingStatus] = useState('Initializing...')
  const [wireframe, setWireframe] = useState(false)
  const [showBrain, setShowBrain] = useState(true)
  const [showTumor, setShowTumor] = useState(true)
  const [brainOpacity, setBrainOpacity] = useState(1.0)
  const [tumorOpacity, setTumorOpacity] = useState(0.3)
  const brainObjRef = useRef<THREE.Object3D | null>(null)
  const tumorObjRef = useRef<THREE.Object3D | null>(null)
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null)
  const controlsRef = useRef<OrbitControls | null>(null)
  const sceneRef = useRef<THREE.Scene | null>(null)

  // Camera preset positions for anatomical views
  const setCameraPreset = (preset: CameraPreset) => {
    const camera = cameraRef.current
    const controls = controlsRef.current
    if (!camera || !controls) return

    const distance = 150
    const positions: Record<CameraPreset, [number, number, number]> = {
      front: [0, 0, distance],
      back: [0, 0, -distance],
      left: [-distance, 0, 0],
      right: [distance, 0, 0],
      top: [0, distance, 0],
      bottom: [0, -distance, 0],
    }

    const [x, y, z] = positions[preset]
    camera.position.set(x, y, z)
    controls.target.set(0, 0, 0)
    controls.update()
  }

  // Reset camera to default oblique view
  const resetCamera = () => {
    const camera = cameraRef.current
    const controls = controlsRef.current
    if (!camera || !controls) return

    camera.position.set(100, 80, 120)
    controls.target.set(0, 0, 0)
    controls.update()
  }

  // Focus camera on specific object (brain or tumor)
  const focusOnObject = (obj: THREE.Object3D | null) => {
    if (!obj || !cameraRef.current || !controlsRef.current) return

    const box = new THREE.Box3().setFromObject(obj)
    const center = box.getCenter(new THREE.Vector3())
    const size = box.getSize(new THREE.Vector3())
    const maxDim = Math.max(size.x, size.y, size.z)
    const fov = cameraRef.current.fov * (Math.PI / 180)
    const distance = Math.abs(maxDim / Math.sin(fov / 2)) * 1.5

    controlsRef.current.target.copy(center)
    cameraRef.current.position.copy(center)
    cameraRef.current.position.z += distance
    controlsRef.current.update()
  }

  // Toggle X-ray mode (transparent brain to see tumor inside)
  const toggleXRayMode = () => {
    setBrainOpacity(prev => prev > 0.5 ? 0.2 : 0.92)
  }

  useEffect(() => {
    if (!id) return
    const mount = mountRef.current!
    const scene = new THREE.Scene()
    sceneRef.current = scene
    scene.background = new THREE.Color('#0a0a0a')
    
    const camera = new THREE.PerspectiveCamera(60, mount.clientWidth / mount.clientHeight, 0.1, 1000)
    camera.position.set(100, 80, 120)
    cameraRef.current = camera

    const renderer = new THREE.WebGLRenderer({ antialias: true })
    renderer.setSize(mount.clientWidth, mount.clientHeight)
    renderer.setPixelRatio(window.devicePixelRatio)
    mount.appendChild(renderer.domElement)

    // ENHANCED ANATOMICAL LIGHTING (BrainFacts.org style)
    const ambientLight = new THREE.AmbientLight(0x606060, 1.2)
    scene.add(ambientLight)
    
    const keyLight = new THREE.DirectionalLight(0xffffff, 1.0)
    keyLight.position.set(100, 100, 100)
    scene.add(keyLight)
    
    const fillLight = new THREE.DirectionalLight(0xaaccff, 0.4)
    fillLight.position.set(-80, -50, 80)
    scene.add(fillLight)
    
    const rimLight = new THREE.DirectionalLight(0xffffff, 0.6)
    rimLight.position.set(0, 50, -100)
    scene.add(rimLight)

    // ENHANCED ORBIT CONTROLS
    const controls = new OrbitControls(camera, renderer.domElement)
    controlsRef.current = controls
    controls.enableDamping = true
    controls.dampingFactor = 0.05
    controls.screenSpacePanning = true
    controls.minDistance = 20
    controls.maxDistance = 500
    controls.maxPolarAngle = Math.PI
    controls.enableZoom = true
    controls.zoomSpeed = 1.2
    controls.enablePan = true
    controls.panSpeed = 0.8

    const loader = new OBJLoader()
    
    // Load brain surface mesh with anatomical material
    setLoadingStatus('Loading brain surface (84 MB)...')
    console.log('Loading brain mesh from:', meshUrl(id, 'brain'))
    
    loader.load(meshUrl(id, 'brain'), (brainObj) => {
      console.log('Brain mesh loaded successfully!')
      setLoadingStatus('Rendering brain...')
      brainObj.traverse((c: any) => {
        if ((c as THREE.Mesh).isMesh) {
          // Smooth anatomical brain material (like BrainFacts.org)
          const mesh = c as THREE.Mesh
          mesh.material = new THREE.MeshStandardMaterial({ 
            color: 0xf5d0c0,   // Realistic brain tissue color (pinkish-tan)
            roughness: 0.6,    // Slightly matte for anatomical realism
            metalness: 0.05,   // Minimal metalness
            flatShading: false, // Smooth shading for gyri/sulci detail
            transparent: true, 
            opacity: brainOpacity,
            side: THREE.DoubleSide,
            wireframe: false,  // Controlled by state
            depthWrite: true
          })
        }
      })
      scene.add(brainObj)
      brainObjRef.current = brainObj
      
      // Load tumor mesh with contrasting material
      setLoadingStatus('Loading tumor mesh...')
      console.log('Loading tumor mesh from:', meshUrl(id, 'tumor'))
      
      loader.load(meshUrl(id, 'tumor'), (tumorObj) => {
        console.log('Tumor mesh loaded successfully!')
        setLoadingStatus('Complete!')
        tumorObj.traverse((c: any) => {
          if ((c as THREE.Mesh).isMesh) {
            const mesh = c as THREE.Mesh
            mesh.material = new THREE.MeshStandardMaterial({ 
              color: 0xff4444,   // Bright red for segmentation
              roughness: 0.4,
              metalness: 0.1,
              emissive: 0x550000, // Glow for visibility
              flatShading: false,
              transparent: true,
              opacity: tumorOpacity,
              wireframe: false,  // Controlled by state
              depthWrite: false,  // Render after brain for transparency
              side: THREE.DoubleSide
            })
          }
        })
        scene.add(tumorObj)
        tumorObjRef.current = tumorObj
        setLoading(false)
        animate()
      }, undefined, (err) => {
        console.warn('Tumor mesh not found, showing brain only:', err)
        setLoadingStatus('Brain only (no tumor mesh)')
        setLoading(false)
        animate()
      })
    }, undefined, (err) => {
      console.error('Failed to load brain mesh:', err)
      setLoadingStatus('Error loading brain mesh!')
      setLoading(false)
    })

    function animate() {
      requestAnimationFrame(animate)
      controls.update() // Required for damping
      renderer.render(scene, camera)
    }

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

  // Update brain opacity when slider changes
  useEffect(() => {
    if (brainObjRef.current) {
      brainObjRef.current.traverse((c: any) => {
        if ((c as THREE.Mesh).isMesh) {
          const mesh = c as THREE.Mesh
          const mat = mesh.material as THREE.MeshStandardMaterial
          if (mat) mat.opacity = brainOpacity
        }
      })
    }
  }, [brainOpacity])

  // Update tumor opacity when slider changes
  useEffect(() => {
    if (tumorObjRef.current) {
      tumorObjRef.current.traverse((c: any) => {
        if ((c as THREE.Mesh).isMesh) {
          const mesh = c as THREE.Mesh
          const mat = mesh.material as THREE.MeshStandardMaterial
          if (mat) mat.opacity = tumorOpacity
        }
      })
    }
  }, [tumorOpacity])

  // Update wireframe mode when toggled
  useEffect(() => {
    // Update brain wireframe
    if (brainObjRef.current) {
      brainObjRef.current.traverse((c: any) => {
        if ((c as THREE.Mesh).isMesh) {
          const mesh = c as THREE.Mesh
          const mat = mesh.material as THREE.MeshStandardMaterial
          if (mat) mat.wireframe = wireframe
        }
      })
    }
    // Update tumor wireframe
    if (tumorObjRef.current) {
      tumorObjRef.current.traverse((c: any) => {
        if ((c as THREE.Mesh).isMesh) {
          const mesh = c as THREE.Mesh
          const mat = mesh.material as THREE.MeshStandardMaterial
          if (mat) mat.wireframe = wireframe
        }
      })
    }
  }, [wireframe])

  if (!id) return <div className="container">Invalid study id</div>

  return (
    <>
      <Header />
      <div className="container">
        {/* Primary Controls */}
        <div className="controls" style={{ marginBottom: 8 }}>
          <Link className="btn" to={`/study/${id}`}>← Back to slices</Link>
          <button className="btn secondary" onClick={resetCamera} title="Reset camera to default view">
            🔄 Reset View
          </button>
          <button className="btn secondary" onClick={toggleXRayMode} title="Toggle X-ray mode">
            {brainOpacity < 0.5 ? '🔆 Normal' : '👁️ X-Ray'}
          </button>
          <button className="btn secondary" onClick={() => focusOnObject(brainObjRef.current)} title="Center on brain">
            🧠 Focus Brain
          </button>
          {tumorObjRef.current && (
            <button className="btn secondary" onClick={() => focusOnObject(tumorObjRef.current)} title="Zoom to tumor">
              🎯 Focus Tumor
            </button>
          )}
        </div>

        {/* Camera Presets */}
        <div className="controls" style={{ marginBottom: 8 }}>
          <span style={{ marginRight: 8, opacity: 0.7 }}>Camera:</span>
          <button className="btn secondary" onClick={() => setCameraPreset('front')}>Front</button>
          <button className="btn secondary" onClick={() => setCameraPreset('back')}>Back</button>
          <button className="btn secondary" onClick={() => setCameraPreset('left')}>Left</button>
          <button className="btn secondary" onClick={() => setCameraPreset('right')}>Right</button>
          <button className="btn secondary" onClick={() => setCameraPreset('top')}>Top</button>
          <button className="btn secondary" onClick={() => setCameraPreset('bottom')}>Bottom</button>
        </div>

        {/* Visibility & Opacity Controls */}
        <div className="controls">
          <label title="Toggle brain visibility">
            Show Brain
            <input type="checkbox" checked={showBrain} onChange={e => {
              setShowBrain(e.target.checked)
              if (brainObjRef.current) brainObjRef.current.visible = e.target.checked
            }} />
          </label>
          {showBrain && (
            <label title="Adjust brain transparency">
              Brain Opacity: {Math.round(brainOpacity * 100)}%
              <input 
                type="range" 
                min="10" 
                max="100" 
                value={brainOpacity * 100} 
                onChange={e => setBrainOpacity(Number(e.target.value) / 100)}
                style={{ width: 100, marginLeft: 8 }}
              />
            </label>
          )}
          <label title="Toggle tumor visibility">
            Show Tumor
            <input type="checkbox" checked={showTumor} onChange={e => {
              setShowTumor(e.target.checked)
              if (tumorObjRef.current) tumorObjRef.current.visible = e.target.checked
            }} />
          </label>
          {showTumor && (
            <label title="Adjust tumor transparency">
              Tumor Opacity: {Math.round(tumorOpacity * 100)}%
              <input 
                type="range" 
                min="10" 
                max="100" 
                value={tumorOpacity * 100} 
                onChange={e => setTumorOpacity(Number(e.target.value) / 100)}
                style={{ width: 100, marginLeft: 8 }}
              />
            </label>
          )}
          <label title="Toggle wireframe mode">
            Wireframe
            <input type="checkbox" checked={wireframe} onChange={e => setWireframe(e.target.checked)} />
          </label>
        </div>

        {loading && (
          <div style={{
            padding: 16,
            background: '#11151a',
            borderRadius: 8,
            border: '1px solid #1f2937',
            marginBottom: 12,
            textAlign: 'center'
          }}>
            <div style={{ fontSize: '1.1em', marginBottom: 8 }}>⏳ {loadingStatus}</div>
            <div style={{ fontSize: '0.85em', opacity: 0.7 }}>
              Loading brain mesh (84 MB)... This may take a moment
            </div>
          </div>
        )}
        
        {/* Segmentation Info */}
        {!loading && (
          <div style={{
            padding: 12,
            background: '#0f1a14',
            border: '2px solid #4caf50',
            borderRadius: 8,
            marginBottom: 12
          }}>
            <div style={{ fontSize: '1em', color: '#66bb6a', marginBottom: 6 }}>
              ✅ <strong>BRATS Ground Truth Segmentation</strong>
            </div>
            <div style={{ fontSize: '0.85em', opacity: 0.9 }}>
              Using expert-annotated tumor masks from BRATS dataset. Red mesh shows actual tumor regions (necrotic core, edema, enhancing tumor).
            </div>
          </div>
        )}
        
        {/* Help Text */}
        {!loading && (
          <div className="note" style={{ marginTop: 12, fontSize: '0.85em', opacity: 0.7 }}>
            💡 <strong>Controls:</strong> Left-click + drag to rotate • Right-click + drag to pan • Scroll to zoom • Double-click on brain/tumor to focus
          </div>
        )}

        <div 
          ref={mountRef} 
          style={{ 
            width: '100%', 
            height: '65vh', 
            border: '1px solid #333', 
            borderRadius: 10,
            marginTop: 12,
            cursor: 'grab'
          }} 
        />
      </div>
    </>
  )
}
