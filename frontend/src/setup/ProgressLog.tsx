import type { ProgressEvent, Usage } from '../api'

const DOLLARS = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 4,
})
const COUNT = new Intl.NumberFormat()

function cost(usage: Usage): string {
  const tokens = COUNT.format(usage.input_tokens + usage.output_tokens)
  return `${tokens} tokens · ${DOLLARS.format(usage.cost_usd)}`
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? '' : 's'}`
}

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
            {`${plural(event.changed.length, 'value')} in ${event.seconds} s · ${cost(event.usage)}`}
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
          {event.usage.cost_usd > 0 ? ` · ${cost(event.usage)}` : ''}
        </li>
      )
    case 'done':
      return (
        <li className="log-done">
          Done: {event.learned} learned, {event.failed} failed ·{' '}
          {cost(event.usage)}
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
