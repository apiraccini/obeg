import { type ReactNode, useId } from 'react'
import type { Cost } from './api'
import { formatCost } from './format'

/** A quiet "Cost" label that shows what a run cost on hover or focus; `children` stay visible. */
export function CostNote({
  label,
  cost,
  children,
}: {
  label: string
  cost: Cost | null
  children?: ReactNode
}) {
  const id = useId()
  return (
    <span className="cost-note muted small">
      <span className="cost-pop">
        <button
          type="button"
          className="link cost-label"
          aria-describedby={id}
          onKeyDown={(e) => e.key === 'Escape' && e.currentTarget.blur()}
        >
          Cost
        </button>
        <span id={id} role="tooltip" className="cost-detail">
          {label}: {cost ? formatCost(cost) : 'no cost yet'}
        </span>
      </span>
      {children}
    </span>
  )
}
