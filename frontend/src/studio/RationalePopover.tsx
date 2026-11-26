import { useEffect, useEffectEvent, useId, useRef, useState } from 'react'
import { KIND_LABELS } from '../config'
import type { KnownSection } from './Studio'

type Props = {
  sectionId: string
  section: KnownSection
  comment: string
  onSave: (sectionId: string, text: string) => void
  onClose: () => void
}

export function RationalePopover({
  sectionId,
  section,
  comment,
  onSave,
  onClose,
}: Props) {
  const [draft, setDraft] = useState(comment)
  const titleId = useId()
  const input = useRef<HTMLTextAreaElement>(null)

  const closeOnEscape = useEffectEvent((event: KeyboardEvent) => {
    if (event.key === 'Escape') onClose()
  })

  useEffect(() => {
    input.current?.focus()
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [])

  return (
    <div className="popover" role="dialog" aria-labelledby={titleId}>
      <div className="popover-head">
        <h2 id={titleId}>{KIND_LABELS[section.kind]}</h2>
        <button
          type="button"
          className="link"
          aria-label="Close"
          onClick={onClose}
        >
          ✕
        </button>
      </div>
      <p className="rationale">{section.rationale}</p>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          onSave(sectionId, draft)
        }}
      >
        <label className="field">
          <span>Comment on this Section</span>
          <textarea
            ref={input}
            name="comment"
            rows={3}
            autoComplete="off"
            value={draft}
            placeholder="e.g. Shorter, and mention free shipping…"
            onChange={(e) => setDraft(e.target.value)}
          />
        </label>
        <p className="muted small">
          Comments wait under the message box; send them together with one
          message.
        </p>
        <div className="popover-actions">
          {comment ? (
            <button type="button" onClick={() => onSave(sectionId, '')}>
              Remove comment
            </button>
          ) : null}
          <button type="submit" className="primary" disabled={!draft.trim()}>
            Save comment
          </button>
        </div>
      </form>
    </div>
  )
}
