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
  type ProgressEvent,
  type PublicConfig,
} from '../api'
import { formatCost } from '../format'
import { brandsQuery, configQuery, costsQuery } from '../queries'
import { BrandPicker } from './BrandPicker'
import { DesignSystemView } from './DesignSystemView'
import { ProgressLog } from './ProgressLog'
import { SourcesForm } from './SourcesForm'

const NO_SOURCES: NewSources = { url: '', files: [], guidelines: new Set() }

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

function BrandSetup({ brands, brandId, limits }: Props) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [sources, setSources] = useState<NewSources>(NO_SOURCES)
  const [log, setLog] = useState<ProgressEvent[]>([])
  const [learning, setLearning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const brand = brands.find((b) => b.id === brandId) ?? null
  const learningCost = useQuery({
    ...costsQuery({ brand_id: brandId ?? '', kind: 'source' }),
    enabled: brand !== null,
  })
  const blocker = useBlocker(learning)

  useEffect(() => {
    if (blocker.state !== 'blocked') return
    if (window.confirm('Learning is still running. Leave this page?'))
      blocker.proceed()
    else blocker.reset()
  }, [blocker])

  useEffect(() => {
    if (!learning) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [learning])

  async function startLearning() {
    if (!brand) return
    setLearning(true)
    setError(null)
    setLog([])
    try {
      const finished = await learn(brand.id, sources, (event) =>
        setLog((events) => [...events, event]),
      )
      queryClient.setQueryData(brandsQuery.queryKey, (list = []) =>
        list.map((b) => (b.id === finished.brand.id ? finished.brand : b)),
      )
      if (finished.failed === 0) setSources(NO_SOURCES)
    } catch (e) {
      setError((e as Error).message)
      await queryClient.invalidateQueries({ queryKey: brandsQuery.queryKey })
    } finally {
      setLearning(false)
      await queryClient.invalidateQueries({ queryKey: ['costs'] })
    }
  }

  return (
    <div className="setup">
      <section className="panel setup-input" aria-label="Brand sources">
        <BrandPicker
          brands={brands}
          selectedId={brand?.id ?? null}
          disabled={learning}
          onSelect={(id) => navigate(`/setup/${id}`)}
          onCreated={(created) => navigate(`/setup/${created.id}`)}
        />
        {brand ? (
          <>
            <SourcesForm
              limits={limits}
              sources={sources}
              disabled={learning}
              onChange={setSources}
              onLearn={startLearning}
            />
            <ProgressLog events={log} learning={learning} />
            {learningCost.data?.entries.length ? (
              <p
                className="muted small"
                title="Tokens, dollars and seconds of every source learned for this Brand, as logged in data/costs.jsonl."
              >
                Learning this Brand so far:{' '}
                {formatCost(learningCost.data.total)}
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
      <section className="panel setup-output" aria-label="Design system">
        {brand ? (
          <DesignSystemView brand={brand} />
        ) : (
          <p className="muted">
            {brandId
              ? `There is no Brand “${brandId}”; pick one or create it.`
              : 'Create a Brand to start.'}
          </p>
        )}
      </section>
    </div>
  )
}
