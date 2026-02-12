import { Link } from 'react-router-dom'

export default function Header() {
  return (
    <header className="app-header">
      <div className="container header-inner">
        <a href="#main" className="skip-link">Skip to main content</a>
        <Link to="/" className="brand">Brain MRI</Link>
        <nav className="nav">
          <Link to="/upload">Upload</Link>
          <a href="/api/docs" target="_blank" rel="noreferrer">API Docs</a>
        </nav>
      </div>
    </header>
  )
}
