import { Link } from 'react-router-dom'
import Header from './components/Header'

export default function App() {
  return (
    <>
      <Header />
      <div id="main" className="container">
        <section className="hero">
          <div className="card">
            <h1>3D Brain MRI with Tumor Highlighting</h1>
            <p className="note">Upload a DICOM series (or zip), preprocess to 1mm isotropic, segment with a classical fallback, and inspect slices and 3D mesh overlays.</p>
            <div className="stack">
              <Link className="btn" to="/upload">Upload Study</Link>
              <a className="btn secondary" href="/api/docs" target="_blank" rel="noreferrer">Open API Docs</a>
            </div>
          </div>
          <div className="card">
            <h3>Tips</h3>
            <ul className="note">
              <li>Zip should contain a single DICOM series. macOS metadata is ignored.</li>
              <li>Use overlay toggle and W/L controls per plane.</li>
              <li>3D mesh is derived from the segmentation mask (OBJ).</li>
            </ul>
          </div>
        </section>
      </div>
    </>
  )
}
