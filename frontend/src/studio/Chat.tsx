import { type FormEvent, useEffect, useRef, useState } from 'react'
import type { Cost, MemoryEdit, SectionComment, Turn } from '../api'
import { config } from '../config'
import { formatCost } from '../format'
import { MemoryMarker } from '../memory'

export type PendingTurn = {
  message: string
  comments: SectionComment[]
  reply: string
  inspecting: boolean
  memoryEdits?: MemoryEdit[]
  steps?: string[]
}

export type ChatTurn = {
  id: string
  message: string
  comments: SectionComment[]
  reply: string
  note: string | null
  memoryEdits?: MemoryEdit[]
  steps?: string[]
}

type Props = {
  turns: ChatTurn[]
  pending: PendingTurn | null
  stopping: boolean
  error: string | null
  maxChars: number
  cost: Cost | null
  costName: string
  startedAt: number | null
  comments: SectionComment[]
  onRemoveComment: (sectionId: string) => void
  onSend: (message: string) => void
  onStop: () => void
  guide: readonly string[]
  examples: readonly string[]
  placeholder: string
}

const STATUS_NOTE: Record<Turn['status'], string | null> = {
  completed: null,
  stopped: 'Stopped: the chat is kept, the changes are not.',
  failed: 'Failed: nothing was changed.',
}

function CommentChips({
  comments,
  label,
  onRemove,
}: {
  comments: SectionComment[]
  label: string
  onRemove?: (sectionId: string) => void
}) {
  if (comments.length === 0) return null
  return (
    <ul className="comment-chips" aria-label={label}>
      {comments.map((c) => (
        <li key={c.section_id} className="comment-chip">
          <span title={c.text}>
            <strong>{c.section_id}</strong>: {c.text}
          </span>
          {onRemove ? (
            <button
              type="button"
              className="link"
              aria-label={`Remove the comment on ${c.section_id}`}
              onClick={() => onRemove(c.section_id)}
            >
              ✕
            </button>
          ) : null}
        </li>
      ))}
    </ul>
  )
}

export function chatTurn(turn: Turn): ChatTurn {
  return {
    id: turn.id,
    message: turn.message,
    comments: turn.comments,
    reply: turn.reply,
    note: turn.error ? `Failed: ${turn.error}` : STATUS_NOTE[turn.status],
    memoryEdits: turn.memory_edits ?? [],
  }
}

function Steps({ steps }: { steps: string[] }) {
  if (steps.length === 0) return null
  return (
    <details className="steps small">
      <summary className="muted">
        {steps.length === 1 ? '1 step' : `${steps.length} steps`}
      </summary>
      <ol>
        {steps.map((step, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: steps may repeat; the list only grows
          <li key={i}>{step}</li>
        ))}
      </ol>
    </details>
  )
}

function TurnItem({
  message,
  comments,
  reply,
  note,
  steps = [],
  memoryEdits = [],
}: {
  message: string
  comments: SectionComment[]
  reply: string
  note: string | null
  steps?: string[]
  memoryEdits?: MemoryEdit[]
}) {
  return (
    <li className="turn">
      <ol>
        <li className="message user">
          {message ? <p>{message}</p> : null}
          <CommentChips comments={comments} label="Section comments" />
        </li>
        <li className="message agent">
          <Steps steps={steps} />
          {reply ? <p>{reply}</p> : null}
          <MemoryMarker edits={memoryEdits} />
          {note ? <p className="muted small">{note}</p> : null}
        </li>
      </ol>
    </li>
  )
}

function pendingNote(pending: PendingTurn, stopping: boolean): string {
  if (stopping) return 'Stopping…'
  if (pending.inspecting) return 'Checking how the Email looks…'
  const step = pending.steps?.at(-1)
  return step ? `${step}…` : 'Working…'
}

function EmptyChat({
  guide,
  examples,
  onPick,
}: {
  guide: readonly string[]
  examples: readonly string[]
  onPick: (prompt: string) => void
}) {
  return (
    <div className="empty-session">
      <ol className="guide">
        {guide.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ol>
      <ul className="examples">
        {examples.map((prompt) => (
          <li key={prompt}>
            <button
              type="button"
              className="example"
              onClick={() => onPick(prompt)}
            >
              {prompt}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function LiveSeconds({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(
      () => setNow(Date.now()),
      config.liveSecondsTickMs,
    )
    return () => window.clearInterval(timer)
  }, [])
  return <> · working {Math.max(0, (now - since) / 1000).toFixed(1)} s</>
}

export function Chat({
  turns,
  pending,
  stopping,
  error,
  maxChars,
  cost,
  costName,
  startedAt,
  comments,
  onRemoveComment,
  onSend,
  onStop,
  guide,
  examples,
  placeholder,
}: Props) {
  const [draft, setDraft] = useState('')
  const log = useRef<HTMLOListElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const busy = pending !== null
  const canSend =
    !busy &&
    (draft.trim() !== '' || comments.length > 0) &&
    draft.length <= maxChars

  const reply = pending?.reply
  const turnCount = turns.length
  // biome-ignore lint/correctness/useExhaustiveDependencies: scroll whenever the log grows
  useEffect(() => {
    log.current?.lastElementChild?.scrollIntoView({ block: 'end' })
  }, [reply, turnCount])

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!canSend) return
    onSend(draft.trim())
    setDraft('')
  }

  const empty = turns.length === 0 && !pending

  return (
    <div className="chat">
      {empty ? (
        <EmptyChat
          guide={guide}
          examples={examples}
          onPick={(prompt) => {
            setDraft(prompt)
            input.current?.focus()
          }}
        />
      ) : (
        <ol className="messages" ref={log} aria-live="polite">
          {turns.map((turn) => (
            <TurnItem
              key={turn.id}
              message={turn.message}
              comments={turn.comments}
              reply={turn.reply}
              note={turn.note}
              steps={turn.steps}
              memoryEdits={turn.memoryEdits}
            />
          ))}
          {pending ? (
            <TurnItem
              message={pending.message}
              comments={pending.comments}
              reply={pending.reply}
              note={pendingNote(pending, stopping)}
              steps={pending.steps}
              memoryEdits={pending.memoryEdits}
            />
          ) : null}
        </ol>
      )}
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      <form className="composer" onSubmit={submit}>
        <CommentChips
          comments={comments}
          label="Comments to send"
          onRemove={onRemoveComment}
        />
        <label className="visually-hidden" htmlFor="composer-input">
          Message
        </label>
        <textarea
          id="composer-input"
          ref={input}
          name="message"
          autoComplete="off"
          rows={3}
          value={draft}
          placeholder={placeholder}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing)
              submit(e)
          }}
        />
        <div className="composer-actions">
          <span
            className="muted small"
            aria-live="off"
            title="Tokens, dollars and seconds of every Turn here so far, as logged in data/costs.jsonl."
          >
            {cost
              ? `${costName}: ${formatCost(cost)}`
              : `${costName}: no cost yet`}
            {startedAt !== null ? <LiveSeconds since={startedAt} /> : null}
          </span>
          {busy ? (
            <button type="button" disabled={stopping} onClick={onStop}>
              Stop
            </button>
          ) : (
            <button type="submit" className="primary" disabled={!canSend}>
              Send
            </button>
          )}
        </div>
        {draft.length > maxChars ? (
          <p className="error small">
            Messages are up to {maxChars} characters.
          </p>
        ) : null}
      </form>
    </div>
  )
}
