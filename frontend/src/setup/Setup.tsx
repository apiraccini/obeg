import { useEffect, useState } from 'react'
import {
  type Brand,
  getBrand,
  learn,
  listBrands,
  type NewSources,
  type ProgressEvent,
} from '../api'
import { BrandPicker } from './BrandPicker'
import { DesignSystemView } from './DesignSystemView'
import { ProgressLog } from './ProgressLog'
import { SourcesForm } from './SourcesForm'

const NO_SOURCES: NewSources = { url: '', files: [], guidelines: new Set() }

export function Setup() {
  const [brands, setBrands] = useState<Brand[]>([])
  const [brandId, setBrandId] = useState<string | null>(null)
  const [sources, setSources] = useState<NewSources>(NO_SOURCES)
  const [log, setLog] = useState<ProgressEvent[]>([])
  const [learning, setLearning] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    listBrands()
      .then((list) => {
        setBrands(list)
        const fromUrl = new URLSearchParams(window.location.search).get('brand')
        const known = list.some((b) => b.id === fromUrl) ? fromUrl : null
        setBrandId((current) => current ?? known ?? list[0]?.id ?? null)
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  useEffect(() => {
    if (!brandId) return
    const url = new URL(window.location.href)
    url.searchParams.set('brand', brandId)
    window.history.replaceState(null, '', url)
  }, [brandId])

  useEffect(() => {
    if (!learning) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [learning])

  const brand = brands.find((b) => b.id === brandId) ?? null

  function upsert(updated: Brand) {
    setBrands((list) =>
      list.some((b) => b.id === updated.id)
        ? list.map((b) => (b.id === updated.id ? updated : b))
        : [...list, updated],
    )
  }

  function pick(id: string) {
    setBrandId(id)
    setSources(NO_SOURCES)
    setLog([])
    setError(null)
  }

  async function startLearning() {
    if (!brand) return
    setLearning(true)
    setError(null)
    setLog([])
    try {
      const finished = await learn(brand.id, sources, (event) =>
        setLog((events) => [...events, event]),
      )
      upsert(finished.brand)
      if (finished.failed === 0) setSources(NO_SOURCES)
    } catch (e) {
      setError((e as Error).message)
      getBrand(brand.id)
        .then(upsert)
        .catch(() => {})
    } finally {
      setLearning(false)
    }
  }

  return (
    <div className="setup">
      <section className="panel setup-input" aria-label="Brand sources">
        <BrandPicker
          brands={brands}
          selectedId={brandId}
          disabled={learning}
          onSelect={pick}
          onCreated={(created) => {
            upsert(created)
            pick(created.id)
          }}
        />
        {brand ? (
          <>
            <SourcesForm
              key={brand.id}
              sources={sources}
              disabled={learning}
              onChange={setSources}
              onLearn={startLearning}
            />
            <ProgressLog events={log} learning={learning} />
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
          <p className="muted">Create a Brand to start.</p>
        )}
      </section>
    </div>
  )
}
