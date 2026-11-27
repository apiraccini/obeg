import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { putMemory } from '../api'
import { memoryQuery } from '../queries'

type Props = { brandId: string; busy: boolean }

export function MemoryPopover({ brandId, busy }: Props) {
  const queryClient = useQueryClient()
  const memory = useQuery(memoryQuery(brandId))
  const saved = memory.data?.text ?? ''
  const maxChars = memory.data?.max_chars ?? 0
  const [draft, setDraft] = useState(saved)
  useEffect(() => setDraft(saved), [saved])

  const save = useMutation({
    mutationFn: (text: string) => putMemory(brandId, text),
    onSuccess: (fresh) =>
      queryClient.setQueryData(memoryQuery(brandId).queryKey, fresh),
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate(draft)
  }

  const text = busy ? saved : draft
  const over = memory.data !== undefined && text.length > maxChars
  return (
    <>
      <button
        type="button"
        className="memory-button"
        popoverTarget="memory-popover"
      >
        Memory
      </button>
      <div
        id="memory-popover"
        className="how-popover memory-popover"
        popover="auto"
        onToggle={(e) => {
          if (e.newState === 'open') {
            setDraft(saved)
            save.reset()
          }
        }}
      >
        <form onSubmit={submit}>
          <h2>Memory</h2>
          <p className="muted small">
            This Brand’s lasting email preferences, shared by every user. The
            agent adds to it as you work and follows it in every Email.
          </p>
          <label className="visually-hidden" htmlFor="memory-text">
            Memory
          </label>
          <textarea
            id="memory-text"
            className="memory-input"
            name="memory"
            rows={8}
            value={text}
            readOnly={busy || memory.data === undefined}
            placeholder="e.g. No emojis. Always mention free shipping…"
            onChange={(e) => setDraft(e.target.value)}
          />
          <div className="popover-actions">
            <span
              className={over ? 'error small counter' : 'muted small counter'}
            >
              {text.length} / {maxChars}
            </span>
            {busy ? (
              <span className="muted small">
                Read-only while the agent works
              </span>
            ) : null}
            <button
              type="submit"
              className="primary"
              disabled={busy || over || draft === saved || save.isPending}
            >
              {save.isSuccess && draft === saved ? 'Saved' : 'Save'}
            </button>
          </div>
          {memory.error ? (
            <p className="error small" role="alert">
              {memory.error.message}
            </p>
          ) : null}
          {save.error ? (
            <p className="error small" role="alert">
              {save.error.message}
            </p>
          ) : null}
        </form>
      </div>
    </>
  )
}
