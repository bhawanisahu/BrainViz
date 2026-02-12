import { useEffect, useState } from 'react'
import { validationMetrics, ValidationMetrics } from '../api/client'
import Spinner from './Spinner'

type Props = {
  studyId: string
}

export default function ValidationMetricsCard({ studyId }: Props) {
  const [metrics, setMetrics] = useState<ValidationMetrics | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    loadMetrics()
  }, [studyId])

  const loadMetrics = async () => {
    try {
      setLoading(true)
      const data = await validationMetrics(studyId)
      setMetrics(data)
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to load validation metrics')
    } finally {
      setLoading(false)
    }
  }

  if (loading) {
    return (
      <div style={{
        background: '#11151a',
        borderRadius: '8px',
        padding: '2rem',
        boxShadow: '0 2px 8px rgba(0,0,0,0.3)',
        border: '1px solid #1f2937',
        textAlign: 'center'
      }}>
        <Spinner />
        <p style={{ marginTop: '1rem', color: '#98a2b3' }}>Loading validation metrics...</p>
      </div>
    )
  }

  if (error) {
    return (
      <div style={{
        background: '#2d1a1a',
        border: '1px solid #991b1b',
        borderRadius: '8px',
        padding: '1rem',
        color: '#fca5a5'
      }}>
        ⚠️ {error}
      </div>
    )
  }

  if (!metrics?.has_ground_truth) {
    return (
      <div style={{
        background: '#11151a',
        borderRadius: '8px',
        padding: '1.5rem',
        border: '2px dashed #1f2937'
      }}>
        <p style={{ color: '#98a2b3', margin: 0, textAlign: 'center', fontSize: '0.95rem' }}>
          ℹ️ Metrics not available for this scan—ground truth mask required for validation
        </p>
        <p style={{ color: '#6b7280', fontSize: '0.875rem', margin: '0.5rem 0 0', textAlign: 'center' }}>
          Upload a ground truth mask along with your scan to see accuracy metrics
        </p>
      </div>
    )
  }

  const getDiceColor = (dice: number) => {
    if (dice >= 0.9) return '#3b82f6'
    if (dice >= 0.8) return '#06b6d4'
    if (dice >= 0.7) return '#64748b'
    return '#6b7280'
  }

  return (
    <div style={{
      background: '#11151a',
      borderRadius: '12px',
      padding: '2rem',
      boxShadow: '0 4px 12px rgba(0,0,0,0.3)',
      border: '2px solid #3b82f6'
    }}>
      {/* Header */}
      <div style={{ marginBottom: '1.5rem' }}>
        <h3 style={{
          fontSize: '1.25rem',
          fontWeight: 700,
          color: '#eef2ff',
          margin: '0 0 0.5rem 0',
          display: 'flex',
          alignItems: 'center',
          gap: '0.5rem'
        }}>
          ✓ Segmentation Validation Metrics
        </h3>
        <p style={{ color: '#98a2b3', fontSize: '0.875rem', margin: 0 }}>
          {metrics.comparison_type || 'Comparing against ground truth'}
        </p>
      </div>

      {/* Primary Metrics Grid */}
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
        gap: '1rem',
        marginBottom: '1.5rem'
      }}>
        {/* Dice */}
        <div style={{
          background: '#1a1f2e',
          borderRadius: '8px',
          padding: '1rem',
          border: `1px solid ${getDiceColor(metrics.dice_coefficient || 0)}`
        }}>
          <div style={{ fontSize: '0.7rem', color: '#98a2b3', fontWeight: 600, marginBottom: '0.25rem', letterSpacing: '0.05em' }}>
            DICE COEFFICIENT
          </div>
          <div style={{
            fontSize: '2rem',
            fontWeight: 700,
            color: getDiceColor(metrics.dice_coefficient || 0),
            marginBottom: '0.25rem'
          }}>
            {(metrics.dice_coefficient! * 100).toFixed(1)}%
          </div>
          <div style={{ fontSize: '0.75rem', fontWeight: 600, color: '#98a2b3', textTransform: 'uppercase', opacity: 0.8 }}>
            {metrics.interpretation?.dice_grade}
          </div>
        </div>

        {/* IoU */}
        <div style={{
          background: '#1a1f2e',
          borderRadius: '8px',
          padding: '1rem',
          border: '1px solid #64748b'
        }}>
          <div style={{ fontSize: '0.7rem', color: '#98a2b3', fontWeight: 600, marginBottom: '0.25rem', letterSpacing: '0.05em' }}>
            IoU / JACCARD
          </div>
          <div style={{ fontSize: '2rem', fontWeight: 700, color: '#94a3b8', marginBottom: '0.25rem' }}>
            {(metrics.iou_jaccard! * 100).toFixed(1)}%
          </div>
          <div style={{ fontSize: '0.75rem', color: '#64748b', opacity: 0.8 }}>
            Overlap ratio
          </div>
        </div>

        {/* Sensitivity */}
        <div style={{
          background: '#1a1f2e',
          borderRadius: '8px',
          padding: '1rem',
          border: '1px solid #3b82f6'
        }}>
          <div style={{ fontSize: '0.7rem', color: '#98a2b3', fontWeight: 600, marginBottom: '0.25rem', letterSpacing: '0.05em' }}>
            SENSITIVITY
          </div>
          <div style={{ fontSize: '2rem', fontWeight: 700, color: '#60a5fa', marginBottom: '0.25rem' }}>
            {(metrics.sensitivity! * 100).toFixed(1)}%
          </div>
          <div style={{ fontSize: '0.75rem', color: '#93c5fd', opacity: 0.8 }}>
            Tumor detection
          </div>
        </div>

        {/* Specificity */}
        <div style={{
          background: '#1a1f2e',
          borderRadius: '8px',
          padding: '1rem',
          border: '1px solid #06b6d4'
        }}>
          <div style={{ fontSize: '0.7rem', color: '#98a2b3', fontWeight: 600, marginBottom: '0.25rem', letterSpacing: '0.05em' }}>
            SPECIFICITY
          </div>
          <div style={{ fontSize: '2rem', fontWeight: 700, color: '#22d3ee', marginBottom: '0.25rem' }}>
            {(metrics.specificity! * 100).toFixed(1)}%
          </div>
          <div style={{ fontSize: '0.75rem', color: '#67e8f9', opacity: 0.8 }}>
            Non-tumor accuracy
          </div>
        </div>
      </div>

      {/* Hausdorff Distance (if available) */}
      {(metrics as any).hausdorff_distance_mm && (
        <div style={{
          background: '#0a0e13',
          borderRadius: '8px',
          padding: '1rem',
          marginBottom: '1.5rem',
          border: '1px solid #1f2937'
        }}>
          <div style={{ color: '#98a2b3', fontSize: '0.875rem' }}>
            <strong style={{ color: '#eef2ff' }}>Hausdorff Distance:</strong> {(metrics as any).hausdorff_distance_mm.toFixed(2)} mm
          </div>
          <div style={{ color: '#6b7280', fontSize: '0.75rem', marginTop: '0.25rem' }}>
            Maximum surface distance between segmentations
          </div>
        </div>
      )}

      {/* Detailed Metrics */}
      <details>
        <summary style={{
          cursor: 'pointer',
          fontWeight: 600,
          color: '#98a2b3',
          padding: '0.75rem',
          background: '#0a0e13',
          borderRadius: '6px',
          marginBottom: '1rem',
          border: '1px solid #1f2937'
        }}>
          📈 Detailed Metrics
        </summary>
        
        <div style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: '0.75rem',
          fontSize: '0.875rem',
          padding: '1rem',
          background: '#0a0e13',
          borderRadius: '6px',
          border: '1px solid #1f2937'
        }}>
          <div>
            <span style={{ color: '#98a2b3' }}>Precision:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#eef2ff' }}>
              {(metrics.precision! * 100).toFixed(1)}%
            </span>
          </div>
          <div>
            <span style={{ color: '#98a2b3' }}>F1 Score:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#eef2ff' }}>
              {(metrics.f1_score! * 100).toFixed(1)}%
            </span>
          </div>
          <div>
            <span style={{ color: '#98a2b3' }}>True Positives:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#3b82f6' }}>
              {metrics.true_positives?.toLocaleString()}
            </span>
          </div>
          <div>
            <span style={{ color: '#98a2b3' }}>False Positives:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#94a3b8' }}>
              {metrics.false_positives?.toLocaleString()}
            </span>
          </div>
          <div>
            <span style={{ color: '#98a2b3' }}>False Negatives:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#64748b' }}>
              {metrics.false_negatives?.toLocaleString()}
            </span>
          </div>
          <div>
            <span style={{ color: '#98a2b3' }}>True Negatives:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#475569' }}>
              {metrics.true_negatives?.toLocaleString()}
            </span>
          </div>
          <div style={{ gridColumn: '1 / -1', marginTop: '0.5rem', paddingTop: '0.75rem', borderTop: '1px solid #1f2937' }}>
            <span style={{ color: '#98a2b3' }}>Predicted Volume:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#eef2ff' }}>
              {(metrics.predicted_volume_mm3! / 1000).toFixed(1)} cm³
            </span>
          </div>
          <div style={{ gridColumn: '1 / -1' }}>
            <span style={{ color: '#98a2b3' }}>Ground Truth Volume:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#eef2ff' }}>
              {(metrics.ground_truth_volume_mm3! / 1000).toFixed(1)} cm³
            </span>
          </div>
          <div style={{ gridColumn: '1 / -1' }}>
            <span style={{ color: '#98a2b3' }}>Volume Ratio:</span>
            <span style={{ fontWeight: 600, marginLeft: '0.5rem', color: '#eef2ff' }}>
              {metrics.volume_ratio?.toFixed(2)}x
            </span>
          </div>
        </div>
      </details>

      {/* Info Footer */}
      <div style={{
        marginTop: '1rem',
        padding: '0.75rem',
        background: '#0a0e13',
        borderRadius: '6px',
        fontSize: '0.75rem',
        color: '#98a2b3',
        border: '1px solid #1f2937',
        lineHeight: '1.6'
      }}>
        <strong style={{ color: '#3b82f6' }}>ℹ️ Metrics Guide:</strong><br/>
        <strong>Dice:</strong> Overall overlap (0.7+ good for medical)<br/>
        <strong>IoU:</strong> Intersection over Union<br/>
        <strong>Sensitivity:</strong> % tumor detected<br/>
        <strong>Specificity:</strong> % non-tumor correct
      </div>
    </div>
  )
}
