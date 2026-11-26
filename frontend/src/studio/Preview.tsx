import {
  type ReactNode,
  type RefObject,
  useEffect,
  useRef,
  useState,
} from 'react'
import { type Brand, emailHtmlUrl, type SectionKind } from '../api'
import { config, KIND_LABELS } from '../config'
import { HowItWorks } from './HowItWorks'

export type Streaming = { id: string; kind: SectionKind; rationale: string }

type Props = {
  frame: RefObject<HTMLIFrameElement | null>
  html: string
  brand: Brand
  inbox: { subject: string; preheader: string }
  streaming: Streaming | null
  inspecting: boolean
  sessionId: string
  hasEmail: boolean
  onSelect: ((sectionId: string) => void) | null
  children: ReactNode
}

export function Preview({
  frame,
  html,
  brand,
  inbox,
  streaming,
  inspecting,
  sessionId,
  hasEmail,
  onSelect,
  children,
}: Props) {
  const [copied, setCopied] = useState<string | null>(null)
  const latestOnSelect = useRef(onSelect)
  useEffect(() => {
    latestOnSelect.current = onSelect
  }, [onSelect])

  function wire() {
    const doc = frame.current?.contentDocument
    if (!doc) return
    const choose = (event: Event) => {
      const target = event.target as Element | null
      if (target?.closest?.('a')) event.preventDefault()
      const id =
        target?.closest?.<HTMLElement>('[data-section-id]')?.dataset.sectionId
      if (id) latestOnSelect.current?.(id)
    }
    doc.addEventListener('click', choose)
    doc.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault()
        choose(event)
      }
    })
  }
  const from = brand.details.company_name?.value ?? brand.name

  async function copy() {
    try {
      const response = await fetch(emailHtmlUrl(sessionId))
      await navigator.clipboard.writeText(await response.text())
      setCopied('Copied')
    } catch {
      setCopied('Could not copy')
    }
    window.setTimeout(() => setCopied(null), config.copiedNoticeMs)
  }

  return (
    <section className="panel preview-panel" aria-label="Email preview">
      <div className="preview-toolbar">
        <section className="inbox" aria-label="Inbox view">
          <span className="inbox-from" translate="no">
            {from}
          </span>
          <InboxLine
            className="inbox-subject"
            text={inbox.subject || 'No subject yet'}
            onClick={
              onSelect && inbox.subject ? () => onSelect('subject') : null
            }
          />
          <InboxLine
            className="inbox-preheader muted"
            text={inbox.preheader}
            onClick={
              onSelect && inbox.preheader ? () => onSelect('preheader') : null
            }
          />
        </section>
        <div className="preview-actions">
          <HowItWorks />
          <span className="muted small" role="status">
            {copied}
          </span>
          <button type="button" disabled={!hasEmail} onClick={copy}>
            Copy HTML
          </button>
          {hasEmail ? (
            <a className="button" href={emailHtmlUrl(sessionId)} download>
              Download
            </a>
          ) : (
            <button type="button" disabled>
              Download
            </button>
          )}
        </div>
      </div>
      <p className="rationale-caption" aria-live="polite" hidden={!streaming}>
        {streaming ? (
          <>
            <strong>{KIND_LABELS[streaming.kind]}</strong>{' '}
            {streaming.rationale || '…'}
          </>
        ) : null}
      </p>
      <iframe
        ref={frame}
        onLoad={wire}
        className="preview-frame"
        title="Email preview"
        srcDoc={html}
        sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
      />
      {inspecting ? (
        <div className="inspecting" role="status">
          Checking how the Email looks…
        </div>
      ) : null}
      {children}
    </section>
  )
}

function InboxLine({
  className,
  text,
  onClick,
}: {
  className: string
  text: string
  onClick: (() => void) | null
}) {
  if (!onClick) return <span className={className}>{text}</span>
  return (
    <button
      type="button"
      className={`${className} inbox-line`}
      onClick={onClick}
    >
      {text}
    </button>
  )
}
