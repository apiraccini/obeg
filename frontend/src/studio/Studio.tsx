import {
  useMutation,
  useQuery,
  useQueryClient,
  useSuspenseQuery,
} from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useBlocker, useParams } from 'react-router'
import {
  type Brand,
  type MemoryEdit,
  type Section,
  type SectionComment,
  type Session,
  sendTurn,
  stopTurn,
  type TurnEvent,
} from '../api'
import { config } from '../config'
import { placeholdersIn } from '../format'
import {
  brandsQuery,
  configQuery,
  costsQuery,
  memoryQuery,
  sessionQuery,
} from '../queries'
import { useReportWorking } from '../user'
import { Chat, chatTurn } from './Chat'
import { arrange, replaceDocument, select, showSection } from './frame'
import { Preview, type Streaming } from './Preview'
import { RationalePopover } from './RationalePopover'
import { StudioHeader } from './StudioHeader'

const STUDIO_GUIDE = [
  'Describe the email you want, or pick an example below.',
  'Watch it build on the right, each Section with the reason it looks that way.',
  'Ask for changes in plain words, or click a Section to comment on it.',
]

export function Studio() {
  const { brandId, sessionId } = useParams()
  const { data: brands } = useSuspenseQuery(brandsQuery)
  const brand = brands.find((b) => b.id === brandId)
  if (!brand || !sessionId) {
    return (
      <p className="muted page-status">
        Create a Brand in <Link to="/setup">Setup</Link> first.
      </p>
    )
  }
  return (
    <StudioSession
      key={sessionId}
      brands={brands}
      brand={brand}
      sessionId={sessionId}
    />
  )
}

export type KnownSection = Omit<Section, 'id'>

type Known = Record<string, KnownSection>

function knownOf(session: Session): Known {
  const sections = session.current?.email.sections ?? []
  return Object.fromEntries(
    sections.map((s) => [
      s.id,
      { kind: s.kind, rationale: s.rationale, fields: s.fields },
    ]),
  )
}

function lineOf(known: Known, kind: 'subject' | 'preheader'): string {
  return String(known[kind]?.fields.text ?? '')
}

type TurnInput = { message: string; comments: SectionComment[] }

function StudioSession({
  brands,
  brand,
  sessionId,
}: {
  brands: Brand[]
  brand: Brand
  sessionId: string
}) {
  const queryClient = useQueryClient()
  const { data: session } = useSuspenseQuery(sessionQuery(sessionId))
  const { data: limits } = useSuspenseQuery(configQuery)
  const sessionCost = useQuery(costsQuery({ session_id: sessionId }))
  const frame = useRef<HTMLIFrameElement>(null)
  const [initialHtml] = useState(session.preview_html)
  const [known, setKnown] = useState<Known>(() => knownOf(session))
  const [reply, setReply] = useState('')
  const [streaming, setStreaming] = useState<Streaming | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [comments, setComments] = useState<SectionComment[]>([])
  const [inspecting, setInspecting] = useState(false)
  const [memoryEdits, setMemoryEdits] = useState<MemoryEdit[]>([])
  const [styleRationale, setStyleRationale] = useState(
    session.current?.email.style_rationale ?? null,
  )
  const learned = brand.sources.some((s) => s.status === 'learned')

  const turn = useMutation({
    mutationFn: (input: TurnInput) => sendTurn(sessionId, input, onEvent),
    onMutate: () => {
      setReply('')
      setMemoryEdits([])
      setError(null)
      setComments([])
      pick(null)
    },
    onError: (e) => setError(e.message),
    onSettled: async (_data, _error, input) => {
      setStreaming(null)
      setInspecting(false)
      try {
        const fresh = await queryClient.fetchQuery({
          ...sessionQuery(sessionId),
          staleTime: 0,
        })
        if (fresh.turns.at(-1)?.status !== 'completed') {
          const doc = frame.current?.contentDocument
          if (doc) replaceDocument(doc, fresh.preview_html)
          const kept = knownOf(fresh)
          setKnown(kept)
          setStyleRationale(fresh.current?.email.style_rationale ?? null)
          setComments(input.comments.filter((c) => c.section_id in kept))
        }
      } finally {
        await queryClient.invalidateQueries({ queryKey: ['costs'] })
        await queryClient.invalidateQueries({
          queryKey: ['sessions', brand.id],
        })
      }
    },
  })
  const stop = useMutation({ mutationFn: () => stopTurn(sessionId) })
  const busy = turn.isPending
  useReportWorking(busy)
  const blocker = useBlocker(busy)

  useEffect(() => {
    if (blocker.state !== 'blocked') return
    if (window.confirm('The agent is still writing. Stop it and leave?')) {
      stopTurn(sessionId)
      blocker.proceed()
    } else blocker.reset()
  }, [blocker, sessionId])

  useEffect(() => {
    if (!busy) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [busy])

  function remember(id: string, section: KnownSection | null) {
    setKnown((now) => {
      const next = { ...now }
      if (section) next[id] = section
      else delete next[id]
      return next
    })
  }

  function onEvent(event: TurnEvent) {
    const doc = frame.current?.contentDocument
    setInspecting(event.type === 'inspecting')
    switch (event.type) {
      case 'text':
        setReply((now) => now + event.text)
        return
      case 'section_streaming':
        setStreaming({
          id: event.section_id,
          kind: event.kind,
          rationale: event.rationale,
        })
        if (event.html && doc) {
          showSection(doc, event.section_id, event.html, event.position, true)
        }
        remember(event.section_id, {
          kind: event.kind,
          rationale: event.rationale,
          fields: event.fields,
        })
        return
      case 'section_applied':
        if (event.html && doc) {
          showSection(doc, event.section_id, event.html, null, false)
          arrange(doc, event.order)
        }
        remember(event.section_id, {
          kind: event.kind,
          rationale: event.rationale,
          fields: event.fields,
        })
        setStreaming(null)
        return
      case 'section_removed':
        if (doc) arrange(doc, event.order)
        remember(event.section_id, null)
        setStreaming(null)
        return
      case 'style':
        if (doc) replaceDocument(doc, event.html)
        setStyleRationale(event.rationale)
        return
      case 'memory_updated':
        setMemoryEdits((now) => [...now, event.edit])
        queryClient.setQueryData(
          memoryQuery(brand.id).queryKey,
          (now) => now && { ...now, text: event.memory },
        )
        return
      case 'inspecting':
      case 'done':
        return
      case 'error':
        setError(event.message)
        return
    }
  }

  function pick(id: string | null) {
    const doc = frame.current?.contentDocument
    if (doc) select(doc, id)
    setSelected(id)
  }

  function saveComment(sectionId: string, text: string) {
    setComments((now) => [
      ...now.filter((c) => c.section_id !== sectionId),
      ...(text.trim() ? [{ section_id: sectionId, text: text.trim() }] : []),
    ])
    pick(null)
  }

  const chosen = selected ? known[selected] : undefined
  const pending = busy
    ? {
        message: turn.variables.message,
        comments: turn.variables.comments,
        reply,
        inspecting,
        memoryEdits,
      }
    : null

  return (
    <div className="studio">
      <section className="panel chat-panel" aria-label="Chat">
        <StudioHeader
          brands={brands}
          brand={brand}
          session={session}
          busy={busy}
        />
        {learned ? (
          <Chat
            turns={session.turns.map(chatTurn)}
            pending={pending}
            stopping={stop.isPending || stop.isSuccess}
            error={error}
            maxChars={limits.max_message_chars}
            cost={sessionCost.data?.total ?? null}
            costName="This email"
            startedAt={busy ? turn.submittedAt : null}
            comments={comments}
            onRemoveComment={(id) => saveComment(id, '')}
            onSend={(message) => {
              stop.reset()
              turn.mutate({ message, comments })
            }}
            onStop={() => stop.mutate()}
            guide={STUDIO_GUIDE}
            examples={config.examplePrompts}
            placeholder="e.g. Make the hero shorter and add urgency…"
          />
        ) : (
          <p className="notice">
            Learn this Brand first: add its website or documents in{' '}
            <Link to={`/setup/${brand.id}`}>Setup</Link>.
          </p>
        )}
      </section>
      <Preview
        frame={frame}
        html={initialHtml}
        brand={brand}
        inbox={{
          subject: lineOf(known, 'subject'),
          preheader: lineOf(known, 'preheader'),
        }}
        streaming={streaming}
        inspecting={inspecting}
        sessionId={sessionId}
        hasEmail={session.current !== null && !busy}
        styleRationale={styleRationale}
        placeholders={placeholdersIn(
          Object.values(known).flatMap((s) =>
            Object.values(s.fields).filter((v) => typeof v === 'string'),
          ),
        )}
        onSelect={
          busy || !learned ? null : (id) => pick(id in known ? id : null)
        }
      >
        {selected && chosen ? (
          <RationalePopover
            key={selected}
            sectionId={selected}
            section={chosen}
            comment={
              comments.find((c) => c.section_id === selected)?.text ?? ''
            }
            onSave={saveComment}
            onClose={() => pick(null)}
          />
        ) : null}
      </Preview>
    </div>
  )
}
