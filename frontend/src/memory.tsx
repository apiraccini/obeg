import { useQuery } from '@tanstack/react-query'
import type { MemoryEdit } from './api'
import { memoryQuery } from './queries'

function describe(edit: MemoryEdit): string {
  if (!edit.old) return `Added: ${edit.new}`
  if (!edit.new) return `Removed: ${edit.old}`
  return `Changed: ${edit.old} → ${edit.new}`
}

export function MemoryMarker({ edits }: { edits: MemoryEdit[] }) {
  if (edits.length === 0) return null
  const text = edits.map(describe).join('\n')
  return (
    <p className="memory-marker small" title={text}>
      Memory updated
      <span className="visually-hidden">: {text}</span>
    </p>
  )
}

export function MemoryView({ brandId }: { brandId: string }) {
  const memory = useQuery(memoryQuery(brandId))
  return (
    <>
      <h2>Memory</h2>
      <p className="muted small">
        Lasting email preferences the Studio agent learned for this Brand; edit
        them in Studio.
      </p>
      {memory.data?.text ? (
        <p className="memory-text">{memory.data.text}</p>
      ) : (
        <p className="muted small">
          {memory.error ? memory.error.message : 'Nothing remembered yet.'}
        </p>
      )}
    </>
  )
}
