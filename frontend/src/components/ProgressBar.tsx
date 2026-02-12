import React from 'react'

type Props = {
  value: number // 0..100
  label?: string
  'aria-label'?: string
}

export default function ProgressBar({ value, label, ...aria }: Props) {
  const v = Math.max(0, Math.min(100, Math.round(value)))
  return (
    <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={v} {...aria}>
      <div className="progress__bar" style={{ width: `${v}%` }} />
      <div className="progress__label">
        {label ?? `${v}%`}
      </div>
    </div>
  )
}
