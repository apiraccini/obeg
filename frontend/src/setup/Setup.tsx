import {
  useQuery,
  useQueryClient,
  useSuspenseQuery,
} from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useBlocker, useNavigate, useParams } from 'react-router'
import {
  type Brand,
  learn,
  type NewSources,
  type PublicConfig,
  type SetupTurn,
  stopLearning,
} from '../api'
import { formatCost } from '../format'
import {
  brandsQuery,
  configQuery,
  costsQuery,
  setupChatQuery,
} from '../queries'
import {
  Chat,
  type ChatTurn,
  LiveSeconds,
  type PendingTurn,
} from '../studio/Chat'
import { useReportWorking } from '../user'
import { BrandPicker } from './BrandPicker'
import { DesignSystemView } from './DesignSystemView'
import { SourcesForm } from './SourcesForm'

const NO_SOURCES: NewSources = { url: '', files: [], guidelines: new Set() }

const CHAT_GUIDE = [
  'Correct the Design system in plain words: what you say wins over every source.',
  'The agent can re-open the website and documents to check something.',
  'Changes show live on the right; Stop discards them.',
]

const CHAT_EXAMPLES = [
  'Use #0a7d3b as the primary colour.',
  'We never use exclamation marks.',
  'Why is the button colour what it is?',
]

const STATUS_NOTE: Record<SetupTurn['status'], string | null> = {
  completed: null,
  stopped: 'Stopped: the chat is kept, the changes are not.',
  failed: 'Failed: the Design system was not changed.',
}

function sourcesLabel(sources: NewSources | string[]): string {
  const refs = Array.isArray(sources)
    ? sources
    : [sources.url.trim(), ...sources.files.map((f) => f.name)].filter(Boolean)
  return refs.length ? `Learn from ${refs.join(', ')}` : ''
}

function chatTurn(turn: SetupTurn): ChatTurn {
  const learnLine = sourcesLabel(turn.sources)
  return {
    id: turn.id,
    message: [learnLine, turn.message].filter(Boolean).join('\n'),
    comments: [],
    reply: turn.reply,
    note: turn.error ? `Failed: ${turn.error}` : STATUS_NOTE[turn.status],
    steps: turn.steps,
  }
}

export function Setup() {
  const { brandId } = useParams()
  const { data: brands } = useSuspenseQuery(brandsQuery)
  const { data: limits } = useSuspenseQuery(configQuery)
  return (
    <BrandSetup
      key={brandId ?? ''}
      brands={brands}
      brandId={brandId ?? null}
      limits={limits}
    />
  )
}

type Props = {
  brands: Brand[]
  brandId: string | null
  limits: PublicConfig
}

function StepLine({
  pending,
  startedAt,
  stopping,
  onStop,
}: {
  pending: PendingTurn
  startedAt: number
  stopping: boolean
  onStop: () => void
}) {
  const steps = pending.steps ?? []
  return (
    <div className="step-line" role="status">
      <span className="step-now">
        {stopping ? 'Stopping…' : `${steps.at(-1) ?? 'Starting'}…`}
      </span>
      <span className="muted small" aria-live="off">
        {steps.length === 1 ? '1 step' : `${steps.length} steps`}
        <LiveSeconds since={startedAt} />
      </span>
      <button type="button" disabled={stopping} onClick={onStop}>
        Stop
      </button>
    </div>
  )
}

function BrandSetup({ brands, brandId, limits }: Props) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [sources, setSources] = useState<NewSources>(NO_SOURCES)
  const [pending, setPending] = useState<PendingTurn | null>(null)
  const [startedAt, setStartedAt] = useState<number | null>(null)
  const [stopping, setStopping] = useState(false)
  const [live, setLive] = useState<Brand | null>(null)
  const [reply, setReply] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [chatOpen, setChatOpen] = useState(false)
  const brand = brands.find((b) => b.id === brandId) ?? null
  const busy = pending !== null
  useReportWorking(busy)
  const learned = brand?.sources.some((s) => s.status === 'learned') ?? false
  const setupChat = useQuery({
    ...setupChatQuery(brandId ?? ''),
    enabled: brand !== null,
  })
  const setupCost = useQuery({
    ...costsQuery({ brand_id: brandId ?? '', kind: 'setup' }),
    enabled: brand !== null,
  })
  const blocker = useBlocker(busy)

  useEffect(() => {
    if (blocker.state !== 'blocked') return
    if (
      window.confirm(
        'The agent is still working. Leaving stops it and discards its changes. Leave this page?',
      )
    ) {
      if (brandId) stopLearning(brandId).catch(() => {})
      blocker.proceed()
    } else blocker.reset()
  }, [blocker, brandId])

  useEffect(() => {
    if (!busy) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [busy])

  function saveBrand(saved: Brand) {
    queryClient.setQueryData(brandsQuery.queryKey, (list) =>
      list?.map((b) => (b.id === saved.id ? saved : b)),
    )
  }

  async function runTurn(turn: { sources?: NewSources; message?: string }) {
    if (!brand) return
    setPending({
      message: [turn.sources ? sourcesLabel(turn.sources) : '', turn.message]
        .filter(Boolean)
        .join('\n'),
      comments: [],
      reply: '',
      inspecting: false,
      steps: [],
    })
    setStartedAt(Date.now())
    setError(null)
    setReply(null)
    try {
      const last = await learn(brand.id, turn, (event) => {
        if (event.type === 'text')
          setPending((p) => p && { ...p, reply: p.reply + event.text })
        else if (event.type === 'step')
          setPending(
            (p) => p && { ...p, steps: [...(p.steps ?? []), event.label] },
          )
        else if (event.type === 'design_system') setLive(event.brand)
      })
      if (last.brand) saveBrand(last.brand)
      if (last.type === 'error') setError(last.message)
      else {
        if (last.turn.status === 'completed' && turn.sources)
          setSources(NO_SOURCES)
        setReply(last.turn.reply || null)
      }
    } catch (e) {
      setError((e as Error).message)
      await queryClient.invalidateQueries({ queryKey: brandsQuery.queryKey })
    } finally {
      setPending(null)
      setStartedAt(null)
      setStopping(false)
      setLive(null)
      await queryClient.invalidateQueries({ queryKey: ['costs'] })
      await queryClient.invalidateQueries({ queryKey: ['setup', brand.id] })
    }
  }

  function stop() {
    if (!brand) return
    setStopping(true)
    stopLearning(brand.id).catch(() => setStopping(false))
  }

  const shown = live ?? brand
  const designSystem = (
    <section className="panel setup-output" aria-label="Design system">
      {shown ? (
        <DesignSystemView brand={shown} locked={busy} />
      ) : (
        <p className="muted">
          {brandId
            ? `There is no Brand “${brandId}”; pick one or create it.`
            : 'Create a Brand to start.'}
        </p>
      )}
    </section>
  )
  const totalCost = setupCost.data?.entries.length ? setupCost.data.total : null

  if (brand && learned && chatOpen) {
    return (
      <div className="studio">
        <section className="panel chat-panel" aria-label="Setup chat">
          <div className="setup-chat-header">
            <h2 translate="no">{brand.name}</h2>
            <button
              type="button"
              className="link"
              disabled={busy}
              onClick={() => setChatOpen(false)}
            >
              Add sources
            </button>
          </div>
          <Chat
            turns={(setupChat.data ?? []).map(chatTurn)}
            pending={pending}
            stopping={stopping}
            error={error}
            maxChars={limits.max_message_chars}
            cost={totalCost}
            costName="Learning this Brand"
            startedAt={startedAt}
            comments={[]}
            onRemoveComment={() => {}}
            onSend={(message) => runTurn({ message })}
            onStop={stop}
            guide={CHAT_GUIDE}
            examples={CHAT_EXAMPLES}
            placeholder="e.g. Our headings use Playfair Display…"
          />
        </section>
        {designSystem}
      </div>
    )
  }

  return (
    <div className="setup">
      <section className="panel setup-input" aria-label="Brand sources">
        <BrandPicker
          brands={brands}
          selectedId={brand?.id ?? null}
          disabled={busy}
          onSelect={(id) => navigate(`/setup/${id}`)}
          onCreated={(created) => navigate(`/setup/${created.id}`)}
        />
        {brand ? (
          <>
            <SourcesForm
              limits={limits}
              sources={sources}
              disabled={busy}
              onChange={setSources}
              onLearn={() => runTurn({ sources })}
            />
            {pending && startedAt !== null ? (
              <StepLine
                pending={pending}
                startedAt={startedAt}
                stopping={stopping}
                onStop={stop}
              />
            ) : null}
            {reply ? <p className="agent-reply">{reply}</p> : null}
            {learned ? (
              <button
                type="button"
                className="chat-open"
                disabled={busy}
                onClick={() => setChatOpen(true)}
              >
                Chat with the agent
              </button>
            ) : null}
            {totalCost ? (
              <p
                className="muted small"
                title="Tokens, dollars and seconds of every Setup Turn for this Brand, as logged in data/costs.jsonl."
              >
                Learning this Brand so far: {formatCost(totalCost)}
              </p>
            ) : null}
          </>
        ) : null}
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
      </section>
      {designSystem}
    </div>
  )
}
