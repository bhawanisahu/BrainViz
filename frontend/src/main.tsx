import React from 'react'
import ReactDOM from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import App from './App'
import Upload from './pages/Upload'
import Study from './pages/Study'
import Viewer3D from './pages/Viewer3D'
import ViewerMPRSimple from './pages/ViewerMPRSimple'
import NotFound from './pages/NotFound'
import ErrorBoundary from './components/ErrorBoundary'
import './styles.css'

const router = createBrowserRouter([
  { path: '/', element: <App /> },
  { path: '/upload', element: <Upload /> },
  { path: '/study/:id', element: <Study /> },
  { path: '/study/:id/3d', element: <Viewer3D /> },
  { path: '/study/:id/mpr', element: <ViewerMPRSimple /> },
  // Legacy route for backward compatibility
  { path: '/viewer3d/:id', element: <Viewer3D /> },
  // Catch-all 404 route
  { path: '*', element: <NotFound /> },
])

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <RouterProvider router={router} />
    </ErrorBoundary>
  </React.StrictMode>
)
