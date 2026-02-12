import { Link } from 'react-router-dom'
import Header from '../components/Header'

export default function NotFound() {
  return (
    <div style={{ minHeight: '100vh', background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)' }}>
      <Header />
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        minHeight: 'calc(100vh - 80px)',
        padding: '2rem'
      }}>
        <div style={{
          maxWidth: '500px',
          background: 'white',
          borderRadius: '12px',
          padding: '3rem',
          textAlign: 'center',
          boxShadow: '0 20px 60px rgba(0,0,0,0.3)'
        }}>
          <div style={{
            fontSize: '6rem',
            marginBottom: '1rem'
          }}>
            🧠
          </div>
          
          <h1 style={{
            fontSize: '3rem',
            color: '#1f2937',
            marginBottom: '1rem'
          }}>
            404
          </h1>
          
          <h2 style={{
            fontSize: '1.5rem',
            color: '#4b5563',
            marginBottom: '1rem',
            fontWeight: 600
          }}>
            Page Not Found
          </h2>
          
          <p style={{
            color: '#6b7280',
            marginBottom: '2rem',
            lineHeight: '1.6'
          }}>
            The page you're looking for doesn't exist or may have been moved.
          </p>

          <Link
            to="/"
            style={{
              display: 'inline-block',
              padding: '0.75rem 2rem',
              background: '#667eea',
              color: 'white',
              borderRadius: '8px',
              textDecoration: 'none',
              fontWeight: 600,
              fontSize: '1rem',
              transition: 'transform 0.2s, box-shadow 0.2s',
              boxShadow: '0 4px 12px rgba(102, 126, 234, 0.4)'
            }}
            onMouseOver={(e) => {
              e.currentTarget.style.transform = 'translateY(-2px)'
              e.currentTarget.style.boxShadow = '0 6px 20px rgba(102, 126, 234, 0.5)'
            }}
            onMouseOut={(e) => {
              e.currentTarget.style.transform = 'translateY(0)'
              e.currentTarget.style.boxShadow = '0 4px 12px rgba(102, 126, 234, 0.4)'
            }}
          >
            ← Back to Home
          </Link>
        </div>
      </div>
    </div>
  )
}
