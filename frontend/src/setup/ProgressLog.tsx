import type { ProgressEvent } from '../api'
import { formatCost, plural } from '../format'

function Line({ event }: { event: ProgressEvent }) {
  switch (event.type) {
    case 'source_started':
      return (
        <li className="log-source">
          {event.index}/{event.total} · {event.ref}
        </li>
      )
    case 'step':
      return <li className="muted">{event.message}</li>
    case 'source_learned':
      return (
        <li>
          <p>
            <span className="ok">✓ Learned</span>{' '}
            {`${plural(event.changed.length, 'value')} · ${formatCost(event.cost)}`}
          </p>
          <p className="notes">{event.notes}</p>
          {event.warnings.map((warning, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: warnings may repeat
            <p key={i} className="warning">
              {warning}
            </p>
          ))}
        </li>
      )
    case 'source_failed':
      return (
        <li className="error">
          ✗ Failed: {event.error}
          {` · ${formatCost(event.cost)}`}
        </li>
      )
    case 'done':
      return (
        <li className="log-done">
          Done: {event.learned} learned, {event.failed} failed ·{' '}
          {formatCost(event.cost)}
        </li>
      )
  }
}

export function ProgressLog({
  events,
  learning,
}: {
  events: ProgressEvent[]
  learning: boolean
}) {
  return (
    <div className="progress" hidden={events.length === 0 && !learning}>
      <h2>Progress</h2>
      <ol className="log" aria-live="polite">
        {events.map((event, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: the log only grows
          <Line key={i} event={event} />
        ))}
        {learning ? <li className="muted">Working…</li> : null}
      </ol>
    </div>
  )
}
